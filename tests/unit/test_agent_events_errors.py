import asyncio
import json
import traceback
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from enum import Enum
from uuid import uuid4

import pytest

from lothyr_ai.agents.base import AgentConnectionError as AdapterConnectionError
from lothyr_ai.core.agent import AgentEvent as CompatibleAgentEvent
from lothyr_ai.core.errors import (
    AgentAuthenticationError,
    AgentCapabilityError,
    AgentConnectionError,
    AgentError,
    AgentErrorCode,
    AgentNativeCause,
    AgentOperationCancelledError,
    AgentProcessError,
    AgentProtocolError,
    AgentSessionError,
    AgentTimeoutError,
)
from lothyr_ai.core.events import AgentEvent, AgentEventCategory


class PayloadEnum(Enum):
    KIND = "kind"


class MutablePayload:
    def __init__(self) -> None:
        self.value = []


@pytest.mark.parametrize(
    ("error_type", "code", "retryable"),
    [
        (AgentConnectionError, AgentErrorCode.CONNECTION, True),
        (AgentCapabilityError, AgentErrorCode.CAPABILITY, False),
        (AgentSessionError, AgentErrorCode.SESSION, False),
        (AgentAuthenticationError, AgentErrorCode.AUTHENTICATION, False),
        (AgentProtocolError, AgentErrorCode.PROTOCOL, False),
        (AgentTimeoutError, AgentErrorCode.TIMEOUT, True),
        (AgentProcessError, AgentErrorCode.PROCESS, False),
        (AgentOperationCancelledError, AgentErrorCode.OPERATION_CANCELLED, False),
    ],
)
def test_typed_errors_have_stable_codes_retryability_and_base(error_type, code, retryable):
    error = error_type("operation failed")

    assert isinstance(error, AgentError)
    assert error.code is code
    assert error.retryable is retryable


def test_errors_support_chaining_and_adapter_import_compatibility():
    native_error = OSError("native transport failed")
    try:
        raise AgentConnectionError("connection failed", native_code="E_CONNECT") from native_error
    except AgentConnectionError as error:
        assert error.__cause__ is native_error
        assert error.native_code == "E_CONNECT"

    assert AdapterConnectionError is AgentConnectionError


def test_error_context_is_deeply_immutable_and_redacts_credentials():
    source = {"details": {"attempts": [1]}, "api_token": "secret-value"}
    error = AgentProtocolError(
        "request failed with Bearer abc123",
        context=source,
        native_code="token=abc123",
    )
    source["details"]["attempts"].append(2)

    assert error.context["details"]["attempts"] == (1,)
    assert error.context["api_token"] == "[REDACTED]"
    assert "abc123" not in str(error)
    assert "abc123" not in error.native_code
    with pytest.raises(TypeError):
        error.context["new"] = "value"
    with pytest.raises(TypeError):
        error.context["details"]["attempts"][0] = 4


@pytest.mark.parametrize(
    "kwargs",
    [
        {"code": " "},
        {"code": 3},
        {"retryable": 1},
        {"native_code": " "},
        {"native_code": 3},
        {"context": {1: "invalid key"}},
    ],
)
def test_error_rejects_invalid_structured_fields(kwargs):
    with pytest.raises((TypeError, ValueError)):
        AgentError("failure", **kwargs)


@pytest.mark.parametrize("payload", [MutablePayload(), object()])
def test_error_context_rejects_unsupported_custom_objects(payload):
    with pytest.raises(TypeError):
        AgentError("failure", context={"nested": [payload]})


def test_error_context_rejects_cycles_and_isolated_from_original_mutation():
    cycle = []
    cycle.append(cycle)
    with pytest.raises(ValueError, match="cyclic"):
        AgentError("failure", context={"cycle": cycle})

    source = {"nested": {"items": [1]}}
    error = AgentError("failure", context=source)
    source["nested"]["items"].append(2)
    assert error.context["nested"]["items"] == (1,)


def test_credential_patterns_are_redacted_from_message_context_and_native_code():
    secrets = (
        "AUTH_SYNTHETIC_781",
        "JSON_SYNTHETIC_264",
        "PASSWORD_SYNTHETIC_913",
        "BASIC_SYNTHETIC_572",
    )
    message = (
        f"Authorization: Bearer {secrets[0]}\n"
        f'{{"api_key": "{secrets[1]}"}}\n'
        f'password="quoted password containing spaces {secrets[2]}"\n'
        f"Authorization: Basic {secrets[3]}; request_id=visible"
    )
    context = {
        "nested": {
            "authorization": f"Authorization: Bearer {secrets[0]}",
            "json": f'{{"api_key": "{secrets[1]}"}}',
            "password": f'password="quoted password containing spaces {secrets[2]}"',
            "header": f"Authorization: Basic {secrets[3]}",
            "diagnostic": "request_id=visible",
        }
    }
    native_code = (
        f"Authorization: Bearer {secrets[0]}\n"
        f'{{"api_key": "{secrets[1]}"}}\n'
        f'password="quoted password containing spaces {secrets[2]}"\n'
        f"Authorization: Basic {secrets[3]}"
    )
    error = AgentError(message, context=context, native_code=native_code)

    exposed = "\n".join((str(error), repr(error), repr(error.context), error.native_code))
    assert all(secret not in exposed for secret in secrets)
    assert "request_id=visible" in str(error)
    assert error.context["nested"]["diagnostic"] == "request_id=visible"


def test_custom_enum_mutation_cannot_change_frozen_event_payload():
    class MutableEnum(Enum):
        VALUE = [{"status": "before"}]  # noqa: RUF012 - mutable enum regression fixture

    event = AgentEvent(
        uuid4(),
        AgentEventCategory.NATIVE_EVENT,
        "future.mutable_enum",
        {"enum_value": MutableEnum.VALUE},
    )
    MutableEnum.VALUE.value[0]["status"] = "after"

    assert event.to_dict()["native_payload"] == {"enum_value": [{"status": "before"}]}

    error = AgentError("failure", context={"enum_value": MutableEnum.VALUE})
    MutableEnum.VALUE.value[0]["status"] = "changed again"
    assert error.context["enum_value"] == ({"status": "after"},)


def test_events_serialize_and_preserve_unknown_native_data_and_identifiers():
    event_id, session_id, correlation_id = uuid4(), uuid4(), uuid4()
    original = {"unknown": {"future_field": ["kept"]}}
    timestamp = datetime(2026, 1, 1, 12, tzinfo=timezone(timedelta(hours=2)))
    event = AgentEvent(
        event_id=event_id,
        category=AgentEventCategory.NATIVE_EVENT,
        native_event_type="future.protocol/new_event",
        native_payload=original,
        timestamp=timestamp,
        agent_id="codex",
        session_id=session_id,
        native_session_id="native-session-7",
        correlation_id=correlation_id,
    )
    original["unknown"]["future_field"].append("mutated")

    assert event.timestamp.tzinfo is UTC
    assert event.native_event_type == "future.protocol/new_event"
    assert event.native_payload["unknown"]["future_field"] == ("kept",)
    assert event.session_id == session_id
    assert event.native_session_id == "native-session-7"
    assert event.correlation_id == correlation_id
    serialized = event.to_dict()
    assert serialized["event_id"] == str(event_id)
    assert serialized["correlation_id"] == str(correlation_id)
    assert serialized["native_payload"] == {"unknown": {"future_field": ["kept"]}}
    assert json.loads(json.dumps(serialized, allow_nan=False)) == serialized
    assert CompatibleAgentEvent is AgentEvent
    with pytest.raises(FrozenInstanceError):
        event.category = AgentEventCategory.ERROR  # type: ignore[misc]


def test_event_payload_supports_tuples_enums_and_utc_datetimes():
    offset_time = datetime(2026, 2, 1, 10, tzinfo=timezone(timedelta(hours=2)))
    event = AgentEvent(
        uuid4(),
        AgentEventCategory.NATIVE_EVENT,
        "future.event",
        {"tuple": (PayloadEnum.KIND, offset_time), "id": uuid4()},
    )
    serialized = event.to_dict()

    assert serialized["native_payload"]["tuple"] == [
        "kind",
        "2026-02-01T08:00:00+00:00",
    ]
    assert json.loads(json.dumps(serialized, allow_nan=False))["event_id"] == str(event.event_id)


@pytest.mark.parametrize(
    "payload",
    [
        {"nested": datetime(2026, 1, 1)},
        {"nested": float("nan")},
        {"nested": float("inf")},
        {"nested": object()},
        {"nested": {1: "non-string key"}},
        {"nested": {"unordered", "set"}},
    ],
)
def test_event_rejects_non_json_payload_values(payload):
    with pytest.raises((TypeError, ValueError)):
        AgentEvent(uuid4(), AgentEventCategory.NATIVE_EVENT, "future.event", payload)


def test_event_rejects_cycles_and_mutable_custom_objects_and_isolates_input():
    cycle = {}
    cycle["self"] = cycle
    with pytest.raises(ValueError, match="cyclic"):
        AgentEvent(uuid4(), AgentEventCategory.NATIVE_EVENT, "cycle", cycle)
    with pytest.raises(TypeError):
        AgentEvent(
            uuid4(), AgentEventCategory.NATIVE_EVENT, "custom", {"nested": MutablePayload()}
        )

    source = {"nested": [1, {"value": "original"}]}
    event = AgentEvent(uuid4(), AgentEventCategory.NATIVE_EVENT, "future.event", source)
    source["nested"][1]["value"] = "changed"
    assert event.native_payload["nested"][1]["value"] == "original"
    with pytest.raises(TypeError):
        event.native_payload["nested"][1]["value"] = "mutated"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("agent_id", 4),
        ("agent_id", "  "),
        ("native_session_id", 4),
        ("native_session_id", ""),
        ("timestamp", "2026-01-01T00:00:00Z"),
    ],
)
def test_event_rejects_invalid_identifiers_and_timestamp_types(field, value):
    values = {
        "event_id": uuid4(),
        "category": AgentEventCategory.NATIVE_EVENT,
        "native_event_type": "future.event",
        "native_payload": None,
    }
    values[field] = value
    with pytest.raises((TypeError, ValueError)):
        AgentEvent(**values)


def test_event_contract_supports_core_lifecycle_and_operation_categories():
    categories = {
        AgentEventCategory.AGENT_STARTED,
        AgentEventCategory.SESSION_CREATED,
        AgentEventCategory.MESSAGE_SENT,
        AgentEventCategory.STREAM_PROGRESS,
        AgentEventCategory.APPROVAL_RESPONDED,
        AgentEventCategory.CONNECTION_LOST,
        AgentEventCategory.AUTHENTICATION_FAILED,
        AgentEventCategory.ERROR,
    }

    assert {category.value for category in categories} == {
        "agent_started",
        "session_created",
        "message_sent",
        "stream_progress",
        "approval_responded",
        "connection_lost",
        "authentication_failed",
        "error",
    }


def test_adapter_exception_chain_uses_only_redacted_native_summary():
    adapter = __import__("tests.unit.test_agent_adapter", fromlist=["FakeAdapter"]).FakeAdapter(
        fail_connect=True
    )
    adapter.fail_connect = False

    async def fail_with_secret_chain():
        try:
            raise ValueError("Authorization: Bearer SYNTHETIC_SECRET")
        except ValueError as inner:
            raise RuntimeError("api_key=SYNTHETIC_SECRET") from inner

    adapter._connect = fail_with_secret_chain

    async def connect_and_capture():
        with pytest.raises(AgentConnectionError) as raised:
            await adapter.connect()
        return raised.value

    error = asyncio.run(connect_and_capture())
    rendered = "".join(traceback.format_exception(error))

    assert isinstance(error.__cause__, AgentNativeCause)
    assert error.__context__ is None
    assert error.__cause__.__context__ is None
    assert error.__cause__.native_types == (
        "builtins.RuntimeError",
        "builtins.ValueError",
    )
    assert "SYNTHETIC_SECRET" not in str(error)
    assert "SYNTHETIC_SECRET" not in repr(error)
    assert "SYNTHETIC_SECRET" not in rendered


def test_ambient_exception_is_not_retained_by_public_adapter_error():
    adapter = __import__("tests.unit.test_agent_adapter", fromlist=["FakeAdapter"]).FakeAdapter()
    outer = ValueError("ambient outer secret OUTER_SYNTHETIC_826")

    async def fail_authentication():
        raise AgentAuthenticationError(
            "auth rejected",
            code="auth_denied",
            context={"reason": "synthetic authentication denial"},
            retryable=False,
            native_code="AUTH_401",
        )

    adapter._discover_capabilities = fail_authentication

    async def invoke_in_ambient_handler():
        await adapter.connect()
        try:
            raise outer
        except ValueError as caught_outer:
            with pytest.raises(AgentAuthenticationError) as raised:
                await adapter.discover_capabilities()
            return caught_outer, raised.value

    caught_outer, error = asyncio.run(invoke_in_ambient_handler())
    rendered = "".join(traceback.format_exception(error))

    assert caught_outer is outer
    assert error.__context__ is None
    assert error.__cause__ is not outer
    assert isinstance(error.__cause__, AgentNativeCause)
    assert error.__cause__.__context__ is None
    assert all(value is not outer for value in vars(error.__cause__).values())
    assert "OUTER_SYNTHETIC_826" not in rendered
    assert isinstance(error, AgentAuthenticationError)
    assert error.code == "auth_denied"
    assert error.retryable is False
    assert error.context["reason"] == "synthetic authentication denial"
    assert error.native_code == "AUTH_401"
