"""Interactive text REPL (P1-T8).

`architect chat` streams responses, supports manual routing overrides, and
prints routing decisions and tool calls when `--verbose` is set.
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from architect.brain.agent import Agent, AgentEvent
from architect.brain.conversation import ConversationState
from architect.brain.llm import LLMError, LLMProvider, build_provider
from architect.brain.prompts import PromptBuilder
from architect.brain.router import Router
from architect.core.logging_setup import get_logger, setup_logging
from architect.core.settings import ConfigError, Settings
from architect.tools import default_registry

HELP_TEXT = """Commands:
  /fast    force the fast tier for subsequent turns
  /heavy   force the heavy tier for subsequent turns
  /auto    clear the manual routing override
  /reset   clear conversation history
  /quit    exit
  /help    show this help"""


def _configure_stdio() -> None:
    """Use UTF-8 on the console so LLM output cannot crash the CP1252 encoder."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue


async def run_chat(*, verbose: bool = False, config_dir: str | None = None) -> int:
    _configure_stdio()
    try:
        settings = Settings.load(config_dir)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    setup_logging(settings.logging.level, settings.logging.dir, console=False)
    logger = get_logger("cli.chat")
    builder = PromptBuilder()
    registry = default_registry(settings=settings)
    router = Router(settings.router)
    conversation = ConversationState(
        system_prompt=builder.build(profile=settings.profile, tools=registry.list_tools()),
        token_budget=settings.agent.history_token_budget,
    )

    async def cli_confirm(tool: Any, args: dict[str, Any], prompt_reason: str) -> bool:
        print(f"\n[CONFIRMATION REQUIRED] {prompt_reason}")
        print(f"Tool: {tool.name}")
        print(f"Arguments: {json.dumps(args, indent=2)}")
        ans = await asyncio.to_thread(input, "Authorize this action? [y/N]: ")
        return ans.strip().lower() in ("y", "yes")

    providers: dict[str, LLMProvider] = {}

    def get_provider(tier: str) -> LLMProvider:
        if tier not in providers:
            config = getattr(settings.model, tier)
            providers[tier] = build_provider(config, tier)
        return providers[tier]

    agent = Agent(
        get_provider=get_provider,
        registry=registry,
        router=router,
        conversation=conversation,
        max_tool_steps=settings.agent.max_tool_steps,
        confirm_fn=cli_confirm,
    )

    print("The Architect - text brain. Type /help for commands, /quit to exit.")
    override: str | None = None

    try:
        while True:
            try:
                line = await asyncio.to_thread(input, "you> ")
            except EOFError:
                print()
                break
            text = line.strip()
            if not text:
                continue

            command = text.lower()
            if command in {"/quit", "/exit"}:
                break
            if command == "/help":
                print(HELP_TEXT)
                continue
            if command == "/fast":
                override = "fast"
                print("Routing override: fast")
                continue
            if command == "/heavy":
                override = "heavy"
                print("Routing override: heavy")
                continue
            if command == "/auto":
                override = None
                print("Routing override cleared (auto).")
                continue
            if command == "/reset":
                conversation.reset()
                print("Conversation reset.")
                continue
            if text.startswith("/"):
                print("Unknown command. Type /help for the list.")
                continue

            printed_text = False
            had_error = False

            def on_event(event: AgentEvent) -> None:
                nonlocal printed_text, had_error
                if event.type == "text_delta":
                    sys.stdout.write(event.text)
                    sys.stdout.flush()
                    printed_text = True
                elif event.type == "error":
                    had_error = True
                    print(f"\n[error] {event.text}", file=sys.stderr)
                elif event.type == "routing" and verbose:
                    print(f"[route] {event.tier} ({event.reason})")
                elif event.type == "tool_call" and verbose:
                    print(f"\n[tool] {event.name}({event.arguments})")
                elif event.type == "tool_result" and verbose:
                    print(f"[tool result] {event.result}")

            try:
                result = await agent.run(text, override=override, on_event=on_event)
            except LLMError as exc:
                print(f"\nLLM error: {exc}", file=sys.stderr)
                logger.error("llm error", extra={"event": "llm_error", "detail": str(exc)})
                continue

            if printed_text:
                print()
            elif result.text and not had_error:
                print(result.text)
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        for provider in providers.values():
            await provider.aclose()

    return 0
