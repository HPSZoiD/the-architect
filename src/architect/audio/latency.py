"""Per-turn voice latency instrumentation (P2-T11)."""

from __future__ import annotations

import json
import statistics
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from architect.core.logging_setup import get_logger

Mark = str


@dataclass
class TurnTimings:
    turn_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    transcript: str = ""
    marks: dict[str, float] = field(default_factory=dict)
    interrupted: bool = False

    def mark(self, name: Mark) -> float:
        value = time.perf_counter()
        self.marks[name] = value
        return value

    def has(self, *names: Mark) -> bool:
        return all(name in self.marks for name in names)

    def delta_ms(self, start: Mark, end: Mark) -> float | None:
        if not self.has(start, end):
            return None
        return round((self.marks[end] - self.marks[start]) * 1000.0, 1)

    def record(self) -> dict[str, Any]:
        return {
            "turn_id": self.turn_id,
            "transcript": self.transcript,
            "interrupted": self.interrupted,
            "stt_ms": self.delta_ms("end_of_speech", "transcript_ready"),
            "llm_ttft_ms": self.delta_ms("transcript_ready", "first_llm_token"),
            "tts_ttfa_ms": self.delta_ms("first_llm_token", "first_audio"),
            "eos_to_first_audio_ms": self.delta_ms("end_of_speech", "first_audio"),
            "turn_total_ms": self.delta_ms("end_of_speech", "completed"),
        }


class LatencyRecorder:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path).expanduser().resolve() if path else None
        self.records: list[dict[str, Any]] = []
        self._logger = get_logger("audio.latency")
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, timings: TurnTimings) -> dict[str, Any]:
        record = timings.record()
        self.records.append(record)
        self._logger.info(
            "voice turn timings",
            extra={"event": "voice_turn", "duration_ms": record["turn_total_ms"]},
        )
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record


@dataclass(frozen=True)
class LatencySummary:
    count: int
    median_eos_to_first_audio_ms: float | None
    median_llm_ttft_ms: float | None
    median_tts_ttfa_ms: float | None
    p95_eos_to_first_audio_ms: float | None

    def meets_target(self, target_ms: float = 1500.0) -> bool:
        return (
            self.median_eos_to_first_audio_ms is not None
            and self.median_eos_to_first_audio_ms <= target_ms
        )


def _values(records: list[dict[str, Any]], key: str) -> list[float]:
    return [float(record[key]) for record in records if record.get(key) is not None]


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(percentile / 100.0 * (len(ordered) - 1))))
    return round(ordered[index], 1)


def summarize(records: list[dict[str, Any]]) -> LatencySummary:
    eos = _values(records, "eos_to_first_audio_ms")
    return LatencySummary(
        count=len(records),
        median_eos_to_first_audio_ms=_median(eos),
        median_llm_ttft_ms=_median(_values(records, "llm_ttft_ms")),
        median_tts_ttfa_ms=_median(_values(records, "tts_ttfa_ms")),
        p95_eos_to_first_audio_ms=_percentile(eos, 95.0),
    )


def load_records(path: str | Path) -> list[dict[str, Any]]:
    source = Path(path).expanduser()
    records: list[dict[str, Any]] = []
    with source.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                records.append(value)
    return records


def format_summary(summary: LatencySummary, target_ms: float = 1500.0) -> str:
    def show(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.1f} ms"

    verdict = "PASS" if summary.meets_target(target_ms) else "MISS"
    return "\n".join(
        [
            f"Turns measured: {summary.count}",
            f"Median end-of-speech -> first audio: {show(summary.median_eos_to_first_audio_ms)}",
            f"  target: <= {target_ms:.0f} ms -> {verdict}",
            f"Median LLM time-to-first-token: {show(summary.median_llm_ttft_ms)}",
            f"Median TTS time-to-first-audio: {show(summary.median_tts_ttfa_ms)}",
            f"p95 end-of-speech -> first audio: {show(summary.p95_eos_to_first_audio_ms)}",
        ]
    )
