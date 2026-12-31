from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from lothyr_ai.agents.base import AgentAdapter
from lothyr_ai.core.agent import (
    AgentCapabilities,
    AgentEvent,
    AgentEventCategory,
    AgentId,
    AgentMessage,
    AgentSession,
    ApprovalResponse,
)


@dataclass(slots=True)
class AdapterTestControls:
    gate_timeout_seconds: float = 5.0
    connect_started: asyncio.Event = field(default_factory=asyncio.Event)
    release_connect: asyncio.Event = field(default_factory=asyncio.Event)
    disconnect_started: asyncio.Event = field(default_factory=asyncio.Event)
    release_disconnect: asyncio.Event = field(default_factory=asyncio.Event)
    discovery_started: asyncio.Event = field(default_factory=asyncio.Event)
    release_discovery: asyncio.Event = field(default_factory=asyncio.Event)
    send_started: asyncio.Event = field(default_factory=asyncio.Event)
    release_send: asyncio.Event = field(default_factory=asyncio.Event)
    stream_started: asyncio.Event = field(default_factory=asyncio.Event)
    release_stream: asyncio.Event = field(default_factory=asyncio.Event)
    stream_cleaned: asyncio.Event = field(default_factory=asyncio.Event)
    calls: Counter[str] = field(default_factory=Counter)
    approval_responses: list[ApprovalResponse] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.release_connect.set()
        self.release_disconnect.set()
        self.release_discovery.set()
        self.release_send.set()
        self.release_stream.set()

    async def wait_for_release(self, gate: asyncio.Event, operation: str) -> None:
        try:
            await asyncio.wait_for(gate.wait(), timeout=self.gate_timeout_seconds)
        except TimeoutError as error:
            raise AssertionError(
                f"fake adapter hook {operation} remained blocked on its release gate "
                f"for {self.gate_timeout_seconds:g}s"
            ) from error


FailureFactory = Callable[[], BaseException]


class FakeAgentAdapter(AgentAdapter):
    """In-memory adapter with deterministic gates and no process or network access."""

    def __init__(
        self,
        *,
        agent_id: AgentId = AgentId.CODEX,
        capabilities: AgentCapabilities | None = None,
        failures: Mapping[str, FailureFactory] | None = None,
    ) -> None:
        super().__init__()
        self._agent_id = agent_id
        self.capabilities = capabilities or AgentCapabilities(
            session_creation=True,
            message_submission=True,
            cancellation=True,
            approval_handling=True,
            streaming=True,
            session_resume=True,
            session_list=True,
        )
        self.failures = dict(failures or {})
        self.controls = AdapterTestControls()
        self.sessions: dict[UUID, AgentSession] = {}
        self.cancelled_sessions: list[UUID] = []
        self.messages: list[AgentMessage] = []

    @property
    def agent_id(self) -> AgentId:
        return self._agent_id

    async def connect(self) -> None:
        await super().connect()

    def _fail(self, hook: str) -> None:
        factory = self.failures.pop(hook, None)
        if factory is not None:
            raise factory()

    async def _connect(self) -> None:
        self.controls.calls["connect"] += 1
        self.controls.connect_started.set()
        await self.controls.wait_for_release(self.controls.release_connect, "connect")
        self._fail("connect")

    async def _disconnect(self) -> None:
        self.controls.calls["disconnect"] += 1
        self.controls.disconnect_started.set()
        await self.controls.wait_for_release(self.controls.release_disconnect, "disconnect")
        self._fail("disconnect")

    async def _discover_capabilities(self) -> AgentCapabilities:
        self.controls.calls["discover_capabilities"] += 1
        self.controls.discovery_started.set()
        await self.controls.wait_for_release(
            self.controls.release_discovery, "discover_capabilities"
        )
        self._fail("discover_capabilities")
        return self.capabilities

    async def _create_session(
        self, *, metadata: Mapping[str, object] | None = None
    ) -> AgentSession:
        self.controls.calls["create_session"] += 1
        self._fail("create_session")
        session = AgentSession(
            uuid4(), self.agent_id, "same-native-id", metadata=metadata or {}
        )
        self.sessions[session.session_id] = session
        return session

    async def _resume_session(self, session: AgentSession) -> AgentSession:
        self.controls.calls["resume_session"] += 1
        self._fail("resume_session")
        self.sessions[session.session_id] = session
        return session

    async def _list_sessions(self) -> tuple[AgentSession, ...]:
        self.controls.calls["list_sessions"] += 1
        self._fail("list_sessions")
        return tuple(self.sessions.values())

    async def _send_message(self, message: AgentMessage) -> AgentMessage:
        self.controls.calls["send_message"] += 1
        self.controls.send_started.set()
        await self.controls.wait_for_release(self.controls.release_send, "send_message")
        self._fail("send_message")
        self.messages.append(message)
        return message

    def _stream_events(self, session_id: UUID) -> AsyncIterator[AgentEvent]:
        self.controls.calls["stream_create"] += 1
        self._fail("stream_create")

        async def produce() -> AsyncIterator[AgentEvent]:
            self.controls.calls["stream_iteration"] += 1
            self.controls.stream_started.set()
            try:
                await self.controls.wait_for_release(
                    self.controls.release_stream, "stream_events"
                )
                self._fail("stream_iteration")
                native_session_id = self.sessions[session_id].native_session_id
                correlation_id = uuid4()
                yield AgentEvent(
                    uuid4(), AgentEventCategory.MESSAGE_RECEIVED, "fake.message",
                    {"sequence": 1}, agent_id=self.agent_id.value, session_id=session_id,
                    native_session_id=native_session_id, correlation_id=correlation_id,
                )
                yield AgentEvent(
                    uuid4(), AgentEventCategory.STREAM_PROGRESS, "fake.progress",
                    {"sequence": 2}, agent_id=self.agent_id.value, session_id=session_id,
                    native_session_id=native_session_id, correlation_id=correlation_id,
                )
                yield AgentEvent(
                    uuid4(), AgentEventCategory.NATIVE_EVENT, "future.fake/unknown",
                    {"unmodeled": ["preserved"]}, agent_id=self.agent_id.value,
                    session_id=session_id, native_session_id=native_session_id,
                    correlation_id=correlation_id,
                )
            finally:
                self.controls.stream_cleaned.set()

        return produce()

    async def _cancel(self, session_id: UUID) -> None:
        self.controls.calls["cancel"] += 1
        self._fail("cancel")
        self.cancelled_sessions.append(session_id)

    async def _respond_approval(self, response: ApprovalResponse) -> None:
        self.controls.calls["respond_approval"] += 1
        self._fail("respond_approval")
        self.controls.approval_responses.append(response)
