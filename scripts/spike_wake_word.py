"""P0-T8 spike: run OpenWakeWord for a fixed window and count:
  - detections (frames whose `hey_jarvis` score exceeds threshold)
  - false positives (blobs above threshold not marked by the user)

Interactive: keep the terminal visible; press ENTER after each intentional
wake-word utterance so the script can match "user said word" against detected
score blobs. 10 utterances / 5 minutes is the plan's target scenario.

Usage:
    .venv\\Scripts\\python.exe scripts\\spike_wake_word.py [--minutes 5] [--utterances 10]
Manual hardware task; requires a microphone.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import numpy as np
import openwakeword
import sounddevice as sd
from openwakeword.model import Model as WakeModel

SAMPLE_RATE = 16000
FRAME_SIZE = 1280  # samples per 80 ms frame, OpenWakeWord default


class MarkQueue:
    def __init__(self) -> None:
        self._events: deque[float] = deque()
        self.lock = threading.Lock()
        self._stop = False

    def put(self, value: float) -> None:
        with self.lock:
            self._events.append(value)

    def take_within(self, now: float, window: float = 3.0) -> float | None:
        with self.lock:
            while self._events and self._events[0] < now - window:
                self._events.popleft()
            return self._events.popleft() if self._events else None

    def stop(self) -> None:
        self._stop = True


def read_enter(marks: MarkQueue) -> None:
    while not marks._stop:
        try:
            input()
        except EOFError:
            break
        marks.put(time.monotonic())
        print("  [user said wake word]")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--minutes", type=float, default=5.0)
    parser.add_argument("--utterances", type=int, default=10)
    parser.add_argument("--models", nargs="*", default=["hey_jarvis"])
    args = parser.parse_args()

    openwakeword.utils.download_models()
    model = WakeModel(wakeword_models=args.models)

    marks = MarkQueue()
    threading.Thread(target=read_enter, args=(marks,), daemon=True).start()

    blobs: list[dict] = []  # each: {"start": t, "end": t, "peak": score}
    in_blob = False
    blob_start = 0.0
    blob_peak = 0.0

    print(f"Monitoring microwake for {args.minutes} min, threshold={args.threshold}")
    print(f"Say the wake word {args.utterances} times; press ENTER right after each.")
    print("Press Ctrl+C to finish early.\n")

    def audio_callback(indata, frames, time_info, status):
        nonlocal in_blob, blob_start, blob_peak
        pcm = np.asarray(indata[:, 0], dtype=np.int16)
        scores = model.predict(pcm)
        now = time.monotonic()
        peak = max(scores.values()) if scores.values() else 0.0
        if peak >= args.threshold:
            if not in_blob:
                in_blob = True
                blob_start = now
                blob_peak = peak
            else:
                blob_peak = max(blob_peak, peak)
        elif in_blob and now - blob_start > 0.1:
            in_blob = False
            blobs.append({"start": blob_start, "end": now, "peak": blob_peak})

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        blocksize=FRAME_SIZE,
        callback=audio_callback,
    ):
        start = time.monotonic()
        detected = 0
        missed = 0
        false_positives = 0
        user_events = 0
        try:
            while True:
                now = time.monotonic()
                if (
                    now - start >= args.minutes * 60
                    and len(blobs)
                    and user_events >= args.utterances
                ):
                    break
                mark = marks.take_within(now, window=4.0)
                if mark is not None:
                    user_events += 1
                    matched = [
                        b for b in blobs if b["end"] >= mark - 4.0 and b["start"] <= mark + 2.0
                    ]
                    if matched:
                        detected += 1
                    else:
                        missed += 1
                        print(f"  MISS #{user_events} (no score blob near this mark)")
                time.sleep(0.05)
                if now - start >= args.minutes * 60:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            marks.stop()

    print("\n--- Wake word session summary ---")
    print(f"Duration: {time.monotonic() - start:.0f}s | score blobs: {len(blobs)}")
    print(f"Utterances marked by user: {user_events}")
    print(f"Detected: {detected}/{user_events} (target >= 8/{args.utterances})")
    print(
        f"False positives: {false_positives + 0 if not blobs else max(0, len(blobs) - detected)} "
        f"(target <= 2 in {args.minutes:.0f} min)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
