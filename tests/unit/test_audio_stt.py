from architect.audio.stt import (
    DEFAULT_HALLUCINATION_FILTERS,
    FasterWhisperSTT,
    is_hallucination,
)
from architect.audio.types import Transcript


def test_empty_and_no_speech_are_dropped():
    assert is_hallucination(Transcript(""))
    assert is_hallucination(Transcript("   "))
    assert is_hallucination(Transcript("anything", no_speech=True))


def test_known_whisper_artifacts_are_dropped():
    for text in ("Thank you.", "Thanks for watching!", "[BLANK_AUDIO]", "silence", "Bye."):
        assert is_hallucination(Transcript(text)), text


def test_normal_speech_is_kept():
    assert not is_hallucination(Transcript("What time is it?", confidence=0.9))
    assert not is_hallucination(Transcript("Set a reminder for four PM", confidence=0.8))


def test_low_confidence_short_noise_is_dropped():
    assert is_hallucination(Transcript("um hm", confidence=0.1))


def test_custom_filters_are_honored():
    filters = ["scratch that"]
    assert is_hallucination(Transcript("Scratch that."), filters)
    assert not is_hallucination(Transcript("Thank you."), filters)


def test_faster_whisper_config_is_stored_without_loading():
    stt = FasterWhisperSTT(
        model_size="tiny.en",
        device="cpu",
        compute_type="int8",
        language="en",
        beam_size=3,
        hallucination_filters=["nope"],
    )
    assert stt.model_size == "tiny.en"
    assert stt.beam_size == 3
    assert stt.hallucination_filters == ("nope",)
    # vad_parameters default tunes min_silence_duration_ms to 200 (was 2000 upstream)
    assert stt.vad_parameters["min_silence_duration_ms"] == 200
    stt.close()


def test_faster_whisper_vad_parameters_custom():
    custom_vad = {"threshold": 0.6, "min_silence_duration_ms": 500, "speech_pad_ms": 100}
    stt = FasterWhisperSTT(
        model_size="tiny.en",
        device="cpu",
        compute_type="int8",
        vad_parameters=custom_vad,
    )
    assert stt.vad_parameters["min_silence_duration_ms"] == 500
    stt.close()


def test_default_filter_list_is_non_empty():
    assert DEFAULT_HALLUCINATION_FILTERS
    assert "thank you" in DEFAULT_HALLUCINATION_FILTERS
