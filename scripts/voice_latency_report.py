"""P2-T11: summarize per-turn voice latency from the JSONL log.

Usage:
    .venv\\Scripts\\python.exe scripts\\voice_latency_report.py
    .venv\\Scripts\\python.exe scripts\\voice_latency_report.py --file path.jsonl
    .venv\\Scripts\\python.exe scripts\\voice_latency_report.py --target-ms 1000
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from architect.audio.latency import (
    format_summary,
    load_records,
    summarize,
)

DEFAULT_LOG = Path("~/.architect/logs/voice_latency.jsonl")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, default=DEFAULT_LOG)
    parser.add_argument("--target-ms", type=float, default=1500.0)
    args = parser.parse_args()

    path = args.file.expanduser()
    if not path.exists():
        print(f"No latency log found at {path}.", file=sys.stderr)
        print("Run `architect voice` and complete at least one turn first.", file=sys.stderr)
        return 1

    records = load_records(path)
    if not records:
        print(f"No usable records in {path}.", file=sys.stderr)
        return 1

    summary = summarize(records)
    print(format_summary(summary, target_ms=args.target_ms))
    print(f"\nSource: {path} ({len(records)} records)")
    return 0 if summary.meets_target(args.target_ms) else 2


if __name__ == "__main__":
    sys.exit(main())
