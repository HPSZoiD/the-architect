import numpy as np

from architect.audio.types import AudioClip
from architect.audio.vad import VAD, EnergyVAD, UtteranceRecorder, UtteranceState

FRAME_S = 0.03
RATE = 16000


def _frame(amplitude: float = 0.0, frequency: float = 440.0) -> AudioClip:
    count = int(FRAME_S * RATE)
    t = np.arange(count, dtype=np.float32) / RATE
    if amplitude <= 0:
        samples = np.zeros(count, dtype=np.float32)
    else:
        samples = (amplitude * np.sin(2 * np.pi * frequency * t)).astype(np.float32)
    return AudioClip(samples, RATE)


def _speech(count: int) -> list[AudioClip]:
    return [_frame(0.2) for _ in range(count)]


def _silence(count: int) -> list[AudioClip]:
    return [_frame(0.0) for _ in range(count)]


def test_energy_vad_detects_speech_and_ignores_silence():
    vad = EnergyVAD(energy_threshold=0.02)
    assert not vad.is_speech(_frame(0.0))
    assert vad.is_speech(_frame(0.2))


def test_energy_vad_multiplier_suppresses_quiet_speech():
    vad = EnergyVAD(energy_threshold=0.02)
    quiet = _frame(0.05)
    assert vad.is_speech(quiet)
    assert not vad.is_speech(quiet, multiplier=10.0)


def test_recorder_collects_an_utterance_and_rejects_silence():
    vad = EnergyVAD(energy_threshold=0.02)
    recorder = UtteranceRecorder(
        vad,
        silence_timeout_s=0.15,
        min_speech_s=0.1,
        pre_roll_s=0.06,
    )
    states = []
    for frame in _silence(3) + _speech(10) + _silence(6):
        states.append(recorder.push(frame).state)
    assert UtteranceState.STARTED in states
    assert recorder.finished
    assert recorder.clip is not None
    assert recorder.clip.duration_s >= 0.1


def test_recorder_rejects_clips_shorter_than_minimum():
    recorder = UtteranceRecorder(
        EnergyVAD(energy_threshold=0.02),
        silence_timeout_s=0.09,
        min_speech_s=0.3,
        pre_roll_s=0.0,
    )
    result = None
    for frame in _speech(2) + _silence(4):
        result = recorder.push(frame)
    assert result is not None
    assert result.state is UtteranceState.DONE
    assert result.clip is None


def test_recorder_gives_up_when_no_speech_starts():
    recorder = UtteranceRecorder(
        EnergyVAD(energy_threshold=0.02),
        no_speech_timeout_s=0.09,
        pre_roll_s=0.0,
    )
    result = None
    for frame in _silence(5):
        result = recorder.push(frame)
    assert result is not None
    assert result.state is UtteranceState.DONE
    assert result.clip is None


def test_recorder_stops_at_max_duration():
    recorder = UtteranceRecorder(
        EnergyVAD(energy_threshold=0.02),
        max_speech_s=0.1,
        silence_timeout_s=10.0,
        min_speech_s=0.03,
        pre_roll_s=0.0,
    )
    result = None
    for frame in _speech(5):
        result = recorder.push(frame)
    assert result is not None
    assert result.state is UtteranceState.DONE
    assert result.clip is not None


def test_recorder_passes_multiplier_to_vad():
    class SpyVAD(VAD):
        def __init__(self):
            self.multipliers = []

        def is_speech(self, clip, *, multiplier=1.0):
            self.multipliers.append(multiplier)
            return True

        def reset(self):
            pass

    spy = SpyVAD()
    recorder = UtteranceRecorder(spy, pre_roll_s=0.0)
    recorder.push(_frame(0.1), multiplier=2.5)
    assert spy.multipliers == [2.5]


def test_recorder_ignores_frames_after_finishing():
    recorder = UtteranceRecorder(
        EnergyVAD(energy_threshold=0.02),
        min_speech_s=0.01,
        silence_timeout_s=0.03,
        pre_roll_s=0.0,
    )
    first = recorder.push(_frame(0.2))
    assert first.state is UtteranceState.STARTED
    second = recorder.push(_frame(0.2))
    assert second.state is UtteranceState.CONTINUE
    final = recorder.push(_frame(0.0))
    assert final.state is UtteranceState.DONE
    again = recorder.push(_frame(0.0))
    assert again.state is UtteranceState.DONE
