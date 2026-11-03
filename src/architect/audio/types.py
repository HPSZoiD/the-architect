"""Small value types shared by the audio layer (P2-T2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class AudioError(Exception):
    """Base class for audio stack failures."""


class AudioBackendError(AudioError):
    """Raised when the configured audio backend/device cannot be opened."""


class AudioInputClosedError(AudioError):
    """Raised when a reader tries to read from a closed audio input."""


@dataclass(frozen=True, slots=True)
class AudioClip:
    """A block of mono float32 PCM samples."""

    samples: Any
    sample_rate: int

    @property
    def duration_s(self) -> float:
        return len(self.samples) / float(self.sample_rate)

    def rms(self) -> float:
        import numpy as np

        if len(self.samples) == 0:
            return 0.0
        return float(np.sqrt(np.mean(np.square(np.asarray(self.samples, dtype=np.float32)))))


@dataclass(frozen=True, slots=True)
class Transcript:
    """Speech-to-text result plus confidence metadata."""

    text: str
    language: str | None = None
    confidence: float | None = None
    no_speech: bool = False
    duration_s: float = 0.0

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()
