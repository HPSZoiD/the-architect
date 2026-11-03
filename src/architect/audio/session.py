"""Full voice session loop (P2-T8, P2-T10)."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from typing import Any, Protocol

from architect.audio.io import AudioInput, AudioOutput, make_chime
from architect.audio.latency import LatencyRecorder, TurnTimings
from architect.audio.ptt import PushToTalk
from architect.audio.speaker import SentenceSpeaker
from architect.audio.state import VoiceState, VoiceStateMachine
from architect.audio.stt import SpeechToText, is_hallucination
from architect.audio.textnorm import SentenceBuffer, split_sentences
from architect.audio.tts import TextToSpeech
from architect.audio.types import AudioClip, AudioInputClosedError
from architect.audio.vad import VAD, EnergyVAD, UtteranceRecorder, UtteranceState
from architect.audio.wake import WakeWordDetector
from architect.brain.agent import AgentEvent
from architect.core.logging_setup import get_logger
from architect.core.settings import AudioConfig

TranscriptCallback = Callable[[str], None]
ReplyCallback = Callable[[str], None]
StateCallback = Callable[[VoiceState], None]


class AgentLike(Protocol):
    async def run(
        self,
        user_text: str,
        *,
        override: str | None = None,
        on_event: Callable[[AgentEvent], None] | None = None,
    ) -> Any: ...


class VoiceSession:
    def __init__(
        self,
        *,
        config: AudioConfig,
        agent: AgentLike,
        audio_input: AudioInput,
        audio_output: AudioOutput,
        stt: SpeechToText,
        tts: TextToSpeech,
        vad: VAD | None = None,
        wake: WakeWordDetector | None = None,
        ptt: PushToTalk | None = None,
        latency: LatencyRecorder | None = None,
        on_transcript: TranscriptCallback | None = None,
        on_reply: ReplyCallback | None = None,
        on_state: StateCallback | None = None,
        max_turns: int | None = None,
    ) -> None:
        self.config = config
        self.agent = agent
        self.input = audio_input
        self.output = audio_output
        self.stt = stt
        self.tts = tts
        self.vad = vad or EnergyVAD(
            energy_threshold=config.vad.energy_threshold,
            noise_ratio=config.vad.noise_ratio,
            noise_alpha=config.vad.noise_alpha,
        )
        self.wake = wake
        self.ptt = ptt
        self.latency = latency or LatencyRecorder()
        self.on_transcript = on_transcript
        self.on_reply = on_reply
        self.state = VoiceStateMachine(on_change=on_state)
        self.max_turns = max_turns
        self._turns = 0
        self._stop = False
        self._logger = get_logger("audio.session")

    def request_stop(self) -> None:
        self._stop = True

    async def run(self) -> None:
        await self.input.start()
        if self.ptt is not None:
            await self.ptt.start()
        self.state.transition(VoiceState.IDLE)
        pending: UtteranceRecorder | None = None
        try:
            while not self._stop:
                if pending is None and not await self._wait_for_trigger():
                    break
                clip = await self._listen(pending)
                pending = None
                if clip is None:
                    self._transition(VoiceState.IDLE)
                    continue
                self._turns += 1
                pending = await self._process_turn(clip)
                if self.max_turns is not None and self._turns >= self.max_turns:
                    break
        except AudioInputClosedError:
            pass
        finally:
            await self._shutdown()

    async def _wait_for_trigger(self) -> bool:
        if self.wake is not None and self.ptt is not None:
            wake_task = asyncio.create_task(self._wait_for_wake(), name="wake-trigger")
            ptt_task = asyncio.create_task(self.ptt.wait(), name="ptt-trigger")
            done, pending = await asyncio.wait(
                {wake_task, ptt_task}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            if wake_task in done:
                return wake_task.result()
            return not self._stop
        if self.wake is not None:
            return await self._wait_for_wake()
        if self.ptt is not None:
            await self.ptt.wait()
            return not self._stop
        return not self._stop

    async def _wait_for_wake(self) -> bool:
        while not self._stop:
            clip = await self.input.read()
            if self.wake is not None and self.wake.feed(clip):
                self.wake.reset()
                await self._play_chime()
                return True
        return False

    async def _play_chime(self) -> None:
        if not self.config.chime_enabled:
            return
        clip = make_chime(sample_rate=self.config.tts.sample_rate)
        await asyncio.to_thread(self.output.play, clip)

    async def _listen(self, rec: UtteranceRecorder | None) -> AudioClip | None:
        self._transition(VoiceState.LISTENING)
        recorder = rec or self._new_recorder()
        while True:
            clip = await self.input.read()
            update = recorder.push(clip)
            if update.state is UtteranceState.DONE:
                if update.clip is None:
                    return None
                self._transition(VoiceState.TRANSCRIBING)
                return update.clip

    async def _process_turn(self, clip: AudioClip) -> UtteranceRecorder | None:
        timings = TurnTimings()
        timings.mark("end_of_speech")
        transcript = await asyncio.to_thread(self.stt.transcribe, clip)
        timings.transcript = transcript.text
        timings.mark("transcript_ready")

        if transcript.is_empty or is_hallucination(
            transcript, self.config.stt.hallucination_filters
        ):
            self._logger.info(
                "dropped transcript",
                extra={"event": "stt_dropped", "detail": transcript.text},
            )
            self.latency.add(timings)
            self._transition(VoiceState.IDLE)
            return None

        if self.on_transcript is not None:
            self.on_transcript(transcript.text)
        self._transition(VoiceState.THINKING)

        speaker = SentenceSpeaker(
            self.tts,
            self.output,
            on_first_audio=lambda: self._on_first_audio(timings),
        )
        await speaker.start()
        buffer = SentenceBuffer()

        def on_event(event: AgentEvent) -> None:
            if event.type == "text_delta":
                if not timings.has("first_llm_token"):
                    timings.mark("first_llm_token")
                for sentence in buffer.feed(event.text):
                    speaker.push(sentence)
            elif event.type == "final":
                for sentence in buffer.flush():
                    speaker.push(sentence)
                if self.on_reply is not None:
                    self.on_reply(event.text)
            elif event.type == "error":
                self._logger.warning(
                    "agent error", extra={"event": "agent_error", "detail": event.text}
                )

        async def run_agent() -> None:
            try:
                await self.agent.run(transcript.text, on_event=on_event)
            except Exception:
                self._logger.exception("agent turn failed")
                message = "Sorry, the language model failed. Please try again."
                for sentence in split_sentences(message):
                    speaker.push(sentence)
                if self.on_reply is not None:
                    self.on_reply(message)
            finally:
                for sentence in buffer.flush():
                    speaker.push(sentence)
                speaker.close()

        agent_task = asyncio.create_task(run_agent(), name="agent-turn")
        barge_rec = self._new_recorder(barge=True)
        barge_task = asyncio.create_task(self._wait_for_barge_in(barge_rec), name="barge-in")

        done, _ = await asyncio.wait({agent_task, barge_task}, return_when=asyncio.FIRST_COMPLETED)
        if barge_task in done:
            return await self._handle_interrupt(agent_task, barge_task, speaker, timings)

        speaker_task = asyncio.create_task(speaker.wait(), name="speaker-drain")
        done, _ = await asyncio.wait(
            {speaker_task, barge_task}, return_when=asyncio.FIRST_COMPLETED
        )
        if barge_task in done:
            speaker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await speaker_task
            return await self._handle_interrupt(None, barge_task, speaker, timings)

        await speaker_task
        barge_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await barge_task
        self._transition(VoiceState.IDLE)
        timings.mark("completed")
        self.latency.add(timings)
        return None

    def _on_first_audio(self, timings: TurnTimings) -> None:
        timings.mark("first_audio")
        if self.state.state is VoiceState.THINKING:
            self._transition(VoiceState.SPEAKING)

    async def _wait_for_barge_in(self, rec: UtteranceRecorder) -> UtteranceRecorder:
        while True:
            clip = await self.input.read()
            multiplier = (
                self.config.barge_in_multiplier if self.state.state is VoiceState.SPEAKING else 1.0
            )
            update = rec.push(clip, multiplier=multiplier)
            if update.state is UtteranceState.STARTED:
                return rec
            if update.state is UtteranceState.DONE:
                rec = self._new_recorder(barge=True)

    async def _handle_interrupt(
        self,
        agent_task: asyncio.Task[None] | None,
        barge_task: asyncio.Task[UtteranceRecorder],
        speaker: SentenceSpeaker,
        timings: TurnTimings,
    ) -> UtteranceRecorder:
        error = barge_task.exception()
        if agent_task is not None:
            agent_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await agent_task
        await speaker.stop()
        if error is not None:
            raise error
        rec = barge_task.result()
        timings.interrupted = True
        timings.mark("interrupted")
        self.latency.add(timings)
        self._transition(VoiceState.INTERRUPTED)
        self._logger.info("turn interrupted by user", extra={"event": "barge_in"})
        return rec

    def _new_recorder(self, *, barge: bool = False) -> UtteranceRecorder:
        return UtteranceRecorder(
            self.vad,
            silence_timeout_s=self.config.silence_timeout_ms / 1000.0,
            min_speech_s=self.config.min_utterance_ms / 1000.0,
            max_speech_s=self.config.max_utterance_s,
            pre_roll_s=self.config.pre_roll_ms / 1000.0,
            no_speech_timeout_s=0.0 if barge else self.config.no_speech_timeout_s,
            multiplier=self.config.barge_in_multiplier if barge else 1.0,
        )

    def _transition(self, new: VoiceState) -> None:
        if self.state.state == new:
            return
        if not self.state.can_transition(self.state.state, new):
            self._logger.warning(
                "ignored illegal state transition",
                extra={"event": "state_skip", "detail": f"{self.state.state}->{new}"},
            )
            return
        self.state.transition(new)

    async def _shutdown(self) -> None:
        self._logger.info("voice session stopping", extra={"event": "voice_stop"})
        if self.ptt is not None:
            with contextlib.suppress(Exception):
                await self.ptt.stop()
        await self.input.stop()
        self.output.close()
