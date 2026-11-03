from typing import Any, ClassVar

import pytest

from architect.tools import (
    RiskLevel,
    Tool,
    ToolExecutionError,
    ToolRegistry,
    ToolValidationError,
    UnknownToolError,
    default_registry,
)


def test_default_registry_has_expected_tools():
    registry = default_registry()
    names = {tool.name for tool in registry.list_tools()}
    assert names == {"get_time", "echo"}
    schemas = registry.schemas()
    assert all(schema["type"] == "function" for schema in schemas)


async def test_echo_returns_text():
    registry = default_registry()
    assert await registry.execute("echo", {"text": "hi"}) == "hi"


async def test_get_time_returns_timestamp():
    registry = default_registry()
    result = await registry.execute("get_time", {})
    assert "T" in result
    assert result[:4].isdigit()


async def test_unknown_tool_raises():
    with pytest.raises(UnknownToolError):
        await default_registry().execute("nope", {})


async def test_missing_required_argument_raises_validation_error():
    with pytest.raises(ToolValidationError):
        await default_registry().execute("echo", {})


async def test_unexpected_argument_rejected():
    with pytest.raises(ToolValidationError):
        await default_registry().execute("echo", {"text": "hi", "extra": 1})


async def test_wrong_type_rejected():
    with pytest.raises(ToolValidationError):
        await default_registry().execute("echo", {"text": 5})


async def test_boolean_is_not_an_integer():
    class NumberTool(Tool):
        name = "number"
        description = "takes an integer"
        parameters: ClassVar[dict[str, Any]] = {
            "type": "object",
            "properties": {"n": {"type": "integer"}},
            "required": ["n"],
        }
        risk_level = RiskLevel.SAFE

        async def run(self, args):
            return str(args["n"])

    registry = ToolRegistry([NumberTool()])
    with pytest.raises(ToolValidationError):
        await registry.execute("number", {"n": True})


async def test_tool_exception_is_wrapped():
    class BrokenTool(Tool):
        name = "broken"
        description = "always fails"
        parameters: ClassVar[dict[str, Any]] = {"type": "object", "properties": {}}

        async def run(self, args):
            raise RuntimeError("kaboom")

    registry = ToolRegistry([BrokenTool()])
    with pytest.raises(ToolExecutionError) as excinfo:
        await registry.execute("broken", {})
    assert "kaboom" in str(excinfo.value)


def test_duplicate_registration_rejected():
    registry = default_registry()
    with pytest.raises(ValueError):
        registry.register(default_registry().get("echo"))


def test_tool_without_name_rejected():
    class Nameless(Tool):
        description = "no name"
        parameters: ClassVar[dict[str, Any]] = {"type": "object", "properties": {}}

        async def run(self, args):
            return None

    with pytest.raises(ValueError):
        ToolRegistry([Nameless()])
