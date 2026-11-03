"""P0-T6 spike: synthesize a 2-sentence string with Kokoro, play it, measure
time-to-first-audio (TTFA).

Usage:
    .venv\\Scripts\\python.exe scripts\\spike_tts.py
Manual hardware task; requires speakers.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

TEXT = (
    "The Architect stack is now verified. "
    "This is the second sentence of the text to speech benchmark."
)


def main() -> int:
    import numpy as np
    from kokoro import KPipeline

    out_dir = Path("data")
    out_dir.mkdir(exist_ok=True)

    print("Loading Kokoro pipeline (first run downloads weights)...")
    t0 = time.perf_counter()
    pipeline = KPipeline(lang_code="a")  # American English
    load_s = time.perf_counter() - t0
    print(f"Pipeline load: {load_s:.2f}s")

    import sounddevice as sd

    first_audio_s: float | None = None
    total_chunks = 0
    total_chars = 0
    played = 0.0
    synth_done_s: float | None = None
    t_start = time.perf_counter()

    print("Synthesizing and streaming playback...")
    for result in pipeline(TEXT, voice="af_heart", speed=1.0):
        audio = result.audio
        if audio is None:
            continue
        now = time.perf_counter()
        if first_audio_s is None:
            first_audio_s = now - t_start
            print(f"TIME TO FIRST AUDIO: {first_audio_s:.3f}s (target < 0.8s)")
        pcm = np.asarray(audio, dtype="float32")
        sd.play(pcm, samplerate=24000)
        sd.wait()
        played += len(pcm) / 24000.0
        total_chunks += 1
        total_chars += len(result.text or "")
    synth_done_s = time.perf_counter() - t_start

    print(f"Chunks spoken: {total_chunks} | played audio: {played:.2f}s | chars: {total_chars}")
    print(f"Total wall time (synth+play): {synth_done_s:.2f}s")
    if first_audio_s is not None:
        verdict = "PASS" if first_audio_s < 0.8 else "MISS"
        print(f"TTFA={first_audio_s:.3f}s -> {verdict} (note: includes model chunk synthesis)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
