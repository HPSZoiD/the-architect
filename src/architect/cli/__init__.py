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

    idx = subparsers.add_parser("index", help="manage the notes index")
    idx.add_argument(
        "--rebuild",
        action="store_true",
        help="rebuild index from scratch",
    )
    idx.add_argument(
        "--sync",
        action="store_true",
        help="incrementally sync notes",
    )
    idx.add_argument(
        "--config-dir",
        default=None,
        help="directory containing config.yaml",
    )

    mem = subparsers.add_parser("memory", help="manage user fact memory")
    mem.add_argument(
        "action",
        choices=["export", "wipe"],
        help="action to perform (export or wipe)",
    )
    mem.add_argument(
        "--output",
        "-o",
        dest="output_file",
        default=None,
        help="output file for export",
    )
    mem.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="skip confirmation prompt for wipe",
    )

    dmon = subparsers.add_parser("daemon", help="manage the background daemon service")
    dmon.add_argument(
        "action",
        choices=["start", "stop", "restart", "status"],
        help="daemon action",
    )
    dmon.add_argument(
        "--foreground",
        "-f",
        action="store_true",
        help="run in foreground instead of background",
    )
    dmon.add_argument(
        "--config-dir",
        default=None,
        help="directory containing config.yaml",
    )

    stat = subparsers.add_parser("status", help="show live system status")
    stat.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="output status in JSON format",
    )
    stat.add_argument(
        "--config-dir",
        default=None,
        help="directory containing config.yaml",
    )

    subparsers.add_parser("install-service", help="install daemon to auto-start on user login")
    subparsers.add_parser("uninstall-service", help="uninstall daemon auto-start service")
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
        if args.command == "index":
            from architect.cli.index import run_index

            return run_index(
                rebuild=args.rebuild,
                sync=args.sync,
                config_dir=args.config_dir,
            )
        if args.command == "memory":
            from architect.cli.memory import run_memory

            return run_memory(
                action=args.action,
                output_file=args.output_file,
                force=args.yes,
            )
        if args.command == "daemon":
            from architect.cli.daemon import run_daemon

            return run_daemon(
                action=args.action,
                foreground=args.foreground,
                config_dir=args.config_dir,
            )
        if args.command == "status":
            from architect.cli.daemon import run_daemon

            return run_daemon(
                action="status",
                json_output=getattr(args, "json_output", False),
                config_dir=args.config_dir,
            )
        if args.command == "install-service":
            from architect.daemon.autostart import install_service

            success, msg = install_service()
            print(msg)
            return 0 if success else 1
        if args.command == "uninstall-service":
            from architect.daemon.autostart import uninstall_service

            success, msg = uninstall_service()
            print(msg)
            return 0 if success else 1
    except KeyboardInterrupt:
        return 130

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
