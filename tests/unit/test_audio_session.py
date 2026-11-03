import asyncio
import time
from collections import deque
from collections.abc import Iterator

import numpy as np

from architect.audio.io import AudioInput, AudioOutput
from architect.audio.latency import LatencyRecorder
from architect.audio.session import VoiceSession
from architect.audio.state import VoiceState
from architect.audio.stt import SpeechToText
from architect.audio.tts import TextToSpeech
from architect.audio.types import AudioClip, AudioInputClosedError, Transcript
from architect.audio.vad import EnergyVAD
from architect.brain.agent import AgentEvent, AgentResult
from architect.core.settings import AudioConfig

FRAME_MS = 30
RATE = 16000
FRAME_SAMPLES = int(RATE * FRAME_MS / 1000)


def _silence(count: int) -> list[AudioClip]:
    return [AudioClip(np.zeros(FRAME_SAMPLES, dtype=np.float32), RATE) for _ in range(count)]


def _speech(count: int) -> list[AudioClip]:
    t = np.arange(FRAME_SAMPLES, dtype=np.float32) / RATE
    samples = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    return [AudioClip(samples.copy(), RATE) for _ in range(count)]


class FakeInput(AudioInput):
    sample_rate = RATE

    def __init__(self, clips: list[AudioClip], *, close_when_empty: bool = False) -> None:
        self._clips = deque(clips)
        self._closed = asyncio.Event()
        self.close_when_empty = close_when_empty
        self.started = 0
        self.stopped = 0

    async def start(self) -> None:
        self.started += 1

    async def read(self) -> AudioClip:
        if self._clips:
            await asyncio.sleep(0)
            return self._clips.popleft()
        if self.close_when_empty:
            raise AudioInputClosedError("closed")
        await self._closed.wait()
        raise AudioInputClosedError("closed")

    async def stop(self) -> None:
        self.stopped += 1
        self._closed.set()


class FakeOutput(AudioOutput):
    def __init__(self, play_delay_s: float = 0.0) -> None:
        self.play_delay_s = play_delay_s
        self.played: list[AudioClip] = []
        self.stops = 0
        self.closed = False

    def play(self, clip: AudioClip) -> None:
        if self.play_delay_s:
            time.sleep(self.play_delay_s)
        self.played.append(clip)

    def stop(self) -> None:
        self.stops += 1

    def close(self) -> None:
        self.closed = True


class FakeSTT(SpeechToText):
    def __init__(self, transcripts: list[str]) -> None:
        self._transcripts = deque(transcripts)
        self.calls: list[AudioClip] = []

    def transcribe(self, clip: AudioClip) -> Transcript:
        self.calls.append(clip)
        text = self._transcripts.popleft() if self._transcripts else "hello"
        return Transcript(text, confidence=0.9)

    def close(self) -> None:
        pass


class FakeTTS(TextToSpeech):
    def __init__(self, clips_per_sentence: int = 3) -> None:
        self.clips_per_sentence = clips_per_sentence
        self.texts: list[str] = []

    def synthesize(self, text: str) -> Iterator[AudioClip]:
        self.texts.append(text)
        for _ in range(self.clips_per_sentence):
            yield AudioClip(np.zeros(240, dtype=np.float32), 24000)

    def close(self) -> None:
        pass


class FakeAgent:
    def __init__(self, replies: list[str]) -> None:
        self.replies = deque(replies)
        self.texts: list[str] = []

    async def run(self, user_text, *, override=None, on_event=None):
        self.texts.append(user_text)
        reply = self.replies.popleft() if self.replies else "ok"
        if on_event is not None:
            on_event(AgentEvent(type="routing", tier="fast", reason="test"))
            on_event(AgentEvent(type="text_delta", text=reply))
            on_event(AgentEvent(type="final", text=reply, tier="fast"))
        return AgentResult(reply, "fast", "test")


def _config() -> AudioConfig:
    return AudioConfig(
        silence_timeout_ms=700,
        min_utterance_ms=300,
        pre_roll_ms=0,
        no_speech_timeout_s=5.0,
    )


def _make_session(
    clips,
    transcripts,
    replies,
    *,
    out=None,
    max_turns=1,
    close_when_empty=False,
):
    audio_input = FakeInput(clips, close_when_empty=close_when_empty)
    audio_output = out or FakeOutput()
    stt = FakeSTT(transcripts)
    tts = FakeTTS()
    agent = FakeAgent(replies)
    latencies = LatencyRecorder()
    states: list[VoiceState] = []
    heard: list[str] = []
    said: list[str] = []
    session = VoiceSession(
        config=_config(),
        agent=agent,
        audio_input=audio_input,
        audio_output=audio_output,
        stt=stt,
        tts=tts,
        vad=EnergyVAD(energy_threshold=0.02),
        latency=latencies,
        on_transcript=heard.append,
        on_reply=said.append,
        on_state=states.append,
        max_turns=max_turns,
    )
    return session, audio_input, audio_output, stt, tts, agent, latencies, states, heard, said


async def test_full_turn_with_fake_audio():
    clips = _silence(5) + _speech(12) + _silence(25)
    session, audio_input, output, stt, tts, agent, latencies, states, heard, said = _make_session(
        clips, ["what time is it"], ["It is noon."]
    )
    await session.run()

    assert audio_input.started == 1
    assert audio_input.stopped == 1
    assert output.closed
    assert len(stt.calls) == 1
    assert heard == ["what time is it"]
    assert agent.texts == ["what time is it"]
    assert said == ["It is noon."]
    assert len(output.played) >= 1
    assert tts.texts == ["It is noon."]
    assert states[-1] is VoiceState.IDLE
    assert VoiceState.SPEAKING in states
    assert len(latencies.records) == 1
    record = latencies.records[0]
    assert record["eos_to_first_audio_ms"] is not None
    assert record["llm_ttft_ms"] is not None


async def test_hallucinated_transcript_is_ignored():
    clips = _silence(5) + _speech(12) + _silence(25)
    session, _, output, stt, _tts, agent, latencies, _, heard, said = _make_session(
        clips, ["Thank you."], ["should not run"]
    )
    await session.run()

    assert len(stt.calls) == 1
    assert agent.texts == []
    assert heard == []
    assert said == []
    assert output.played == []
    assert latencies.records[0]["eos_to_first_audio_ms"] is None


async def test_short_utterance_is_rejected():
    clips = _silence(5) + _speech(2) + _silence(25)
    session, _, _, stt, _, agent, _, _, _, _ = _make_session(
        clips, ["hello"], ["ok"], max_turns=2, close_when_empty=True
    )
    await session.run()

    assert stt.calls == []
    assert agent.texts == []


async def test_barge_in_interrupts_and_processes_new_utterance():
    first_turn = _silence(5) + _speech(12) + _silence(25)
    barge = _silence(5) + _speech(10) + _silence(25)
    output = FakeOutput(play_delay_s=0.01)
    session, _, output, stt, _tts, agent, latencies, states, heard, _ = _make_session(
        first_turn + barge,
        ["first question", "second question"],
        ["This is a long answer. " * 6, "Short."],
        out=output,
        max_turns=2,
    )
    await session.run()

    assert heard == ["first question", "second question"]
    assert len(stt.calls) == 2
    assert VoiceState.INTERRUPTED in states
    assert any(record["interrupted"] for record in latencies.records)
    assert output.stops >= 1
    assert len(agent.texts) == 2
