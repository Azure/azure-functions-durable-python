import json

import pytest

from azure.durable_functions import Entity
from azure.durable_functions.models.utils.df_serialization import df_dumps
from tests.test_utils.testClasses import SerializableClass


def invoke_entity(handler, serialized_input):
    """Invoke a real entity handler with the extension's request batch."""
    payload = json.dumps({
        "self": {"name": "echo", "key": "test"},
        "exists": True,
        "state": None,
        "batch": [{"name": "echo", "input": serialized_input}],
    })
    return json.loads(Entity.create(handler)(payload))["results"][0]


@pytest.mark.parametrize("value", [
    {"name": "example", "count": 3},
    {},
    [0, False, {"nested": "value"}],
    [],
    False,
    0,
    3.5,
    None,
])
def test_entity_accepts_single_encoded_non_string_json_input(value):
    """The HTTP application/json signal delivers serialized JSON directly."""
    def echo(context):
        context.set_result(context.get_input())

    result = invoke_entity(echo, json.dumps(value))
    assert not result["isError"], result["result"]
    assert json.loads(result["result"]) == value


@pytest.mark.parametrize("value", [
    {"name": "example"},
    [1, 2],
    False,
    7,
    None,
    "",
    "not JSON",
    "42",
    '{"nested": "text"}',
])
def test_entity_preserves_legacy_double_encoded_input(value):
    """Existing orchestrator/client inputs keep their original types and values."""
    def echo(context):
        context.set_result(context.get_input())

    result = invoke_entity(echo, json.dumps(json.dumps(value)))
    assert not result["isError"], result["result"]
    assert json.loads(result["result"]) == value


@pytest.mark.parametrize("double_encoded", [False, True])
def test_entity_uses_typed_custom_object_decoder_for_both_encodings(double_encoded):
    """Compatibility must not bypass the SDK's expected-type deserializer."""
    def echo(context):
        item = context.get_input(expected_type=SerializableClass)
        assert isinstance(item, SerializableClass)
        context.set_result(item.name)

    serialized = df_dumps(SerializableClass("example"))
    if double_encoded:
        serialized = json.dumps(serialized)
    result = invoke_entity(echo, serialized)
    assert not result["isError"], result["result"]
    assert json.loads(result["result"]) == "example"


def test_entity_returns_none_for_null_wire_input():
    """A request with no operation input should expose None."""
    def echo(context):
        context.set_result(context.get_input())

    result = invoke_entity(echo, None)
    assert not result["isError"], result["result"]
    assert json.loads(result["result"]) is None


def test_entity_still_rejects_malformed_json_input():
    """Malformed wire payloads should not be silently interpreted as valid data."""
    def echo(context):
        context.set_result(context.get_input())

    result = invoke_entity(echo, "{")
    assert result["isError"]
