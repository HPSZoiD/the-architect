import io
import sys

from architect.cli import build_parser, main
from architect.cli.chat import _configure_stdio


def test_chat_is_a_subcommand_with_verbose_flag():
    args = build_parser().parse_args(["chat", "--verbose"])
    assert args.command == "chat"
    assert args.verbose is True


def test_chat_config_dir_defaults_to_none():
    args = build_parser().parse_args(["chat"])
    assert args.config_dir is None
    assert args.verbose is False


def test_voice_is_a_subcommand_with_flags():
    args = build_parser().parse_args(["voice", "--verbose", "--list-devices"])
    assert args.command == "voice"
    assert args.verbose is True
    assert args.list_devices is True
    assert args.config_dir is None


def test_no_command_returns_usage_error(capsys):
    assert main([]) == 2
    assert "usage:" in capsys.readouterr().out.lower()


class _ReconfigurableStream:
    def __init__(self):
        self.kwargs = None

    def reconfigure(self, **kwargs):
        self.kwargs = kwargs


def test_configure_stdio_uses_utf8(monkeypatch):
    stdout = _ReconfigurableStream()
    stderr = _ReconfigurableStream()
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", stderr)
    _configure_stdio()
    assert stdout.kwargs == {"encoding": "utf-8", "errors": "replace"}
    assert stderr.kwargs == {"encoding": "utf-8", "errors": "replace"}


def test_configure_stdio_ignores_streams_without_reconfigure(monkeypatch):
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    _configure_stdio()
