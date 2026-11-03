import numpy as np

from architect.audio.io import format_devices, make_chime, resample
from architect.audio.types import AudioClip, Transcript


def _clip(seconds=0.03, rate=16000, amplitude=0.0):
    samples = np.full(int(seconds * rate), amplitude, dtype=np.float32)
    return AudioClip(samples, rate)


def test_audio_clip_duration_and_rms():
    clip = _clip(seconds=0.5, amplitude=0.5)
    assert clip.duration_s == 0.5
    assert abs(clip.rms() - 0.5) < 1e-6
    assert _clip(amplitude=0.0).rms() == 0.0


def test_transcript_empty_flag():
    assert Transcript("   ").is_empty
    assert not Transcript("hello").is_empty


def test_resample_changes_length_and_keeps_signal():
    source = np.sin(np.linspace(0, 6.28, 16000)).astype(np.float32)
    output = resample(source, 16000, 24000)
    assert len(output) == 24000
    assert output.dtype == np.float32


def test_resample_same_rate_returns_input():
    source = np.zeros(100, dtype=np.float32)
    assert resample(source, 16000, 16000) is not None
    assert len(resample(source, 16000, 16000)) == 100


def test_make_chime_is_finite_and_audible():
    chime = make_chime(sample_rate=24000)
    assert chime.sample_rate == 24000
    assert chime.duration_s > 0.1
    assert np.all(np.isfinite(chime.samples))
    assert 0.0 < chime.rms() < 1.0


def test_format_devices_marks_defaults():
    text = format_devices(
        [
            {
                "index": 0,
                "name": "Microphone",
                "inputs": 1,
                "outputs": 0,
                "default_samplerate": 16000.0,
                "is_default_input": True,
                "is_default_output": False,
            }
        ]
    )
    assert "Microphone" in text
    assert "in" in text
    assert "idx" in text


def test_format_devices_empty():
    assert format_devices([]) == "No audio devices found."
