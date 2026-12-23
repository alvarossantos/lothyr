from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from types import MappingProxyType
from typing import cast
from uuid import UUID

from lothyr_ai.core.events import AgentEvent as _AgentEvent
from lothyr_ai.core.events import AgentEventCategory as _AgentEventCategory

AgentEvent = _AgentEvent
AgentEventCategory = _AgentEventCategory


def _freeze(value: object) -> object:
    """Copy JSON-like transport data and expose its containers as immutable values."""
    if isinstance(value, Mapping):
        return MappingProxyType({deepcopy(key): _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze(item) for item in value)
    return deepcopy(value)


def _utc_timestamp(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


def _require_uuid(value: UUID, field_name: str) -> None:
    if not isinstance(value, UUID):
        raise TypeError(f"{field_name} must be a UUID")


def _require_identifier(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")


def _freeze_mapping(value: Mapping[str, object], field_name: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{field_name} must be a mapping")
    return cast(Mapping[str, object], _freeze(value))


class AgentId(str, Enum):
    CODEX = "codex"
    OPENCODE = "opencode"
    ANTIGRAVITY = "antigravity"
    HERMES = "hermes"


class AgentState(str, Enum):
    NOT_REGISTERED = "not_registered"
    UNAVAILABLE = "unavailable"
    AVAILABLE = "available"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


class AgentSessionStatus(str, Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentMessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class ApprovalDecision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class AgentCapabilities:
    session_creation: bool = False
    message_submission: bool = False
    cancellation: bool = False
    approval_handling: bool = False
    native_tools: bool = False
    streaming: bool = False
    session_resume: bool = False
    session_list: bool = False
    image_input: bool = False
    audio_input: bool = False
    mcp: bool = False
    steering: bool = False
    native_model_selection: bool = False
    extra: Mapping[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in (
            "session_creation", "message_submission", "cancellation", "approval_handling",
            "native_tools", "streaming", "session_resume", "session_list", "image_input",
            "audio_input", "mcp", "steering", "native_model_selection",
        ):
            if not isinstance(getattr(self, name), bool):
                raise TypeError(f"{name} capability must be bool")
        if not isinstance(self.extra, Mapping):
            raise TypeError("extra must be a mapping")
        if any(not isinstance(value, bool) for value in self.extra.values()):
            raise TypeError("extra capability values must be bool")
        object.__setattr__(self, "extra", _freeze_mapping(self.extra, "extra"))


@dataclass(frozen=True, slots=True)
class AgentSession:
    """LOTHYR session identity mapped to an agent's native session identifier."""

    session_id: UUID
    agent_id: AgentId
    native_session_id: str
    status: AgentSessionStatus = AgentSessionStatus.ACTIVE
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    metadata: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_uuid(self.session_id, "session_id")
        if not isinstance(self.agent_id, AgentId):
            raise TypeError("agent_id must be an AgentId")
        if not isinstance(self.status, AgentSessionStatus):
            raise TypeError("status must be an AgentSessionStatus")
        _require_identifier(self.native_session_id, "native_session_id")
        created = _utc_timestamp(self.created_at, "created_at")
        updated = _utc_timestamp(self.updated_at, "updated_at")
        if updated < created:
            raise ValueError("updated_at cannot be earlier than created_at")
        object.__setattr__(self, "created_at", created)
        object.__setattr__(self, "updated_at", updated)
        object.__setattr__(self, "metadata", _freeze_mapping(self.metadata, "metadata"))


@dataclass(frozen=True, slots=True)
class AgentDefinition:
    agent_id: AgentId
    display_name: str
    executable: str
    launch_args: tuple[str, ...] = ()
    version_args: tuple[str, ...] = ("--version",)
    environment: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AgentStatus:
    agent_id: AgentId
    display_name: str
    state: AgentState
    executable_path: str | None = None
    pid: int | None = None
    version: str | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class AgentMessage:
    """Application-level message retaining agent-specific content and metadata."""

    message_id: UUID
    session_id: UUID
    role: AgentMessageRole
    content: object
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    native_message_id: str | None = None
    native_metadata: Mapping[str, object] | None = None

    def __post_init__(self) -> None:
        _require_uuid(self.message_id, "message_id")
        _require_uuid(self.session_id, "session_id")
        if not isinstance(self.role, AgentMessageRole):
            raise TypeError("role must be an AgentMessageRole")
        object.__setattr__(self, "timestamp", _utc_timestamp(self.timestamp, "timestamp"))
        if self.native_message_id is not None:
            _require_identifier(self.native_message_id, "native_message_id")
        object.__setattr__(self, "content", _freeze(self.content))
        if self.native_metadata is not None:
            object.__setattr__(
                self,
                "native_metadata",
                _freeze_mapping(self.native_metadata, "native_metadata"),
            )


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    request_id: UUID
    session_id: UUID
    action_description: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    details: object | None = None
    expires_at: datetime | None = None
    native_request_id: str | None = None

    def __post_init__(self) -> None:
        _require_uuid(self.request_id, "request_id")
        _require_uuid(self.session_id, "session_id")
        _require_identifier(self.action_description, "action_description")
        created = _utc_timestamp(self.created_at, "created_at")
        object.__setattr__(self, "created_at", created)
        if self.expires_at is not None:
            expires = _utc_timestamp(self.expires_at, "expires_at")
            if expires <= created:
                raise ValueError("expires_at must be later than created_at")
            object.__setattr__(self, "expires_at", expires)
        if self.native_request_id is not None:
            _require_identifier(self.native_request_id, "native_request_id")
        if self.details is not None:
            object.__setattr__(self, "details", _freeze(self.details))


@dataclass(frozen=True, slots=True)
class ApprovalResponse:
    request_id: UUID
    decision: ApprovalDecision
    responded_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    reason: str | None = None

    def __post_init__(self) -> None:
        _require_uuid(self.request_id, "request_id")
        if not isinstance(self.decision, ApprovalDecision):
            raise TypeError("decision must be an ApprovalDecision")
        object.__setattr__(self, "responded_at", _utc_timestamp(self.responded_at, "responded_at"))
