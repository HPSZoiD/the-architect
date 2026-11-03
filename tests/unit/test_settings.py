import pytest
from pydantic import ValidationError

from architect.core.settings import ConfigError, Settings, deep_get


def test_load_full_config(tmp_path):
    (tmp_path / "config.yaml").write_text(
        """
profile:
  name: Korvus
  user_address: chief
model:
  fast:
    provider: openai_compatible
    model: test-fast
    timeout_s: 10
  heavy:
    provider: anthropic
    model: test-heavy
""",
        encoding="utf-8",
    )
    s = Settings.load(tmp_path)
    assert s.profile.name == "Korvus"
    assert s.model.fast.model == "test-fast"
    assert s.model.heavy.provider == "anthropic"
    # Defaults fill the rest
    assert s.audio.sample_rate == 16000
    assert s.features.voice_enabled is False


def test_missing_config_gives_clear_error(tmp_path):
    with pytest.raises(ConfigError) as excinfo:
        Settings.load(tmp_path)
    assert "config.yaml" in str(excinfo.value)
    assert str(tmp_path) in str(excinfo.value)


def test_model_section_required(tmp_path):
    (tmp_path / "config.yaml").write_text("profile:\n  name: X\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        Settings.load(tmp_path)


def test_bad_yaml_gives_clear_error(tmp_path):
    (tmp_path / "config.yaml").write_text("model: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigError) as excinfo:
        Settings.load(tmp_path)
    assert "valid YAML" in str(excinfo.value)


def test_top_level_must_be_mapping(tmp_path):
    (tmp_path / "config.yaml").write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(ConfigError) as excinfo:
        Settings.load(tmp_path)
    assert "mapping" in str(excinfo.value)


def test_unknown_fields_rejected(tmp_path):
    (tmp_path / "config.yaml").write_text(
        "typo_section: 1\nmodel:\n  fast:\n    model: m\n  heavy:\n    model: h\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        Settings.load(tmp_path)


def test_validation_error_is_config_error(tmp_path):
    (tmp_path / "config.yaml").write_text(
        "model:\n  fast: not-an-object\n  heavy:\n    model: h\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError) as excinfo:
        Settings.load(tmp_path)
    assert isinstance(excinfo.value.__cause__, ValidationError)


def test_secret_missing_raises(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Settings.load(_minimal_config(tmp_path))
    with pytest.raises(ConfigError) as excinfo:
        s.secret("test.does_not_exist")
    assert "ARCHITECT_TEST_DOES_NOT_EXIST" in str(excinfo.value)


def test_secret_found_in_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ARCHITECT_ECHO_TOKEN", "e-ch0")
    s = Settings.load(_minimal_config(tmp_path))
    assert s.secret("echo.token") == "e-ch0"


def test_secret_optional_returns_none(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Settings.load(_minimal_config(tmp_path))
    assert s.secret("not.there", required=False) is None


def test_deep_get():
    data = {"a": {"b": {"c": 1}}}
    assert deep_get(data, "a.b.c") == 1
    assert deep_get(data, "a.x.c") is None


def _minimal_config(tmp_path):
    (tmp_path / "config.yaml").write_text(
        "model:\n  fast:\n    model: m\n  heavy:\n    model: h\n", encoding="utf-8"
    )
    return tmp_path
