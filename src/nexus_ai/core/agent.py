from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping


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


@dataclass(frozen=True, slots=True)
class AgentCapabilities:
    streaming: bool = False
    session_resume: bool = False
    session_list: bool = False
    image_input: bool = False
    audio_input: bool = False
    mcp: bool = False
    steering: bool = False
    native_model_selection: bool = False
    extra: Mapping[str, bool] = field(default_factory=dict)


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
