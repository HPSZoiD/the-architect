"""Wake-word detection behind an interface (P2-T7)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from architect.audio.types import AudioClip

FRAME_SAMPLES = 1280  # OpenWakeWord's 80 ms frame at 16 kHz


class WakeWordError(Exception):
    """Raised when the wake-word backend cannot run."""


class WakeWordDetector(ABC):
    @abstractmethod
    def feed(self, clip: AudioClip) -> bool:
        """Feed a microphone frame; return True once the wake word is heard."""

    @abstractmethod
    def reset(self) -> None:
        """Clear buffered audio and detector state."""

    @abstractmethod
    def close(self) -> None:
        """Release model resources."""


class OpenWakeWordDetector(WakeWordDetector):
    def __init__(
        self,
        *,
        model: str = "hey_jarvis",
        threshold: float = 0.5,
        sample_rate: int = 16000,
    ) -> None:
        if sample_rate != 16000:
            raise WakeWordError("OpenWakeWord requires 16 kHz input audio")
        self.model_name = model
        self.threshold = threshold
        self.sample_rate = sample_rate
        self._model: Any = None
        self._buffer: Any = None

    def _ensure_model(self) -> Any:
        if self._model is None:
            try:
                import numpy as np
                import openwakeword
                from openwakeword.model import Model
            except ImportError as exc:  # pragma: no cover - depends on install extra
                raise WakeWordError(
                    "openwakeword is not installed. Install the audio extra."
                ) from exc
            try:
                openwakeword.utils.download_models()
                self._model = Model(wakeword_models=[self.model_name])
            except Exception as exc:  # pragma: no cover - model download issues
                raise WakeWordError(f"Could not load the wake-word model: {exc}") from exc
            self._buffer = np.zeros(0, dtype=np.float32)
        return self._model

    def feed(self, clip: AudioClip) -> bool:
        import numpy as np

        model = self._ensure_model()
        samples = np.asarray(clip.samples, dtype=np.float32)
        self._buffer = np.concatenate([self._buffer, samples])
        triggered = False
        while self._buffer.size >= FRAME_SAMPLES:
            frame = self._buffer[:FRAME_SAMPLES]
            self._buffer = self._buffer[FRAME_SAMPLES:]
            pcm = (np.clip(frame, -1.0, 1.0) * 32767).astype(np.int16)
            scores = model.predict(pcm)
            if scores and max(scores.values()) >= self.threshold:
                triggered = True
                break
        return triggered

    def reset(self) -> None:
        if self._buffer is not None:
            import numpy as np

            self._buffer = np.zeros(0, dtype=np.float32)
        reset = getattr(self._model, "reset", None)
        if callable(reset):
            reset()

    def close(self) -> None:
        self._model = None
        self._buffer = None
