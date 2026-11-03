import numpy as np
import pytest

from architect.audio.io import format_devices, make_chime, resample
from architect.audio.types import AudioClip


def test_resample_same_rate():
    samples = np.array([0.1, 0.2, 0.3], dtype=np.float32)
    res = resample(samples, 16000, 16000)
    np.testing.assert_array_equal(res, samples)


def test_resample_empty():
    samples = np.array([], dtype=np.float32)
    res = resample(samples, 16000, 24000)
    assert res.size == 0


def test_resample_invalid_rates():
    samples = np.array([0.1, 0.2], dtype=np.float32)
    with pytest.raises(ValueError):
        resample(samples, 0, 16000)
    with pytest.raises(ValueError):
        resample(samples, 16000, -100)


def test_resample_interpolation():
    samples = np.array([0.0, 1.0], dtype=np.float32)
    res = resample(samples, 100, 200)
    assert len(res) == 4
    assert res.dtype == np.float32


def test_make_chime():
    chime = make_chime(sample_rate=16000, duration_s=0.1)
    assert isinstance(chime, AudioClip)
    assert chime.sample_rate == 16000
    assert len(chime.samples) == 1600
    assert chime.samples.dtype == np.float32
    assert np.max(np.abs(chime.samples)) <= 1.0


def test_format_devices_empty():
    assert format_devices([]) == "No audio devices found."


def test_format_devices_formatting():
    devices = [
        {
            "index": 0,
            "name": "Mic",
            "inputs": 1,
            "outputs": 0,
            "default_samplerate": 16000.0,
            "is_default_input": True,
            "is_default_output": False,
        },
        {
            "index": 1,
            "name": "Speaker",
            "inputs": 0,
            "outputs": 2,
            "default_samplerate": 44100.0,
            "is_default_input": False,
            "is_default_output": True,
        },
    ]
    output = format_devices(devices)
    assert "idx  in  out  rate    default  name" in output
    assert "Mic" in output
    assert "Speaker" in output
    assert "in" in output
    assert "out" in output
