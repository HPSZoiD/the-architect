"""Speech-to-text integration behind an interface (P2-T5)."""

from __future__ import annotations

import contextlib
import math
import os
import re
import sys
from abc import ABC, abstractmethod
from typing import Any

from architect.audio.types import AudioClip, Transcript

# Silence harmless HuggingFace hub symlinks warning on Windows without Developer Mode
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# --- Windows: pre-load CUDA 12 wheel DLLs at module import time ---
# ctranslate2 (used by faster-whisper) probes for CUDA at import; the DLL
# directories must be registered before the first import of ctranslate2.
if sys.platform == "win32":
    import ctypes
    from pathlib import Path as _Path

    _prefix = _Path(sys.prefix)
    for _bin_dir in _prefix.glob("Lib/site-packages/nvidia/*/bin"):
        _p = str(_bin_dir)
        if _p not in os.environ.get("PATH", ""):
            os.environ["PATH"] = _p + os.pathsep + os.environ.get("PATH", "")
        with contextlib.suppress(Exception):
            os.add_dll_directory(_p)
    _cublas_dir = _prefix / "Lib" / "site-packages" / "nvidia" / "cublas" / "bin"
    if _cublas_dir.is_dir():
        for _dll in ("cublasLt64_12.dll", "cublas64_12.dll"):
            _dll_path = _cublas_dir / _dll
            if _dll_path.is_file():
                with contextlib.suppress(Exception):
                    ctypes.CDLL(str(_dll_path))
    del _Path, _prefix, _bin_dir, _p, _cublas_dir


def _setup_windows_cuda_dlls() -> None:
    """No-op: DLL registration now happens at module import time (see above)."""


DEFAULT_HALLUCINATION_FILTERS = (
    "thank you",
    "thanks for watching",
    "thanks for listening",
    "please subscribe",
    "subscribe",
    "subtitles by",
    "amara.org",
    "you",
    "bye",
    "the end",
    "blank audio",
    "silence",
    "music",
)


class SpeechToTextError(Exception):
    """Raised when the STT backend cannot transcribe a clip."""


class SpeechToText(ABC):
    @abstractmethod
    def transcribe(self, clip: AudioClip) -> Transcript:
        """Transcribe a mono clip and return text plus metadata."""

    @abstractmethod
    def close(self) -> None:
        """Release model resources."""


class FasterWhisperSTT(SpeechToText):
    def __init__(
        self,
        *,
        model_size: str = "base.en",
        device: str = "auto",
        compute_type: str = "auto",
        language: str | None = "en",
        beam_size: int = 1,
        vad_filter: bool = True,
        vad_parameters: dict[str, Any] | None = None,
        hallucination_filters: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.beam_size = beam_size
        self.vad_filter = vad_filter
        # Tuned VAD defaults: min_silence_duration_ms=200 so Whisper's internal Silero VAD
        # doesn't wait 2 s to close a segment (our endpointing cuts at 700 ms).
        self.vad_parameters: dict[str, Any] = vad_parameters if vad_parameters is not None else {
            "threshold": 0.5,
            "min_speech_duration_ms": 0,
            "min_silence_duration_ms": 200,
            "speech_pad_ms": 200,
            "max_speech_duration_s": 30,
        }
        self.hallucination_filters = tuple(
            hallucination_filters
            if hallucination_filters is not None
            else DEFAULT_HALLUCINATION_FILTERS
        )
        self._model: Any = None

    def _ensure_model(self) -> Any:
        if self._model is None:
            _setup_windows_cuda_dlls()
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:  # pragma: no cover - depends on install extra
                raise SpeechToTextError(
                    "faster-whisper is not installed. Install the audio extra."
                ) from exc
            try:
                self._model = WhisperModel(
                    self.model_size,
                    device=self.device,
                    compute_type=self.compute_type,
                )
            except Exception as exc:  # pragma: no cover - model download/device issues
                msg = str(exc).lower()
                if ("cublas" in msg or "cuda" in msg) and self.device != "cpu":
                    self.device = "cpu"
                    self.compute_type = "int8"
                    self._model = WhisperModel(
                        self.model_size,
                        device="cpu",
                        compute_type="int8",
                    )
                else:
                    raise SpeechToTextError(f"Could not load the STT model: {exc}") from exc
        return self._model

    def transcribe(self, clip: AudioClip) -> Transcript:
        import numpy as np

        model = self._ensure_model()
        audio = np.asarray(clip.samples, dtype=np.float32)
        transcribe_kwargs: dict[str, Any] = {
            "language": self.language,
            "beam_size": self.beam_size,
            "vad_filter": self.vad_filter,
        }
        if self.vad_filter and self.vad_parameters:
            transcribe_kwargs["vad_parameters"] = self.vad_parameters
        try:
            segments, info = model.transcribe(audio, **transcribe_kwargs)
            collected = list(segments)
        except Exception as exc:
            msg = str(exc).lower()
            if ("cublas" in msg or "cuda" in msg) and self.device != "cpu":
                from faster_whisper import WhisperModel

                self.device = "cpu"
                self.compute_type = "int8"
                self._model = WhisperModel(
                    self.model_size,
                    device="cpu",
                    compute_type="int8",
                )
                try:
                    segments, info = self._model.transcribe(audio, **transcribe_kwargs)
                    collected = list(segments)
                except Exception as inner_exc:
                    raise SpeechToTextError(f"Transcription failed: {inner_exc}") from inner_exc
            else:
                raise SpeechToTextError(f"Transcription failed: {exc}") from exc

        text = " ".join(segment.text.strip() for segment in collected).strip()
        logprobs = [
            float(segment.avg_logprob)
            for segment in collected
            if getattr(segment, "avg_logprob", None) is not None
        ]
        no_speech = [
            float(segment.no_speech_prob)
            for segment in collected
            if getattr(segment, "no_speech_prob", None) is not None
        ]
        confidence = math.exp(sum(logprobs) / len(logprobs)) if logprobs else None
        if confidence is not None:
            confidence = max(0.0, min(1.0, confidence))
        return Transcript(
            text=text,
            language=getattr(info, "language", None),
            confidence=confidence,
            no_speech=bool(no_speech and max(no_speech) >= 0.6),
            duration_s=clip.duration_s,
        )

    def close(self) -> None:
        self._model = None


def _normalize_text(value: str) -> str:
    lowered = value.lower()
    lowered = re.sub(r"[^a-z0-9 ]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def is_hallucination(
    transcript: Transcript,
    filters: list[str] | tuple[str, ...] = DEFAULT_HALLUCINATION_FILTERS,
) -> bool:
    """Detect empty output, known Whisper silence artifacts, and low-confidence noise."""
    text = transcript.text.strip()
    if not text or transcript.no_speech:
        return True
    normalized = _normalize_text(text)
    if not normalized:
        return True
    known = {_normalize_text(item) for item in filters}
    if normalized in known:
        return True
    if transcript.confidence is not None and transcript.confidence < 0.25:
        return len(normalized.split()) <= 2
    return False
