"""In-process event bus (P0-T3).

Synchronous, simple pub/sub: `bus.on("transcript", fn)` then `bus.emit(...)`.
Coroutine handlers are supported and awaited by :meth:`emit_async`.
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Awaitable, Callable
from typing import Any

Handler = Callable[..., Any]
AsyncHandler = Callable[..., Awaitable[Any]]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = {}

    def on(self, event: str, handler: Handler) -> None:
        self._handlers.setdefault(event, []).append(handler)

    def off(self, event: str, handler: Handler) -> None:
        self._handlers.get(event, []).remove(handler)

    def emit(self, event: str, /, *args: Any, **kwargs: Any) -> None:
        for handler in list(self._handlers.get(event, [])):
            result = handler(*args, **kwargs)
            if inspect.iscoroutine(result):
                # Guard against accidentally calling async handlers from sync paths.
                result.close()

    async def emit_async(self, event: str, /, *args: Any, **kwargs: Any) -> None:
        coros: list[Awaitable[Any]] = []
        for handler in list(self._handlers.get(event, [])):
            result = handler(*args, **kwargs)
            if inspect.isawaitable(result):
                coros.append(result)
            elif inspect.iscoroutinefunction(handler):
                coros.append(handler(*args, **kwargs))
        if coros:
            await asyncio.gather(*coros)
