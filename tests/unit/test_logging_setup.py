import json
import logging

from architect.core.logging_setup import JsonlFormatter, setup_logging


def _record(msg: str = "hello", **extra: object) -> logging.LogRecord:
    record = logging.LogRecord(
        name="architect.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=(),
        exc_info=None,
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_logs_are_json_lines_with_required_fields(tmp_path):
    setup_logging(level="INFO", log_dir=tmp_path / "logs", console=False)
    logging.getLogger("architect").info("turn complete", extra={"duration_ms": 123})
    files = list((tmp_path / "logs").iterdir())
    assert len(files) == 1
    payload = json.loads(files[0].read_text(encoding="utf-8").splitlines()[0])
    for key in ("ts", "level", "logger", "msg"):
        assert key in payload
    assert payload["duration_ms"] == 123
    assert payload["logger"] == "architect"


def test_log_directory_created(tmp_path):
    target = tmp_path / "nested" / "logs"
    setup_logging(level="INFO", log_dir=target, console=False)
    assert target.exists()


def test_secrets_redacted():
    fmt = JsonlFormatter()
    text = fmt.format(_record(msg="using api_key=sk-abcdefgh12345678 ok"))
    assert "sk-abcdefgh12345678" not in text
    assert "redacted" in text


def test_env_var_style_secret_redacted():
    fmt = JsonlFormatter()
    text = fmt.format(_record(msg="config uses ARCHITECT_FAST_API_KEY=gsk_deadbeef12345678"))
    assert "gsk_deadbeef12345678" not in text


def test_record_has_no_audio_content():
    fmt = JsonlFormatter()
    out = json.loads(fmt.format(_record(msg="spi", detail={"samples": [0] * 4})))
    assert "samples" not in out
