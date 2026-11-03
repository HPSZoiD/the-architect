from pathlib import Path

import yaml

from architect.brain.router import Router
from architect.core.settings import RouterConfig

CASES_PATH = Path(__file__).resolve().parent.parent / "eval" / "p3_cases.yaml"


def test_p3_cases_yaml_is_valid():
    assert CASES_PATH.is_file()
    data = yaml.safe_load(CASES_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert len(data) >= 20

    ids = set()
    for case in data:
        assert "id" in case
        assert "input" in case
        assert "expect_tier" in case
        assert case["id"] not in ids, f"Duplicate case ID: {case['id']}"
        ids.add(case["id"])


def test_p3_cases_router_accuracy():
    data = yaml.safe_load(CASES_PATH.read_text(encoding="utf-8"))
    router = Router(RouterConfig())

    correct = 0
    for case in data:
        decision = router.decide(case["input"])
        if decision.tier == case["expect_tier"]:
            correct += 1

    accuracy = correct / len(data)
    assert accuracy >= 0.9, f"P3 router accuracy {accuracy:.1%} below 90% target"
