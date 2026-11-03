"""Command-line entry point."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="architect", description="The Architect")
    subparsers = parser.add_subparsers(dest="command")

    chat = subparsers.add_parser("chat", help="start the interactive text assistant")
    chat.add_argument(
        "--verbose",
        action="store_true",
        help="print routing decisions and tool calls",
    )
    chat.add_argument(
        "--config-dir",
        default=None,
        help="directory containing config.yaml (default: current directory)",
    )

    voice = subparsers.add_parser("voice", help="start the voice loop")
    voice.add_argument(
        "--verbose",
        action="store_true",
        help="print state transitions and routing information",
    )
    voice.add_argument(
        "--config-dir",
        default=None,
        help="directory containing config.yaml (default: current directory)",
    )
    voice.add_argument(
        "--list-devices",
        action="store_true",
        help="list audio devices and exit",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "chat":
            from architect.cli.chat import run_chat

            return asyncio.run(run_chat(verbose=args.verbose, config_dir=args.config_dir))
        if args.command == "voice":
            from architect.cli.voice import run_voice

            return asyncio.run(
                run_voice(
                    verbose=args.verbose,
                    config_dir=args.config_dir,
                    show_devices=args.list_devices,
                )
            )
    except KeyboardInterrupt:
        return 130

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
