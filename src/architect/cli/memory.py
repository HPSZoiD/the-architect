"""CLI commands for user memory management (P4-T6)."""

from __future__ import annotations

import sys

from architect.memory.facts import FactStore


def run_memory(
    *,
    action: str,
    output_file: str | None = None,
    force: bool = False,
    db_path: str = "~/.architect/memory.sqlite",
) -> int:
    store = FactStore(db_path=db_path)

    if action == "export":
        json_data = store.export_json()
        if output_file:
            with open(output_file, "w", encoding="utf-8") as f:
                f.write(json_data)
            print(f"Memory facts exported to {output_file}")
        else:
            print(json_data)
        return 0

    if action == "wipe":
        if not force:
            ans = input("Are you sure you want to permanently wipe all stored facts? [y/N]: ")
            if ans.strip().lower() not in ("y", "yes"):
                print("Aborted.")
                return 1

        count_before = len(store.list_facts())
        store.wipe()
        print(f"Memory wiped successfully. Deleted {count_before} facts.")
        return 0

    print(f"Unknown memory action: {action}", file=sys.stderr)
    return 1

