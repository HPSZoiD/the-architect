"""P0-T4: verify the chosen stack installs, imports, and report versions.

Usage: .venv\\Scripts\\python.exe scripts\\verify_stack.py [--json]

Checks the base and audio dependency sets individually so a failed audio
import is reported without crashing the whole run. Exit code 0 only if every
optional group that was requested imported cleanly.
"""

from __future__ import annotations

import argparse
import importlib
import json
import platform
import sys
from collections.abc import Mapping

BASE = {
    "pydantic": "pydantic",
    "pydantic-settings": "pydantic_settings",
    "PyYAML": "yaml",
    "python-dotenv": "dotenv",
    "openai": "openai",
    "anthropic": "anthropic",
    "httpx": "httpx",
    "pytest": "pytest",
    "ruff": None,  # CLI tool, checked separately
    "mypy": None,  # CLI tool, checked separately
}

AUDIO = {
    "faster-whisper": "faster_whisper",
    "kokoro": "kokoro",
    "openwakeword": "openwakeword",
    "sounddevice": "sounddevice",
    "soundfile": "soundfile",
    "numpy": "numpy",
    "onnxruntime": "onnxruntime",
    "torch": "torch",
}


def module_version(mod: object) -> str:
    return str(getattr(mod, "__version__", "unknown"))


def import_report(group: str, packages: Mapping[str, str | None]) -> tuple[list[dict], bool]:
    results: list[dict] = []
    all_ok = True
    for dist_name, module_name in packages.items():
        entry: dict = {"package": dist_name, "status": "OK"}
        if module_name is None:
            entry["status"] = "SKIP"
            entry["reason"] = "CLI tool; verified by command exit code"
            results.append(entry)
            continue
        try:
            mod = importlib.import_module(module_name)
            entry["version"] = module_version(mod)
        except Exception as exc:
            entry["status"] = "FAIL"
            entry["error"] = f"{type(exc).__name__}: {exc}"
            all_ok = False
        results.append(entry)
    return results, all_ok


def cli_exit_code(cmd: str) -> int:
    import subprocess

    try:
        proc = subprocess.run(
            [sys.executable, "-m", cmd, "--version"],
            capture_output=True,
            timeout=60,
        )
        return proc.returncode
    except Exception:
        return 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    base_results, base_ok = import_report("base", BASE)
    audio_results, audio_ok = import_report("audio", AUDIO)
    tool_results = [
        {"package": name, "status": "OK" if cli_exit_code(name) == 0 else "FAIL"}
        for name in ("pytest", "ruff", "mypy")
    ]

    env = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "executable": sys.executable,
    }
    report = {
        "environment": env,
        "base": base_results,
        "audio": audio_results,
        "tools": tool_results,
    }

    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Python {env['python']} ({env['platform']}, {env['machine']})")
        print(f"Interpreter: {env['executable']}")
        print()
        for group, rows in (
            ("BASE", base_results),
            ("AUDIO", audio_results),
            ("TOOLS", tool_results),
        ):
            print(f"== {group} ==")
            for row in rows:
                status = row["status"]
                line = f"  {row['package']:<22} {status:<5} {row.get('version', '')}"
                if status == "FAIL":
                    line += f"\n      error: {row.get('error')}"
                print(line)
        print()
        failed = [r for r in base_results + audio_results + tool_results if r["status"] == "FAIL"]
        if failed:
            print(f"FAILURES: {len(failed)} -> {[r['package'] for r in failed]}")
        else:
            print("ALL OK")

    return 0 if (base_ok and audio_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
