from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from sys import version_info
from uuid import uuid4

import pytest

from lothyr_ai.core.agent import (
    AgentCapabilities,
    AgentEvent,
    AgentEventCategory,
    AgentId,
    AgentMessage,
    AgentMessageRole,
    AgentSession,
    AgentSessionStatus,
    ApprovalDecision,
    ApprovalRequest,
    ApprovalResponse,
)


def test_capabilities_default_to_unsupported_and_isolate_extra_mapping():
    extra = {"custom_mode": True}
    capabilities = AgentCapabilities(extra=extra)

    assert not capabilities.session_creation
    assert not capabilities.session_resume
    assert not capabilities.message_submission
    assert not capabilities.streaming
    assert not capabilities.cancellation
    assert not capabilities.approval_handling
    assert capabilities.extra["custom_mode"]
    extra["custom_mode"] = False
    assert capabilities.extra["custom_mode"]
    with pytest.raises(TypeError):
        capabilities.extra["new"] = True  # type: ignore[index]
    with pytest.raises(TypeError):
        AgentCapabilities(extra={"invalid": "yes"})  # type: ignore[dict-item]


def test_session_keeps_internal_and_native_ids_and_normalizes_utc():
    session_id = uuid4()
    created = datetime(2026, 1, 1, 12, tzinfo=timezone(timedelta(hours=2)))
    metadata = {"nested": ["original"]}
    session = AgentSession(
        session_id=session_id,
        agent_id=AgentId.CODEX,
        native_session_id="thread_native_123",
        created_at=created,
        updated_at=created,
        metadata=metadata,
    )
    metadata["nested"].append("changed")

    assert session.session_id == session_id
    assert session.native_session_id == "thread_native_123"
    assert session.session_id != session.native_session_id
    assert session.created_at.tzinfo is UTC
    assert session.metadata["nested"] == ("original",)
    assert session.status is AgentSessionStatus.ACTIVE


@pytest.mark.parametrize(
    "kwargs",
    [
        {"session_id": "not-a-uuid"},
        {"native_session_id": " "},
        {"status": "active"},
        {"created_at": datetime(2026, 1, 1)},
    ],
)
def test_session_rejects_invalid_values(kwargs):
    values = {
        "session_id": uuid4(),
        "agent_id": AgentId.OPENCODE,
        "native_session_id": "sess-1",
    }
    values.update(kwargs)
    with pytest.raises((TypeError, ValueError)):
        AgentSession(**values)


def test_message_preserves_native_id_and_nested_metadata():
    metadata = {"blocks": [{"type": "text", "text": "native"}]}
    message = AgentMessage(
        message_id=uuid4(),
        session_id=uuid4(),
        role=AgentMessageRole.ASSISTANT,
        content={"parts": ["hello", {"kind": "image"}]},
        native_message_id="msg-native",
        native_metadata=metadata,
    )
    metadata["blocks"][0]["text"] = "changed"

    assert message.native_message_id == "msg-native"
    assert message.content["parts"][0] == "hello"
    assert message.content["parts"][1]["kind"] == "image"
    assert message.native_metadata["blocks"][0]["text"] == "native"
    assert message.timestamp.tzinfo is UTC


def test_event_preserves_native_type_and_payload_without_mutable_aliases():
    native_payload = {"vendor": {"unmodeled": [1, 2]}}
    event = AgentEvent(
        event_id=uuid4(),
        session_id=uuid4(),
        category=AgentEventCategory.EXECUTION_UPDATED,
        native_event_type="codex.turn/item_delta",
        native_payload=native_payload,
    )
    native_payload["vendor"]["unmodeled"].append(3)

    assert event.native_event_type == "codex.turn/item_delta"
    assert event.native_payload["vendor"]["unmodeled"] == (1, 2)
    assert event.category.value == "execution_updated"
    assert event.timestamp.tzinfo is UTC


@pytest.mark.parametrize(
    "category",
    [
        AgentEventCategory.EXECUTION_STARTED,
        AgentEventCategory.MESSAGE_RECEIVED,
        AgentEventCategory.EXECUTION_UPDATED,
        AgentEventCategory.EXECUTION_COMPLETED,
        AgentEventCategory.EXECUTION_FAILED,
        AgentEventCategory.APPROVAL_REQUESTED,
        AgentEventCategory.STATE_CHANGED,
        AgentEventCategory.EXECUTION_CANCELLED,
    ],
)
def test_event_categories_are_finite(category):
    event = AgentEvent(uuid4(), category, "native.type", None)
    assert event.category is category


def test_approval_request_and_all_decisions():
    now = datetime.now(UTC)
    request = ApprovalRequest(
        request_id=uuid4(),
        session_id=uuid4(),
        action_description="Run command",
        created_at=now,
        expires_at=now + timedelta(minutes=1),
        native_request_id="native-approval-7",
        details={"command": ["pytest"]},
    )
    assert request.native_request_id == "native-approval-7"
    assert request.details["command"] == ("pytest",)

    responses = [
        ApprovalResponse(request.request_id, decision, reason="reviewed")
        for decision in ApprovalDecision
    ]
    assert [response.decision.value for response in responses] == [
        "approved",
        "rejected",
        "cancelled",
    ]
    assert all(response.responded_at.tzinfo is UTC for response in responses)


def test_approval_rejects_invalid_ids_times_and_decisions():
    with pytest.raises(TypeError):
        ApprovalResponse("bad-id", ApprovalDecision.APPROVED)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        ApprovalResponse(uuid4(), "approved")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ApprovalRequest(uuid4(), uuid4(), "Action", created_at=datetime(2026, 1, 1))
    now = datetime.now(UTC)
    with pytest.raises(ValueError):
        ApprovalRequest(uuid4(), uuid4(), "Action", created_at=now, expires_at=now)


def test_models_are_immutable_and_use_python_311_or_newer():
    session = AgentSession(uuid4(), AgentId.HERMES, "hermes-session")

    assert version_info >= (3, 11)
    with pytest.raises(FrozenInstanceError):
        session.status = AgentSessionStatus.FAILED  # type: ignore[misc]
