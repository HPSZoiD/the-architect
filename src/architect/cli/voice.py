"""`architect voice` - the full wake/PTT -> STT -> LLM -> TTS loop (P2-T10)."""

from __future__ import annotations

import sys
from pathlib import Path

from architect.audio.io import (
    SoundDeviceInput,
    SoundDeviceOutput,
    format_devices,
    list_devices,
)
from architect.audio.latency import LatencyRecorder, format_summary, summarize
from architect.audio.ptt import PushToTalkError, StdinPushToTalk, build_push_to_talk
from architect.audio.session import VoiceSession
from architect.audio.state import VoiceState
from architect.audio.stt import FasterWhisperSTT, SpeechToTextError
from architect.audio.tts import KokoroTTS, TextToSpeechError
from architect.audio.types import AudioBackendError
from architect.audio.vad import EnergyVAD
from architect.audio.wake import OpenWakeWordDetector, WakeWordError
from architect.brain.agent import Agent
from architect.brain.conversation import ConversationState
from architect.brain.llm import LLMError, LLMProvider, build_provider
from architect.brain.prompts import PromptBuilder
from architect.brain.router import Router
from architect.cli.chat import _configure_stdio
from architect.core.logging_setup import get_logger, setup_logging
from architect.core.settings import ConfigError, Settings
from architect.tools import default_registry


async def run_voice(
    *,
    verbose: bool = False,
    config_dir: str | None = None,
    show_devices: bool = False,
) -> int:
    _configure_stdio()
    if show_devices:
        try:
            print(format_devices(list_devices()))
        except AudioBackendError as exc:
            print(f"Audio error: {exc}", file=sys.stderr)
            return 1
        return 0

    try:
        settings = Settings.load(config_dir)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    setup_logging(settings.logging.level, settings.logging.dir, console=False)
    logger = get_logger("cli.voice")
    audio = settings.audio

    builder = PromptBuilder()
    registry = default_registry(settings=settings)
    conversation = ConversationState(
        system_prompt=builder.build(
            profile=settings.profile,
            tools=registry.list_tools(),
            voice=True,
        ),
        token_budget=settings.agent.history_token_budget,
    )
    providers: dict[str, LLMProvider] = {}

    def get_provider(tier: str) -> LLMProvider:
        if tier not in providers:
            providers[tier] = build_provider(getattr(settings.model, tier), tier)
        return providers[tier]

    agent = Agent(
        get_provider=get_provider,
        registry=registry,
        router=Router(settings.router),
        conversation=conversation,
        max_tool_steps=settings.agent.max_tool_steps,
    )

    audio_input = SoundDeviceInput(
        device=audio.input_device,
        sample_rate=audio.sample_rate,
        frame_ms=audio.frame_ms,
    )
    audio_output = SoundDeviceOutput(device=audio.output_device)
    vad = EnergyVAD(
        energy_threshold=audio.vad.energy_threshold,
        noise_ratio=audio.vad.noise_ratio,
        noise_alpha=audio.vad.noise_alpha,
    )
    stt = FasterWhisperSTT(
        model_size=audio.stt.model_size,
        device=audio.stt.device,
        compute_type=audio.stt.compute_type,
        language=audio.stt.language,
        beam_size=audio.stt.beam_size,
        vad_filter=audio.stt.vad_filter,
        vad_parameters=audio.stt.vad_parameters.model_dump() if audio.stt.vad_filter else None,
        hallucination_filters=audio.stt.hallucination_filters,
    )
    tts = KokoroTTS(
        voice=audio.tts.voice,
        speed=audio.tts.speed,
        lang_code=audio.tts.lang_code,
        sample_rate=audio.tts.sample_rate,
    )
    wake = None
    if audio.wake_word.enabled:
        try:
            wake = OpenWakeWordDetector(
                model=audio.wake_word.model,
                threshold=audio.wake_word.threshold,
                sample_rate=audio.sample_rate,
            )
        except WakeWordError as exc:
            print(f"Wake-word error: {exc}", file=sys.stderr)
            return 1

    ptt = build_push_to_talk(audio.push_to_talk)
    if ptt is not None:
        try:
            await ptt.start()
        except PushToTalkError as exc:
            print(
                f"Push-to-talk hotkey unavailable ({exc}); falling back to terminal ENTER.",
                file=sys.stderr,
            )
            ptt = StdinPushToTalk()
            await ptt.start()

    latency = LatencyRecorder(Path(settings.logging.dir).expanduser() / "voice_latency.jsonl")

    def on_state(state: VoiceState) -> None:
        if verbose:
            print(f"[state] {state.value}")

    session = VoiceSession(
        config=audio,
        agent=agent,
        audio_input=audio_input,
        audio_output=audio_output,
        vad=vad,
        stt=stt,
        tts=tts,
        wake=wake,
        ptt=ptt,
        latency=latency,
        on_transcript=lambda text: print(f"\nyou> {text}"),
        on_reply=lambda text: print(f"architect> {text}"),
        on_state=on_state,
    )

    trigger = "wake word" if wake is not None else "push-to-talk"
    if wake is not None and ptt is not None:
        trigger = "wake word or push-to-talk"
    print(f"The Architect - voice loop ({trigger}). Ctrl+C to stop.")
    if ptt is not None and wake is None:
        print("Press your hotkey (or ENTER) and speak; silence ends the turn.")

    try:
        await session.run()
    except KeyboardInterrupt:
        print("\nInterrupted.")
    except (AudioBackendError, SpeechToTextError, TextToSpeechError, WakeWordError) as exc:
        print(f"\nVoice error: {exc}", file=sys.stderr)
        logger.error("voice error", extra={"event": "voice_error", "detail": str(exc)})
        return 1
    except LLMError as exc:
        print(f"\nLLM error: {exc}", file=sys.stderr)
        return 1
    finally:
        for provider in providers.values():
            await provider.aclose()
        stt.close()
        tts.close()
        if wake is not None:
            wake.close()
        audio_output.close()

    if latency.records:
        print("\n" + format_summary(summarize(latency.records)))
        print(f"Per-turn timings: {latency.path}")
    return 0
