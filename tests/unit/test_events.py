import asyncio

import pytest

from architect.core.events import EventBus


def test_on_and_emit_sync():
    bus = EventBus()
    seen = []

    def handler(payload):
        seen.append(payload)

    bus.on("transcript", handler)
    bus.emit("transcript", "hello")
    bus.emit("transcript", "world")
    assert seen == ["hello", "world"]


def test_emit_unknown_event_is_noop():
    bus = EventBus()
    bus.emit("nothing", 1)


def test_off_removes_handler():
    bus = EventBus()
    seen = []

    def handler(payload):
        seen.append(payload)

    bus.on("e", handler)
    bus.off("e", handler)
    bus.emit("e", 1)
    assert seen == []


async def test_emit_async_awaits_async_handlers():
    bus = EventBus()
    seen = []

    async def handler(payload):
        await asyncio.sleep(0)
        seen.append(payload)

    bus.on("x", handler)
    await bus.emit_async("x", 42)
    assert seen == [42]


async def test_emit_async_supports_mixed_handlers():
    bus = EventBus()
    seen = []

    bus.on("x", lambda p: seen.append(("sync", p)))
    bus.on("x", lambda p: seen.append(("sync2", p)))

    async def handler(p):
        seen.append(("async", p))

    bus.on("x", handler)
    await bus.emit_async("x", 7)
    assert ("sync", 7) in seen and ("async", 7) in seen


def test_sync_emit_closes_async_handler():
    bus = EventBus()
    seen = []

    async def handler(p):
        seen.append(p)

    bus.on("y", handler)  # registered by mistake, then called from sync path
    bus.emit("y", 1)  # must not raise
    assert seen == []


def test_exception_in_handler_propagates():
    bus = EventBus()

    def boom():
        raise ValueError("bad")

    bus.on("z", boom)
    with pytest.raises(ValueError):
        bus.emit("z")
