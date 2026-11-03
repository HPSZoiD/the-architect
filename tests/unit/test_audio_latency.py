import json

from architect.audio.latency import (
    LatencyRecorder,
    TurnTimings,
    format_summary,
    load_records,
    summarize,
)


def _record(ttfa: float = 1200.0, ttft: float = 300.0, tts: float = 400.0) -> dict:
    return {
        "turn_id": "t",
        "transcript": "hi",
        "interrupted": False,
        "stt_ms": 200.0,
        "llm_ttft_ms": ttft,
        "tts_ttfa_ms": tts,
        "eos_to_first_audio_ms": ttfa,
        "turn_total_ms": ttfa + 100,
    }


def test_turn_timings_compute_deltas():
    timings = TurnTimings(transcript="hello")
    marks = ["end_of_speech", "transcript_ready", "first_llm_token", "first_audio", "completed"]
    for index, name in enumerate(marks):
        timings.marks[name] = float(index)
    record = timings.record()
    assert record["stt_ms"] == 1000.0
    assert record["llm_ttft_ms"] == 1000.0
    assert record["tts_ttfa_ms"] == 1000.0
    assert record["eos_to_first_audio_ms"] == 3000.0
    assert record["turn_total_ms"] == 4000.0


def test_recorder_appends_jsonl(tmp_path):
    path = tmp_path / "voice_latency.jsonl"
    recorder = LatencyRecorder(path)
    recorder.add(TurnTimings(transcript="one"))
    recorder.add(TurnTimings(transcript="two"))
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["transcript"] == "one"


def test_summary_medians_and_target():
    summary = summarize([_record(1000), _record(1400), _record(3000)])
    assert summary.count == 3
    assert summary.median_eos_to_first_audio_ms == 1400.0
    assert summary.p95_eos_to_first_audio_ms is not None
    assert summary.meets_target(1500.0)
    assert not summary.meets_target(1000.0)


def test_format_summary_contains_verdict():
    text = format_summary(summarize([_record(900)]), target_ms=1500.0)
    assert "PASS" in text
    assert "900.0 ms" in text
    assert "n/a" not in text


def test_load_records_skips_malformed_lines(tmp_path):
    path = tmp_path / "log.jsonl"
    path.write_text('{"a": 1}\nnot json\n\n{"b": 2}\n', encoding="utf-8")
    records = load_records(path)
    assert records == [{"a": 1}, {"b": 2}]
