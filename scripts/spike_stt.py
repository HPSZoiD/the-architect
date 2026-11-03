"""P0-T5 spike: record 5 s from the microphone, transcribe with Faster-Whisper.

Printer: text + wall-clock timings (record -> transcript done).

Usage:
    .venv\\Scripts\\python.exe scripts\\spike_stt.py            # record + transcribe
    .venv\\Scripts\\python.exe scripts\\spike_stt.py --file f.wav
Manual hardware task (marked `hardware` if ever wired into pytest).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

RECORD_SECONDS = 5
SAMPLE_RATE = 16000


def record_to_wav(seconds: int, dest: Path) -> float:
    import sounddevice as sd
    import soundfile as sf

    print(f"Recording {seconds}s ... speak now.")
    start = time.perf_counter()
    audio = sd.rec(
        int(seconds * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32",
    )
    sd.wait()
    duration = time.perf_counter() - start
    sf.write(str(dest), audio, SAMPLE_RATE)
    return duration


def transcribe(wav: Path) -> tuple[str, float]:
    from faster_whisper import WhisperModel

    print("Loading WhisperModel (first run downloads weights)...")
    t0 = time.perf_counter()
    model = WhisperModel("base.en", device="auto", compute_type="auto")
    load_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    segments, info = model.transcribe(str(wav), language="en")
    text = " ".join(s.text.strip() for s in segments)
    transcribe_s = time.perf_counter() - t0
    print(f"Model load: {load_s:.2f}s | Transcription: {transcribe_s:.2f}s")
    print(f"Detected language prob: {getattr(info, 'language_probability', 'n/a')}")
    return text, transcribe_s


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--file", type=Path, default=None, help="Transcribe an existing wav instead of recording"
    )
    parser.add_argument("--seconds", type=int, default=RECORD_SECONDS)
    args = parser.parse_args()

    out = Path("data/spike_stt.wav")
    wav = args.file or out
    if args.file is None:
        wav.parent.mkdir(exist_ok=True)
        record_to_wav(args.seconds, wav)
        print(f"Saved recording to {wav}")

    print("\n--- Transcribing with faster-whisper (base.en) ---")
    text, _ = transcribe(wav)
    print(f"\nTranscript: {text!r}")
    print("\nTARGET: transcription of a 5 s clip < 1.5 s (compare the line above)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
