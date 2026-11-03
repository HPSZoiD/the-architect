"""Voice activity detection and utterance endpointing (P2-T3).

The default VAD is a dependency-free adaptive energy detector. It is good
enough for a quiet room and keeps the stack swappable: any implementation of
:class:`VAD` can be plugged into :class:`UtteranceRecorder`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from architect.audio.types import AudioClip


class VAD(ABC):
    """Frame-level speech/non-speech classifier."""

    @abstractmethod
    def is_speech(self, clip: AudioClip, *, multiplier: float = 1.0) -> bool:
        """Return True when the frame contains speech.

        `multiplier` raises the effective threshold (used for barge-in while
        the assistant is speaking so it does not trigger on its own voice).
        """

    @abstractmethod
    def reset(self) -> None:
        """Forget adaptive state (noise floor)."""


class EnergyVAD(VAD):
    def __init__(
        self,
        *,
        energy_threshold: float = 0.012,
        noise_ratio: float = 2.5,
        noise_alpha: float = 0.95,
    ) -> None:
        if energy_threshold <= 0:
            raise ValueError("energy_threshold must be positive")
        self.energy_threshold = energy_threshold
        self.noise_ratio = noise_ratio
        self.noise_alpha = min(max(noise_alpha, 0.0), 0.9999)
        self._noise_floor = 0.0

    @property
    def noise_floor(self) -> float:
        return self._noise_floor

    def is_speech(self, clip: AudioClip, *, multiplier: float = 1.0) -> bool:
        level = clip.rms()
        if level <= 0.0:
            self._noise_floor = self.noise_alpha * self._noise_floor
            return False
        threshold = max(
            self.energy_threshold * multiplier,
            self._noise_floor * self.noise_ratio * multiplier,
        )
        speech = level > threshold
        if not speech:
            self._noise_floor = (
                self.noise_alpha * self._noise_floor + (1.0 - self.noise_alpha) * level
            )
        return speech

    def reset(self) -> None:
        self._noise_floor = 0.0


class UtteranceState(StrEnum):
    CONTINUE = "continue"
    STARTED = "started"
    DONE = "done"


@dataclass(frozen=True, slots=True)
class UtteranceUpdate:
    state: UtteranceState
    clip: AudioClip | None = None


class UtteranceRecorder:
    """Collects frames into a single utterance using VAD endpointing."""

    def __init__(
        self,
        vad: VAD,
        *,
        silence_timeout_s: float = 0.7,
        min_speech_s: float = 0.3,
        max_speech_s: float = 30.0,
        pre_roll_s: float = 0.2,
        no_speech_timeout_s: float = 10.0,
        multiplier: float = 1.0,
    ) -> None:
        self.vad = vad
        self.silence_timeout_s = silence_timeout_s
        self.min_speech_s = min_speech_s
        self.max_speech_s = max_speech_s
        self.pre_roll_s = max(0.0, pre_roll_s)
        self.no_speech_timeout_s = no_speech_timeout_s
        self.multiplier = multiplier

        self._pre_roll: deque[AudioClip] = deque()
        self._pre_roll_duration = 0.0
        self._frames: list[AudioClip] = []
        self._speech_s = 0.0
        self._silence_s = 0.0
        self._total_s = 0.0
        self._started = False
        self._finished = False
        self._result: AudioClip | None = None

    @property
    def started(self) -> bool:
        return self._started

    @property
    def finished(self) -> bool:
        return self._finished

    @property
    def clip(self) -> AudioClip | None:
        return self._result

    @property
    def speech_duration_s(self) -> float:
        return self._speech_s

    def push(self, clip: AudioClip, *, multiplier: float | None = None) -> UtteranceUpdate:
        if self._finished:
            return UtteranceUpdate(UtteranceState.DONE, self._result)

        duration = clip.duration_s
        self._total_s += duration
        effective = self.multiplier if multiplier is None else multiplier
        speech = self.vad.is_speech(clip, multiplier=effective)

        if not self._started:
            self._append_pre_roll(clip)
            if not speech:
                if self.no_speech_timeout_s > 0 and self._total_s >= self.no_speech_timeout_s:
                    return self._finish(None)
                return UtteranceUpdate(UtteranceState.CONTINUE)
            self._started = True
            self._frames = list(self._pre_roll)
            self._pre_roll.clear()
            self._pre_roll_duration = 0.0
            if not self._frames or self._frames[-1] is not clip:
                self._frames.append(clip)
            self._speech_s = duration
            return UtteranceUpdate(UtteranceState.STARTED)

        self._frames.append(clip)
        if speech:
            self._speech_s += duration
            self._silence_s = 0.0
        else:
            self._silence_s += duration

        if self._total_s >= self.max_speech_s:
            return self._finish(self._build_clip())
        if self._silence_s >= self.silence_timeout_s:
            if self._speech_s < self.min_speech_s:
                return self._finish(None)
            return self._finish(self._build_clip())
        return UtteranceUpdate(UtteranceState.CONTINUE)

    def partial_clip(self) -> AudioClip | None:
        if not self._started:
            return None
        return self._build_clip()

    def reset(self) -> None:
        self._pre_roll.clear()
        self._pre_roll_duration = 0.0
        self._frames = []
        self._speech_s = 0.0
        self._silence_s = 0.0
        self._total_s = 0.0
        self._started = False
        self._finished = False
        self._result = None

    def _append_pre_roll(self, clip: AudioClip) -> None:
        if self.pre_roll_s <= 0:
            return
        self._pre_roll.append(clip)
        self._pre_roll_duration += clip.duration_s
        while self._pre_roll and self._pre_roll_duration > self.pre_roll_s:
            removed = self._pre_roll.popleft()
            self._pre_roll_duration -= removed.duration_s

    def _finish(self, clip: AudioClip | None) -> UtteranceUpdate:
        self._finished = True
        self._result = clip
        return UtteranceUpdate(UtteranceState.DONE, clip)

    def _build_clip(self) -> AudioClip | None:
        if not self._frames:
            return None
        import numpy as np

        sample_rate = self._frames[0].sample_rate
        samples: Any = np.concatenate([frame.samples for frame in self._frames])
        return AudioClip(samples, sample_rate)
