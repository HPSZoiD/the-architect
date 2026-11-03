"""Text-to-speech integration behind an interface (P2-T6)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from typing import Any

from architect.audio.textnorm import normalize_for_speech
from architect.audio.types import AudioClip


class TextToSpeechError(Exception):
    """Raised when the TTS backend cannot synthesize speech."""


class TextToSpeech(ABC):
    @abstractmethod
    def synthesize(self, text: str) -> Iterator[AudioClip]:
        """Yield audio chunks for `text` in order."""

    @abstractmethod
    def close(self) -> None:
        """Release model resources."""


class KokoroTTS(TextToSpeech):
    def __init__(
        self,
        *,
        voice: str = "af_heart",
        speed: float = 1.0,
        lang_code: str = "a",
        sample_rate: int = 24000,
    ) -> None:
        self.voice = voice
        self.speed = speed
        self.lang_code = lang_code
        self.sample_rate = sample_rate
        self._pipeline: Any = None

    def _ensure_pipeline(self) -> Any:
        if self._pipeline is None:
            try:
                from kokoro import KPipeline
            except ImportError as exc:  # pragma: no cover - depends on install extra
                raise TextToSpeechError(
                    "kokoro is not installed. Install the audio extra."
                ) from exc
            try:
                self._pipeline = KPipeline(lang_code=self.lang_code)
            except Exception as exc:  # pragma: no cover - model download issues
                raise TextToSpeechError(f"Could not load the TTS model: {exc}") from exc
        return self._pipeline

    def synthesize(self, text: str) -> Iterator[AudioClip]:
        clean = normalize_for_speech(text)
        if not clean:
            return
        import numpy as np

        pipeline = self._ensure_pipeline()
        try:
            for result in pipeline(clean, voice=self.voice, speed=self.speed):
                audio = getattr(result, "audio", None)
                if audio is None:
                    continue
                samples = np.asarray(audio, dtype=np.float32)
                if samples.ndim > 1:
                    samples = samples.reshape(-1)
                if samples.size:
                    yield AudioClip(samples, self.sample_rate)
        except Exception as exc:
            raise TextToSpeechError(f"Synthesis failed: {exc}") from exc

    def close(self) -> None:
        self._pipeline = None
