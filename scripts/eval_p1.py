"""Phase 1 eval runner (P1-T9).

Default mode checks router tiers against `tests/eval/p1_cases.yaml` (offline,
no API calls). `--live` additionally runs tool-use cases through the real
configured providers and checks that the expected tool was called.

Usage:
    .venv\\Scripts\\python.exe scripts\\eval_p1.py
    .venv\\Scripts\\python.exe scripts\\eval_p1.py --live
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from architect.brain.agent import Agent  # noqa: E402
from architect.brain.conversation import ConversationState  # noqa: E402
from architect.brain.llm import LLMProvider, build_provider  # noqa: E402
from architect.brain.prompts import PromptBuilder  # noqa: E402
from architect.brain.router import Router  # noqa: E402
from architect.core.settings import Settings  # noqa: E402
from architect.tools import default_registry  # noqa: E402

CASES_PATH = ROOT / "tests" / "eval" / "p1_cases.yaml"


def load_cases(path: Path = CASES_PATH) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path} must contain a YAML list of cases.")
    return data


def route_cases(cases: list[dict[str, Any]], router: Router) -> list[dict[str, Any]]:
    results = []
    for case in cases:
        decision = router.decide(case["input"])
        results.append(
            {
                "id": case["id"],
                "expected": case["expect_tier"],
                "actual": decision.tier,
                "ok": decision.tier == case["expect_tier"],
                "reason": decision.reason,
            }
        )
    return results


def print_route_table(results: list[dict[str, Any]]) -> None:
    print(f"{'id':<10} {'expected':<9} {'actual':<7} {'result':<7} reason")
    print("-" * 78)
    for row in results:
        status = "PASS" if row["ok"] else "FAIL"
        print(
            f"{row['id']:<10} {row['expected']:<9} {row['actual']:<7} {status:<7} {row['reason']}"
        )


async def live_tool_cases(cases: list[dict[str, Any]], settings: Settings) -> list[dict[str, Any]]:
    registry = default_registry()
    router = Router(settings.router)
    builder = PromptBuilder()
    providers: dict[str, LLMProvider] = {}

    def get_provider(tier: str) -> LLMProvider:
        if tier not in providers:
            providers[tier] = build_provider(getattr(settings.model, tier), tier)
        return providers[tier]

    results: list[dict[str, Any]] = []
    try:
        for case in cases:
            if "expect_tool" not in case:
                continue
            conversation = ConversationState(
                system_prompt=builder.build(profile=settings.profile, tools=registry.list_tools()),
                token_budget=settings.agent.history_token_budget,
            )
            agent = Agent(
                get_provider=get_provider,
                registry=registry,
                router=router,
                conversation=conversation,
                max_tool_steps=settings.agent.max_tool_steps,
            )
            result = await agent.run(case["input"])
            called = [entry["name"] for entry in result.tool_calls]
            results.append(
                {
                    "id": case["id"],
                    "expected": case["expect_tool"],
                    "actual": ", ".join(called) or "(none)",
                    "ok": case["expect_tool"] in called,
                }
            )
    finally:
        for provider in providers.values():
            await provider.aclose()
    return results


def print_tool_table(results: list[dict[str, Any]]) -> None:
    print(f"\n{'id':<10} {'expected':<9} {'actual':<14} result")
    print("-" * 52)
    for row in results:
        print(
            f"{row['id']:<10} {row['expected']:<9} {row['actual']:<14} "
            f"{'PASS' if row['ok'] else 'FAIL'}"
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="run tool cases against real providers")
    parser.add_argument("--config-dir", default=str(ROOT))
    args = parser.parse_args()

    cases = load_cases()
    settings = Settings.load(args.config_dir)
    router = Router(settings.router)

    routing = route_cases(cases, router)
    print_route_table(routing)
    passed = sum(row["ok"] for row in routing)
    print(f"\nRouting: {passed}/{len(routing)} passed")

    ok = passed == len(routing)
    if args.live:
        live = asyncio.run(live_tool_cases(cases, settings))
        print_tool_table(live)
        live_passed = sum(row["ok"] for row in live)
        print(f"\nTool use: {live_passed}/{len(live)} passed")
        ok = ok and live_passed == len(live)

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
