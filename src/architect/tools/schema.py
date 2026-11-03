"""Small JSON Schema validator for tool arguments (P1-T5).

Deliberately dependency-free: only the subset of JSON Schema used by tool
definitions is supported (type, required, properties, additionalProperties,
enum, numeric/length bounds, and array items). This is not a general-purpose
JSON Schema implementation.
"""

from __future__ import annotations

from typing import Any


class SchemaError(ValueError):
    """Raised when an instance does not match a tool's JSON schema."""


_HANDLED_TYPES = {"object", "array", "string", "integer", "number", "boolean", "null"}


def validate_instance(instance: Any, schema: dict[str, Any], path: str = "$") -> None:
    if not isinstance(schema, dict):
        return

    expected = schema.get("type")
    if isinstance(expected, str):
        _check_type(instance, expected, path)

    allowed = schema.get("enum")
    if isinstance(allowed, list) and instance not in allowed:
        raise SchemaError(f"{path}: value {instance!r} is not one of {allowed!r}")

    if expected == "object" or (expected is None and isinstance(instance, dict)):
        _check_object(instance, schema, path)
    elif expected == "array" or (expected is None and isinstance(instance, list)):
        _check_array(instance, schema, path)
    elif expected == "string":
        _check_string(instance, schema, path)
    elif expected in {"integer", "number"}:
        _check_number(instance, schema, path)


def _check_type(value: Any, expected: str, path: str) -> None:
    if expected not in _HANDLED_TYPES:
        return
    valid = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }[expected]
    if not valid:
        raise SchemaError(f"{path}: expected {expected}, got {type(value).__name__}")


def _check_object(value: Any, schema: dict[str, Any], path: str) -> None:
    if not isinstance(value, dict):
        raise SchemaError(f"{path}: expected object, got {type(value).__name__}")
    for required in schema.get("required", []) or []:
        if required not in value:
            raise SchemaError(f"{path}: missing required property '{required}'")
    properties = schema.get("properties", {}) or {}
    for key, item in value.items():
        child = f"{path}.{key}"
        if key in properties:
            validate_instance(item, properties[key], child)
        elif schema.get("additionalProperties") is False:
            raise SchemaError(f"{path}: unexpected property '{key}'")


def _check_array(value: Any, schema: dict[str, Any], path: str) -> None:
    if not isinstance(value, list):
        raise SchemaError(f"{path}: expected array, got {type(value).__name__}")
    items = schema.get("items")
    if isinstance(items, dict):
        for index, item in enumerate(value):
            validate_instance(item, items, f"{path}[{index}]")


def _check_string(value: Any, schema: dict[str, Any], path: str) -> None:
    if not isinstance(value, str):
        raise SchemaError(f"{path}: expected string, got {type(value).__name__}")
    minimum = schema.get("minLength")
    if isinstance(minimum, int) and len(value) < minimum:
        raise SchemaError(f"{path}: string shorter than minLength {minimum}")
    maximum = schema.get("maxLength")
    if isinstance(maximum, int) and len(value) > maximum:
        raise SchemaError(f"{path}: string longer than maxLength {maximum}")


def _check_number(value: Any, schema: dict[str, Any], path: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError(f"{path}: expected number, got {type(value).__name__}")
    minimum = schema.get("minimum")
    if isinstance(minimum, (int, float)) and value < minimum:
        raise SchemaError(f"{path}: value below minimum {minimum}")
    maximum = schema.get("maximum")
    if isinstance(maximum, (int, float)) and value > maximum:
        raise SchemaError(f"{path}: value above maximum {maximum}")
