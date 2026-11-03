from collections.abc import Iterator

import numpy as np

from architect.audio.io import AudioOutput
from architect.audio.speaker import SentenceSpeaker
from architect.audio.tts import TextToSpeech, TextToSpeechError
from architect.audio.types import AudioClip


def _clip() -> AudioClip:
    return AudioClip(np.zeros(240, dtype=np.float32), 24000)


class FakeTTS(TextToSpeech):
    def __init__(self, clips_per_sentence: int = 2, fail: bool = False) -> None:
        self.clips_per_sentence = clips_per_sentence
        self.fail = fail
        self.texts: list[str] = []
        self.closed = False

    def synthesize(self, text: str) -> Iterator[AudioClip]:
        self.texts.append(text)
        if self.fail:
            raise TextToSpeechError("boom")
        for _ in range(self.clips_per_sentence):
            yield _clip()

    def close(self) -> None:
        self.closed = True


class FakeOutput(AudioOutput):
    def __init__(self) -> None:
        self.played: list[AudioClip] = []
        self.stops = 0
        self.closed = False

    def play(self, clip: AudioClip) -> None:
        self.played.append(clip)

    def stop(self) -> None:
        self.stops += 1

    def close(self) -> None:
        self.closed = True


async def test_speaker_plays_all_clips_and_calls_first_audio():
    tts = FakeTTS(clips_per_sentence=3)
    output = FakeOutput()
    first: list[int] = []
    speaker = SentenceSpeaker(tts, output, on_first_audio=lambda: first.append(1))
    await speaker.start()
    speaker.push("Hello there.")
    speaker.push("   ")
    speaker.close()
    await speaker.wait()

    assert tts.texts == ["Hello there."]
    assert len(output.played) == 3
    assert first == [1]
    assert speaker.started_speaking


async def test_speaker_swallows_tts_failure():
    tts = FakeTTS(fail=True)
    output = FakeOutput()
    speaker = SentenceSpeaker(tts, output)
    await speaker.start()
    speaker.push("This will fail.")
    speaker.close()
    await speaker.wait()
    assert output.played == []


async def test_stop_stops_output_and_clears_task():
    tts = FakeTTS()
    output = FakeOutput()
    speaker = SentenceSpeaker(tts, output)
    await speaker.start()
    speaker.push("Hello.")
    await speaker.stop()
    assert output.stops >= 1
    assert speaker._task is None


async def test_wait_on_unstarted_speaker_is_safe():
    speaker = SentenceSpeaker(FakeTTS(), FakeOutput())
    await speaker.wait()
