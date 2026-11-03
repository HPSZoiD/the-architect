"""Text normalization and sentence streaming for speech output (P2-T6)."""

from __future__ import annotations

import re

_ABBREVIATIONS = {
    "mr",
    "mrs",
    "ms",
    "dr",
    "prof",
    "sr",
    "jr",
    "st",
    "vs",
    "etc",
    "e.g",
    "i.e",
    "a.m",
    "p.m",
    "u.s",
    "approx",
    "dept",
    "est",
    "fig",
    "no",
    "vol",
}

_BOUNDARY = re.compile(r"[.!?]+[\"')\]]*")


def normalize_for_speech(text: str) -> str:
    """Strip Markdown/URLs/code and expand abbreviations that TTS reads badly."""
    value = text or ""
    value = re.sub(r"```.*?```", " ", value, flags=re.DOTALL)
    value = re.sub(r"`([^`]*)`", r"\1", value)
    value = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"https?://\S+", "a link", value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"^[ \t]*#{1,6}[ \t]*", "", value, flags=re.MULTILINE)
    value = re.sub(r"^[ \t]*[-*+][ \t]+", "", value, flags=re.MULTILINE)
    value = re.sub(r"^[ \t]*\d+\.[ \t]+", "", value, flags=re.MULTILINE)
    value = value.replace("**", "").replace("__", "")
    value = re.sub(r"[*_~]", "", value)
    value = value.replace("|", " ").replace("&", " and ")
    value = re.sub(
        r"(\d{1,2})\s*(am|pm)\b",
        lambda match: f"{match.group(1)} {'A.M.' if match.group(2).lower() == 'am' else 'P.M.'}",
        value,
        flags=re.IGNORECASE,
    )
    value = value.replace("\r", " ")
    value = re.sub(r"\s*\n\s*", " ", value)
    value = re.sub(r"[ \t]+", " ", value)
    return value.strip()


def split_sentences(text: str, *, max_chars: int = 240) -> list[str]:
    buffer = SentenceBuffer(max_chars=max_chars)
    return [*buffer.feed(text), *buffer.flush()]


class SentenceBuffer:
    """Incrementally emits complete sentences from streamed LLM deltas."""

    def __init__(self, *, max_chars: int = 240) -> None:
        self.max_chars = max_chars
        self._buffer = ""

    @property
    def pending(self) -> str:
        return self._buffer

    def feed(self, delta: str) -> list[str]:
        self._buffer += delta
        return self._drain(final=False)

    def flush(self) -> list[str]:
        return self._drain(final=True)

    def _drain(self, *, final: bool) -> list[str]:
        sentences: list[str] = []
        while True:
            cut = self._next_boundary(final=final)
            if cut is None:
                break
            sentence = self._buffer[:cut].strip()
            self._buffer = self._buffer[cut:].lstrip()
            if sentence:
                sentences.append(sentence)
        if final:
            remainder = self._buffer.strip()
            if remainder:
                sentences.append(remainder)
                self._buffer = ""
        return sentences

    def _next_boundary(self, *, final: bool) -> int | None:
        for match in _BOUNDARY.finditer(self._buffer):
            end = match.end()
            if end < len(self._buffer) and not self._buffer[end].isspace():
                continue
            token = self._previous_token(match.start())
            if token.lower().rstrip(".") in _ABBREVIATIONS:
                continue
            return end
        if final:
            return None
        if len(self._buffer) > self.max_chars:
            window = self._buffer[: self.max_chars]
            cut = window.rfind(", ")
            if cut < 0:
                cut = window.rfind(" ")
            if cut > 0:
                return cut + 1
        return None

    def _previous_token(self, end: int) -> str:
        prefix = self._buffer[:end].rstrip()
        if not prefix:
            return ""
        return prefix.rsplit(None, 1)[-1]
