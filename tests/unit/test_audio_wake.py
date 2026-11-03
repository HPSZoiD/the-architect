import pytest

from architect.audio.wake import OpenWakeWordDetector, WakeWordError


def test_wake_detector_config():
    detector = OpenWakeWordDetector(model="hey_jarvis", threshold=0.6, sample_rate=16000)
    assert detector.model_name == "hey_jarvis"
    assert detector.threshold == 0.6
    assert detector.sample_rate == 16000


def test_wake_detector_rejects_wrong_sample_rate():
    with pytest.raises(WakeWordError, match="16 kHz"):
        OpenWakeWordDetector(sample_rate=44100)


def test_wake_detector_reset_and_close():
    detector = OpenWakeWordDetector()
    detector.reset()
    detector.close()
    assert detector._model is None
    assert detector._buffer is None
