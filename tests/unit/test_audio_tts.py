from architect.audio.tts import KokoroTTS


def test_kokoro_tts_config():
    tts = KokoroTTS(voice="af_bella", speed=1.2, lang_code="a", sample_rate=24000)
    assert tts.voice == "af_bella"
    assert tts.speed == 1.2
    assert tts.lang_code == "a"
    assert tts.sample_rate == 24000


def test_kokoro_synthesize_empty_or_whitespace():
    tts = KokoroTTS()
    # Empty string or string normalized to empty should yield nothing without loading model
    assert list(tts.synthesize("")) == []
    assert list(tts.synthesize("   \n\t  ")) == []
    assert list(tts.synthesize("```code only```")) == []


def test_kokoro_close():
    tts = KokoroTTS()
    tts._pipeline = "mock_pipeline"
    tts.close()
    assert tts._pipeline is None
