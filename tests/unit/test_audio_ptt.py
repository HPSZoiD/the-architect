import sys
from types import SimpleNamespace

import pytest

from architect.audio.ptt import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    EventPushToTalk,
    GlobalHotkeyPushToTalk,
    PushToTalkError,
    StdinPushToTalk,
    build_push_to_talk,
    parse_hotkey,
)


def test_parse_hotkey_combines_modifiers_and_key():
    modifiers, key = parse_hotkey("ctrl+alt+space")
    assert modifiers & MOD_CONTROL
    assert modifiers & MOD_ALT
    assert modifiers & MOD_NOREPEAT
    assert key == 0x20


def test_parse_hotkey_supports_shift_and_letters():
    modifiers, key = parse_hotkey("shift+F9")
    assert modifiers & MOD_SHIFT
    assert key == 0x78


@pytest.mark.parametrize("value", ["", "ctrl+alt", "ctrl+a+b", "ctrl+madeup"])
def test_parse_hotkey_rejects_bad_values(value):
    with pytest.raises(PushToTalkError):
        parse_hotkey(value)


async def test_event_push_to_talk_wait_and_trigger():
    ptt = EventPushToTalk()
    await ptt.start()
    ptt.trigger()
    await ptt.wait()
    await ptt.stop()


def test_build_push_to_talk_disabled_returns_none():
    assert build_push_to_talk(SimpleNamespace(enabled=False)) is None


def test_build_push_to_talk_falls_back_to_stdin(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    ptt = build_push_to_talk(
        SimpleNamespace(enabled=True, use_global_hotkey=True, hotkey="ctrl+alt+space")
    )
    assert isinstance(ptt, StdinPushToTalk)


def test_build_push_to_talk_uses_global_hotkey_on_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    ptt = build_push_to_talk(
        SimpleNamespace(enabled=True, use_global_hotkey=True, hotkey="ctrl+alt+space")
    )
    assert isinstance(ptt, GlobalHotkeyPushToTalk)


def test_build_push_to_talk_respects_global_flag(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    ptt = build_push_to_talk(
        SimpleNamespace(enabled=True, use_global_hotkey=False, hotkey="ctrl+alt+space")
    )
    assert isinstance(ptt, StdinPushToTalk)
