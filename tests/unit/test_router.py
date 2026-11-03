import pytest

from architect.brain.router import Router
from architect.core.settings import RouterConfig


def make_router(**overrides):
    return Router(RouterConfig(**overrides))


def test_short_neutral_input_routes_fast():
    decision = make_router().decide("Hello there")
    assert decision.tier == "fast"
    assert decision.reason == "default fast"
    assert decision.override is False


def test_keyword_routes_heavy():
    decision = make_router().decide("Can you plan my week?")
    assert decision.tier == "heavy"
    assert "plan" in decision.reason


def test_keyword_requires_whole_word():
    decision = make_router().decide("The planet is blue.")
    assert decision.tier == "fast"


def test_long_input_routes_heavy():
    decision = make_router(heavy_min_chars=20).decide("x" * 20)
    assert decision.tier == "heavy"
    assert "length" in decision.reason


def test_manual_overrides_win():
    router = make_router()
    fast = router.decide("analyze and plan this", override="fast")
    heavy = router.decide("hello", override="heavy")
    assert fast.tier == "fast" and fast.override
    assert heavy.tier == "heavy" and heavy.override


def test_invalid_override_raises():
    with pytest.raises(ValueError):
        make_router().decide("hello", override="medium")


def test_empty_input_routes_fast():
    decision = make_router().decide("   ")
    assert decision.tier == "fast"
    assert decision.reason == "empty input"


def test_custom_keywords_are_used():
    router = make_router(heavy_keywords=["deep dive"])
    assert router.decide("Let us do a deep dive").tier == "heavy"
    assert router.decide("Let us plan").tier == "fast"
