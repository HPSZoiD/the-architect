from pathlib import Path

import yaml

CASES = Path(__file__).resolve().parents[1] / "eval" / "p1_cases.yaml"


def load():
    return yaml.safe_load(CASES.read_text(encoding="utf-8"))


def test_eval_set_has_at_least_30_cases():
    assert len(load()) >= 30


def test_eval_set_covers_fast_heavy_and_tools():
    cases = load()
    fast = [c for c in cases if c["expect_tier"] == "fast" and "expect_tool" not in c]
    heavy = [c for c in cases if c["expect_tier"] == "heavy"]
    tools = [c for c in cases if "expect_tool" in c]
    assert len(fast) >= 10
    assert len(heavy) >= 10
    assert len(tools) >= 10


def test_eval_ids_are_unique():
    ids = [case["id"] for case in load()]
    assert len(ids) == len(set(ids))


def test_tool_cases_name_an_expected_tool():
    for case in load():
        if "expect_tool" in case:
            assert case["expect_tool"] in {"get_time", "echo"}
