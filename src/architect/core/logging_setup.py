"""Structured logging (P0-T3).

JSON lines to `~/.architect/logs/` (configurable), with a console echo.
Never log full audio or secrets; a sanitizer redacts obvious key material.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SECRET_PATTERNS = (
    re.compile(r"(api[_-]?key\s*[=:]\s*)(\S+)", re.IGNORECASE),
    re.compile(r"(authorization\s*:\s*)\S+", re.IGNORECASE),
    re.compile(r"(bearer\s+)\S+", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9]{8,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9]{8,}\b"),
)

_REDACTED = "<redacted>"


def _redact_string(value: str) -> str:
    text = value
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(lambda m: f"{m.group(1)}{_REDACTED}" if m.lastindex else _REDACTED, text)
    return text


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_string(value)
    if isinstance(value, dict):
        return {k: _sanitize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(v) for v in value]
    return value


def sanitize(record: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of `record` with obvious secrets redacted (recursive)."""
    return _sanitize_value(dict(record))


class JsonlFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        for key in ("duration_ms", "state", "event", "detail"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(sanitize(payload), ensure_ascii=False)


def setup_logging(
    level: str = "INFO",
    log_dir: str | Path = "~/.architect/logs",
    console: bool = True,
) -> logging.Handler:
    """Configure the root 'architect' logger. Returns the file handler."""
    resolved_dir = Path(log_dir).expanduser().resolve()
    resolved_dir.mkdir(parents=True, exist_ok=True)
    logfile = resolved_dir / f"{datetime.now(UTC):%Y%m%d}.jsonl"

    root = logging.getLogger("architect")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()
    root.propagate = False

    file_handler = logging.FileHandler(logfile, encoding="utf-8")
    file_handler.setFormatter(JsonlFormatter())
    root.addHandler(file_handler)

    if console:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
        )
        root.addHandler(console_handler)

    return file_handler


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"architect.{name}")
