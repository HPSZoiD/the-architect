"""Explicit voice-loop state machine (P2-T9).

States and the allowed transitions are intentionally small and fully unit
testable with fakes; no audio hardware is involved here.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

from architect.core.logging_setup import get_logger

StateCallback = Callable[["VoiceState"], None]


class VoiceState(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SPEAKING = "speaking"
    INTERRUPTED = "interrupted"


_ALLOWED: dict[VoiceState, set[VoiceState]] = {
    VoiceState.IDLE: {VoiceState.LISTENING, VoiceState.SPEAKING},
    VoiceState.LISTENING: {
        VoiceState.TRANSCRIBING,
        VoiceState.IDLE,
        VoiceState.INTERRUPTED,
    },
    VoiceState.TRANSCRIBING: {
        VoiceState.THINKING,
        VoiceState.IDLE,
        VoiceState.INTERRUPTED,
    },
    VoiceState.THINKING: {
        VoiceState.SPEAKING,
        VoiceState.IDLE,
        VoiceState.INTERRUPTED,
    },
    VoiceState.SPEAKING: {
        VoiceState.IDLE,
        VoiceState.LISTENING,
        VoiceState.INTERRUPTED,
    },
    VoiceState.INTERRUPTED: {VoiceState.LISTENING, VoiceState.IDLE},
}


class TransitionError(RuntimeError):
    """Raised on an illegal state transition."""


class VoiceStateMachine:
    def __init__(
        self,
        *,
        initial: VoiceState = VoiceState.IDLE,
        on_change: StateCallback | None = None,
    ) -> None:
        self._state = initial
        self._on_change = on_change
        self._history: list[VoiceState] = [initial]
        self._logger = get_logger("audio.state")

    @property
    def state(self) -> VoiceState:
        return self._state

    @property
    def history(self) -> list[VoiceState]:
        return list(self._history)

    @staticmethod
    def can_transition(current: VoiceState, new: VoiceState) -> bool:
        return new == current or new in _ALLOWED[current]

    def transition(self, new: VoiceState) -> VoiceState:
        if new == self._state:
            return self._state
        if new not in _ALLOWED[self._state]:
            raise TransitionError(f"Illegal voice state transition {self._state} -> {new}")
        previous = self._state
        self._state = new
        self._history.append(new)
        self._logger.info(
            "state transition",
            extra={"event": "state", "state": new.value, "detail": {"from": previous.value}},
        )
        if self._on_change is not None:
            self._on_change(new)
        return new
