"""Typed configuration loading (P0-T2).

Loads `config.yaml` (non-secret config) + `.env` / environment (secrets).
Secrets are never stored in config.yaml. All provider/model choices come from
here - never hard-coded.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Self

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field

DEFAULT_CONFIG_FILENAMES = ("config.yaml", "config.yml")

DEFAULT_HEAVY_KEYWORDS = (
    "plan",
    "analyze",
    "analyse",
    "analysis",
    "strategy",
    "strategic",
    "architecture",
    "design",
    "compare",
    "comparison",
    "evaluate",
    "evaluation",
    "research",
    "roadmap",
    "debug",
    "refactor",
    "trade-off",
    "tradeoff",
    "pros and cons",
    "step by step",
    "break down",
    "multi-step",
    "prioritize",
    "prioritise",
    "synthesize",
    "synthesise",
    "outline",
    "recommend",
    "framework",
    "root cause",
    "system design",
    "long-term",
)


class ConfigError(Exception):
    """Raised when the configuration is missing, malformed, or incomplete."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LLMConfig(_Strict):
    provider: str = "openai_compatible"
    model: str
    temperature: float = 0.3
    timeout_s: float = 30.0
    max_tokens: int = 1024
    max_retries: int = 2
    retry_backoff_s: float = 0.5


class ModelConfig(_Strict):
    fast: LLMConfig
    heavy: LLMConfig


class RouterConfig(_Strict):
    """Thresholds for the rule-based fast/heavy router (P1-T4)."""

    heavy_min_chars: int = 280
    heavy_keywords: list[str] = Field(default_factory=lambda: list(DEFAULT_HEAVY_KEYWORDS))


class AgentConfig(_Strict):
    max_tool_steps: int = 5
    history_token_budget: int = 6000


DEFAULT_HALLUCINATION_FILTERS = (
    "thank you",
    "thanks for watching",
    "thanks for listening",
    "please subscribe",
    "subscribe",
    "subtitles by",
    "amara.org",
    "you",
    "bye",
    "the end",
    "blank audio",
    "silence",
    "music",
)


class VADConfig(_Strict):
    energy_threshold: float = 0.012
    noise_ratio: float = 2.5
    noise_alpha: float = 0.95


class PushToTalkConfig(_Strict):
    enabled: bool = True
    hotkey: str = "ctrl+alt+space"
    use_global_hotkey: bool = True


class WakeWordConfig(_Strict):
    enabled: bool = False
    model: str = "hey_jarvis"
    threshold: float = 0.5


class WhisperVADConfig(_Strict):
    """Silero-VAD parameters passed to faster-whisper when vad_filter=True.

    Defaults are tuned for our short-clip pipeline (700 ms silence endpointing):
    - min_silence_duration_ms=200 so Whisper doesn't wait 2 s before closing a segment.
    - speech_pad_ms=200 preserves a small context pad at clip boundaries.
    """

    threshold: float = 0.5
    min_speech_duration_ms: int = 0
    min_silence_duration_ms: int = 200
    speech_pad_ms: int = 200
    max_speech_duration_s: float = 30


class STTConfig(_Strict):
    model_size: str = "base.en"
    device: str = "auto"
    compute_type: str = "auto"
    language: str | None = "en"
    beam_size: int = 1
    vad_filter: bool = True
    vad_parameters: WhisperVADConfig = Field(default_factory=WhisperVADConfig)
    hallucination_filters: list[str] = Field(
        default_factory=lambda: list(DEFAULT_HALLUCINATION_FILTERS)
    )


class TTSConfig(_Strict):
    voice: str = "af_heart"
    speed: float = 1.0
    lang_code: str = "a"
    sample_rate: int = 24000


class AudioConfig(_Strict):
    input_device: int | None = None
    output_device: int | None = None
    sample_rate: int = 16000
    silence_timeout_ms: int = 700
    frame_ms: int = 30
    min_utterance_ms: int = 300
    max_utterance_s: float = 30.0
    pre_roll_ms: int = 200
    no_speech_timeout_s: float = 10.0
    barge_in_multiplier: float = 2.0
    chime_enabled: bool = True
    vad: VADConfig = VADConfig()
    push_to_talk: PushToTalkConfig = PushToTalkConfig()
    wake_word: WakeWordConfig = WakeWordConfig()
    stt: STTConfig = STTConfig()
    tts: TTSConfig = TTSConfig()


class PathsConfig(_Strict):
    journal_dir: str = "~/Journal"
    allowed_paths: list[str] = Field(
        default_factory=lambda: ["~/Journal", "~/Documents/SecondBrain", "~/Schedule"]
    )


class SecurityConfig(_Strict):
    dangerous_tools_enabled: bool = False
    allowed_apps: list[str] = Field(
        default_factory=lambda: ["notepad", "calculator", "calc", "explorer"]
    )
    audit_log: str = "~/.architect/audit.jsonl"
    confirm_timeout_s: float = 15.0


class LoggingConfig(_Strict):
    level: str = "INFO"
    dir: str = "~/.architect/logs"


class FeaturesConfig(_Strict):
    voice_enabled: bool = False
    wake_word_enabled: bool = False


class ProfileConfig(_Strict):
    name: str = "Architect"
    user_address: str = "sir"


class Settings(_Strict):
    """Root settings object. Secrets are read via `secret()` from the env."""

    profile: ProfileConfig = ProfileConfig()
    model: ModelConfig
    router: RouterConfig = RouterConfig()
    agent: AgentConfig = AgentConfig()
    audio: AudioConfig = AudioConfig()
    paths: PathsConfig = PathsConfig()
    security: SecurityConfig = SecurityConfig()
    logging: LoggingConfig = LoggingConfig()
    features: FeaturesConfig = FeaturesConfig()

    @classmethod
    def load(cls, config_dir: str | Path | None = None) -> Self:
        """Load settings from `<config_dir>/config.yaml`.

        `config_dir` defaults to the current working directory, so users can
        override settings per project. Missing file is an error; missing
        optional sections get defaults.
        """
        base = Path(config_dir) if config_dir else Path.cwd()
        path = _find_config(base)
        if path is None:
            hint = ", ".join(DEFAULT_CONFIG_FILENAMES)
            raise ConfigError(
                f"Configuration file not found: looked for {hint} in {base}. "
                "Create a config.yaml (see .env.example and README.md)."
            )
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ConfigError(f"Configuration file {path} is not valid YAML: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError(
                f"Configuration file {path} must contain a YAML mapping at top level."
            )
        try:
            return cls.model_validate(raw)
        except Exception as exc:  # pydantic.ValidationError and friends
            raise ConfigError(f"Configuration file {path} is invalid: {exc}") from exc

    def secret(self, key: str, *, required: bool = True) -> str | None:
        """Read a secret from the environment / .env.

        Uses nested key naming: e.g. `model.fast.api_key` ->
        env var `ARCHITECT_MODEL_FAST_API_KEY` (dotenv-supported).
        """
        env_name = f"ARCHITECT_{key.upper().replace('.', '_')}"
        value = env_value(env_name) or None
        if value is None and required:
            raise ConfigError(
                f"Missing required secret '{env_name}'. "
                "Add it to your .env file (see .env.example)."
            )
        return value


def env_value(name: str) -> str | None:
    """Return an env value from `.env` then the OS environment.

    Unlike :func:`Settings.secret`, an empty string is preserved. This matters
    for keyless OpenAI-compatible endpoints where an empty key is intentional.
    """
    value = dotenv_values(".env").get(name)
    if value is None:
        value = os.environ.get(name)
    return value


def _find_config(base: Path) -> Path | None:
    for name in DEFAULT_CONFIG_FILENAMES:
        candidate = base / name
        if candidate.is_file():
            return candidate
    return None


def deep_get(data: dict[str, Any], dotted_key: str) -> Any | None:
    """Fetch a nested value from raw config by dotted path (for tests/scripts)."""
    cur: Any = data
    for part in dotted_key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur
