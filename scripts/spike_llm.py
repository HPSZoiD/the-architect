"""P0-T7 spike: call fast and heavy providers with a trivial prompt through a
minimal common interface, measuring time-to-first-token (TTFT) and total time.

Reads models from config.yaml and secrets from .env:
  ARCHITECT_FAST_API_KEY / ARCHITECT_HEAVY_API_KEY (+ optional base URLs
  ARCHITECT_FAST_BASE_URL / ARCHITECT_HEAVY_BASE_URL; for anthropic provider
  the heavy model is called via the Anthropic Messages API).

Usage:
    .venv\\Scripts\\python.exe scripts\\spike_llm.py [--tier fast|heavy|both]
Target: fast TTFT < 1.0 s.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from architect.core.settings import ConfigError, Settings

PROMPT = "Reply with exactly one word: ping."
# gpt-oss and other reasoning models spend tokens on reasoning before content
MAX_TOKENS = 120


class TierNotConfiguredError(Exception):
    pass


def env_key(env_name: str) -> str | None:
    """Read from `.env` then OS env. Empty string counts as set (keyless endpoints)."""
    try:
        from dotenv import dotenv_values

        local = dotenv_values(Path.cwd() / ".env").get(env_name)
    except Exception:
        local = None
    if local is not None:
        return local
    return os.environ.get(env_name)


def provider_cfg(settings: Settings, tier: str) -> tuple[str, str, str, str | None]:
    cfg = getattr(settings.model, tier)
    provider = cfg.provider
    model = cfg.model
    env_slug = "FAST" if tier == "fast" else "HEAVY"
    key_name = f"ARCHITECT_{env_slug}_API_KEY"
    url_name = f"ARCHITECT_{env_slug}_BASE_URL"
    key = env_key(key_name)
    if key is None:
        raise TierNotConfiguredError(
            f"Set {key_name} in .env first (see .env.example). "
            f"(Empty value is OK for keyless local endpoints like {url_name}.) "
            f"Skipping {tier} tier."
        )
    base_url = env_key(url_name)
    if base_url is None and provider in ("openai_compatible", "groq"):
        base_url = "https://api.groq.com/openai/v1"
    return provider, model, key, base_url


async def stream_openai_compatible(
    provider: str, model: str, key: str, base_url: str | None, prompt: str
) -> AsyncIterator[str]:
    from openai import AsyncOpenAI

    kwargs: dict[str, Any] = {
        "api_key": key or "local"
    }  # sentinels needed by SDK, ignored by keyless servers
    if provider in ("openai_compatible", "groq") and base_url:
        kwargs["base_url"] = base_url
    client = AsyncOpenAI(**kwargs)
    try:
        stream = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=MAX_TOKENS,
            stream=True,
            extra_headers={"X-Request-ID": uuid.uuid4().hex[:16]},
        )
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
    finally:
        await client.close()


async def stream_anthropic(model: str, key: str, prompt: str) -> AsyncIterator[str]:
    import anthropic

    base_url = env_key("ARCHITECT_HEAVY_BASE_URL")
    client = anthropic.AsyncAnthropic(api_key=key, base_url=base_url or None)
    try:
        async with client.messages.stream(
            model=model,
            max_tokens=MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            async for text in stream.text_stream:
                yield text
    finally:
        await client.close()


async def measure_tier(settings: Settings, tier: str) -> dict:
    provider, model, key, base_url = provider_cfg(settings, tier)
    print(f"\n== {tier.upper()} tier: provider={provider} model={model} ==\n   base_url={base_url}")

    first_token: float | None = None
    collected: list[str] = []
    start = time.perf_counter()
    if provider == "anthropic":
        gen = stream_anthropic(model, key, PROMPT)
    else:
        gen = stream_openai_compatible(provider, model, key, base_url, PROMPT)
    async for token in gen:
        if first_token is None:
            first_token = time.perf_counter() - start
        collected.append(token)
    total = time.perf_counter() - start

    text = "".join(collected).strip()
    if first_token is None:
        print(
            "No content tokens captured (only reasoning/empty deltas). Increase MAX_TOKENS or check the model."
        )
        return {
            "tier": tier,
            "provider": provider,
            "model": model,
            "ttft_s": None,
            "total_s": total,
            "reply": "",
            "note": "no content token",
        }
    print(f"TTFT: {first_token:.3f}s | total: {total:.3f}s | reply: {text!r}")
    target_pass = tier == "fast" and first_token < 1.0
    print(f"Target ttft<1.0s (fast): {'PASS' if target_pass else 'see BENCHMARKS.md'}")
    return {
        "tier": tier,
        "provider": provider,
        "model": model,
        "ttft_s": first_token,
        "total_s": total,
        "reply": text,
    }


async def run(tiers: list[str]) -> int:
    settings = Settings.load(Path.cwd())
    results = []
    status = 0
    for tier in tiers:
        try:
            results.append(await measure_tier(settings, tier))
        except ConfigError as exc:
            print(f"SKIP {tier}: {exc}")
        except TierNotConfiguredError as exc:
            print(f"SKIP {tier}: {exc}")
            status = 2
        except Exception as exc:
            print(f"ERROR {tier}: {type(exc).__name__}: {exc}")
            status = 1
    return status


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tier", choices=["fast", "heavy", "both"], default="both")
    args = parser.parse_args()
    tiers = ["fast", "heavy"] if args.tier == "both" else [args.tier]
    return asyncio.run(run(tiers))


if __name__ == "__main__":
    sys.exit(main())
