from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import cast
from uuid import UUID

from lothyr_ai.core._immutable import freeze, json_value


def _freeze(value: object) -> object:
    return freeze(value, path="native_payload")


def _json_value(value: object) -> object:
    return json_value(value, path="event")


class AgentEventCategory(str, Enum):
    EXECUTION_STARTED = "execution_started"
    MESSAGE_RECEIVED = "message_received"
    EXECUTION_UPDATED = "execution_updated"
    EXECUTION_COMPLETED = "execution_completed"
    EXECUTION_FAILED = "execution_failed"
    APPROVAL_REQUESTED = "approval_requested"
    STATE_CHANGED = "state_changed"
    EXECUTION_CANCELLED = "execution_cancelled"
    AGENT_STARTED = "agent_started"
    AGENT_STOPPED = "agent_stopped"
    SESSION_CREATED = "session_created"
    SESSION_RESUMED = "session_resumed"
    SESSION_ENDED = "session_ended"
    MESSAGE_SENT = "message_sent"
    MESSAGE_UPDATED = "message_updated"
    STREAM_STARTED = "stream_started"
    STREAM_PROGRESS = "stream_progress"
    STREAM_ENDED = "stream_ended"
    APPROVAL_RESPONDED = "approval_responded"
    CONNECTION_ESTABLISHED = "connection_established"
    CONNECTION_LOST = "connection_lost"
    AUTHENTICATION_SUCCEEDED = "authentication_succeeded"
    AUTHENTICATION_FAILED = "authentication_failed"
    ERROR = "error"
    NATIVE_EVENT = "native_event"


@dataclass(frozen=True, slots=True)
class AgentEvent:
    """Immutable normalized event retaining its native type and payload."""

    event_id: UUID
    category: AgentEventCategory
    native_event_type: str
    native_payload: object
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    agent_id: str | None = None
    session_id: UUID | None = None
    native_session_id: str | None = None
    correlation_id: UUID | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.event_id, UUID):
            raise TypeError("event_id must be a UUID")
        object.__setattr__(self, "event_id", UUID(hex=self.event_id.hex))
        if not isinstance(self.category, AgentEventCategory):
            raise TypeError("category must be an AgentEventCategory")
        if not isinstance(self.native_event_type, str) or not self.native_event_type.strip():
            raise ValueError("native_event_type must be a non-empty string")
        object.__setattr__(self, "native_event_type", str(self.native_event_type))
        for name in ("session_id", "correlation_id"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, UUID):
                raise TypeError(f"{name} must be a UUID")
            if value is not None:
                object.__setattr__(self, name, UUID(hex=value.hex))
        if self.agent_id is not None and not isinstance(self.agent_id, str):
            raise TypeError("agent_id must be a string")
        if isinstance(self.agent_id, str) and not self.agent_id.strip():
            raise ValueError("agent_id must be a non-empty string")
        if self.agent_id is not None:
            object.__setattr__(self, "agent_id", str(self.agent_id))
        if self.native_session_id is not None and not isinstance(self.native_session_id, str):
            raise TypeError("native_session_id must be a string")
        if isinstance(self.native_session_id, str) and not self.native_session_id.strip():
            raise ValueError("native_session_id must be a non-empty string")
        if self.native_session_id is not None:
            object.__setattr__(self, "native_session_id", str(self.native_session_id))
        if not isinstance(self.timestamp, datetime):
            raise TypeError("timestamp must be a datetime")
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        object.__setattr__(
            self, "timestamp", datetime.fromtimestamp(self.timestamp.timestamp(), UTC)
        )
        object.__setattr__(self, "native_payload", _freeze(self.native_payload))

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible snapshot without losing native event data."""
        return cast(
            dict[str, object],
            _json_value(
                {
                    "event_id": self.event_id,
                    "category": self.category,
                    "native_event_type": self.native_event_type,
                    "native_payload": self.native_payload,
                    "timestamp": self.timestamp,
                    "agent_id": self.agent_id,
                    "session_id": self.session_id,
                    "native_session_id": self.native_session_id,
                    "correlation_id": self.correlation_id,
                }
            ),
        )
