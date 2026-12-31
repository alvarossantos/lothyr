from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from enum import Enum
from typing import TypeVar
from uuid import UUID

from lothyr_ai.core.agent import (
    AgentCapabilities,
    AgentEvent,
    AgentId,
    AgentMessage,
    AgentSession,
    ApprovalResponse,
)
from lothyr_ai.core.errors import (
    AgentCapabilityError,
    AgentConnectionError,
    AgentNativeCause,
    AgentProtocolError,
    AgentSessionError,
    reconstruct_agent_error,
)
from lothyr_ai.core.errors import AgentError as _AgentError

AgentError = _AgentError

_T = TypeVar("_T")


class AdapterLifecycleState(str, Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTING = "disconnecting"
    FAILED = "failed"


@dataclass(eq=False, slots=True)
class _ActiveStream:
    session_id: UUID
    source: AsyncIterator[AgentEvent]
    next_task: asyncio.Task[AgentEvent] | None = None
    stop_requested: bool = False
    released: bool = False
    closing: bool = False
    closed: asyncio.Event = field(default_factory=asyncio.Event)


class AgentAdapter(ABC):
    """Async boundary around native agents, without executable/process management.

    The condition protects short state transitions, capability snapshots, operation
    leases, session mappings, and stream registration. It is never held while a
    native hook runs or while an event stream is consumed. Disconnect first blocks
    new leases, then closes active streams and waits for finite operations to drain.

    A concrete stream hook must return an async iterator whose cancellation or
    `aclose()` closes its native producer in `finally`. Hooks must not leave detached
    tasks. A disconnect or session cancel closes the base iterator directly, so no
    protocol-specific background task is needed in this contract.
    """

    def __init__(self) -> None:
        self._condition = asyncio.Condition()
        self._lifecycle_state = AdapterLifecycleState.DISCONNECTED
        self._capabilities: AgentCapabilities | None = None
        self._active_operations = 0
        self._sessions: dict[UUID, str] = {}
        self._active_streams: set[_ActiveStream] = set()

    @property
    @abstractmethod
    def agent_id(self) -> AgentId:
        """Stable LOTHYR identifier for this adapter."""

    @property
    def lifecycle_state(self) -> AdapterLifecycleState:
        return self._lifecycle_state

    async def connect(self) -> None:
        """Connect once; concurrent callers wait for the in-flight transition."""
        async with self._condition:
            while self._is_transitioning():
                await self._condition.wait()
            if self._lifecycle_state is AdapterLifecycleState.CONNECTED:
                return
            self._lifecycle_state = AdapterLifecycleState.CONNECTING
            self._capabilities = None

        failure: AgentNativeCause | None = None
        public_error: AgentError | None = None
        try:
            await self._connect()
        except asyncio.CancelledError:
            await self._cleanup_failed_connect()
            await self._set_lifecycle(AdapterLifecycleState.FAILED)
            raise
        except AgentError as exc:
            failure = AgentNativeCause.from_exception(exc)
            public_error = reconstruct_agent_error(exc)
            await self._cleanup_failed_connect()
            await self._set_lifecycle(AdapterLifecycleState.FAILED)
        except Exception as exc:  # noqa: BLE001 - sanitize every native hook failure
            failure = AgentNativeCause.from_exception(exc)
            await self._cleanup_failed_connect()
            await self._set_lifecycle(AdapterLifecycleState.FAILED)
        if failure is not None:
            self._raise_sanitized(
                public_error or AgentConnectionError("Native agent connection failed"), failure
            )
        await self._set_lifecycle(AdapterLifecycleState.CONNECTED)

    async def disconnect(self) -> None:
        """Reject new operations, close streams, drain operations, then close transport."""
        async with self._condition:
            while self._lifecycle_state is AdapterLifecycleState.CONNECTING:
                await self._condition.wait()
            while self._lifecycle_state is AdapterLifecycleState.DISCONNECTING:
                await self._condition.wait()
            if self._lifecycle_state is AdapterLifecycleState.DISCONNECTED:
                return
            self._lifecycle_state = AdapterLifecycleState.DISCONNECTING
            self._capabilities = None

        failure: AgentNativeCause | None = None
        public_error: AgentError | None = None
        try:
            await self._stop_streams()
            async with self._condition:
                while self._active_operations:
                    await self._condition.wait()
            await self._disconnect()
        except asyncio.CancelledError:
            await self._set_lifecycle(AdapterLifecycleState.FAILED)
            raise
        except AgentError as exc:
            failure = AgentNativeCause.from_exception(exc)
            public_error = reconstruct_agent_error(exc)
            await self._set_lifecycle(AdapterLifecycleState.FAILED)
        except Exception as exc:  # noqa: BLE001 - sanitize every native hook failure
            failure = AgentNativeCause.from_exception(exc)
            await self._set_lifecycle(AdapterLifecycleState.FAILED)
        if failure is not None:
            self._raise_sanitized(
                public_error or AgentConnectionError("Native agent disconnection failed"), failure
            )
        await self._set_lifecycle(AdapterLifecycleState.DISCONNECTED)

    async def discover_capabilities(self) -> AgentCapabilities:
        """Discover and cache explicit capabilities for the current connection."""
        async with self._operation():
            capabilities = await self._native_call(
                self._discover_capabilities,
                error_type=AgentProtocolError,
                message="Capability discovery failed",
            )
            async with self._condition:
                if self._lifecycle_state is not AdapterLifecycleState.CONNECTED:
                    raise AgentConnectionError("Connection changed during capability discovery")
                self._capabilities = capabilities
            return capabilities

    async def create_session(
        self, *, metadata: Mapping[str, object] | None = None
    ) -> AgentSession:
        """Create a native session and register its LOTHYR/native ID mapping."""
        async with self._operation("session_creation"):
            session = await self._native_call(
                self._create_session,
                metadata=metadata,
                error_type=AgentProtocolError,
                message="Session creation failed",
            )
            await self._register_session(session)
            return session

    async def resume_session(self, session: AgentSession) -> AgentSession:
        """Resume an owned session, including one restored from persistence."""
        async with self._operation("session_resume"):
            self._validate_session(session)
            resumed = await self._native_call(
                self._resume_session,
                session,
                error_type=AgentProtocolError,
                message="Session resume failed",
            )
            if resumed.native_session_id != session.native_session_id:
                raise AgentSessionError("Adapter resumed a different native session")
            self._register_session_now(resumed, expected_id=session.session_id)
            return resumed

    async def list_sessions(self) -> tuple[AgentSession, ...]:
        """List native sessions and register their application/native mappings."""
        async with self._operation("session_list"):
            sessions = await self._native_call(
                self._list_sessions,
                error_type=AgentProtocolError,
                message="Session listing failed",
            )
            for session in sessions:
                self._register_session_now(session)
            return sessions

    async def send_message(self, message: AgentMessage) -> AgentMessage:
        """Submit a message only to a session owned by this adapter."""
        async with self._operation("message_submission"):
            self._require_owned_session(message.session_id)
            result = await self._native_call(
                self._send_message,
                message,
                error_type=AgentProtocolError,
                message="Message submission failed",
            )
            if not isinstance(result, AgentMessage) or result.session_id != message.session_id:
                raise AgentSessionError("Adapter returned a message for a different session")
            return result

    def stream_events(self, session_id: UUID) -> AsyncIterator[AgentEvent]:
        """Stream normalized events; closing the consumer closes the native iterator."""
        return self._checked_stream(session_id)

    async def _checked_stream(self, session_id: UUID) -> AsyncGenerator[AgentEvent, None]:
        await self._begin_operation("streaming")
        stream: _ActiveStream | None = None
        try:
            self._require_owned_session(session_id)
            native_cause: AgentNativeCause | None = None
            native_error: AgentError | None = None
            source: AsyncIterator[AgentEvent] | None = None
            try:
                source = self._stream_events(session_id).__aiter__()
            except AgentError as exc:
                native_cause = AgentNativeCause.from_exception(exc)
                native_error = reconstruct_agent_error(exc)
            except Exception as exc:  # noqa: BLE001 - sanitize iterator creation failures
                native_cause = AgentNativeCause.from_exception(exc)
            if native_cause is not None:
                self._raise_sanitized(
                    native_error or AgentProtocolError("Native event stream failed"), native_cause
                )
            assert source is not None
            stream = _ActiveStream(session_id, source)
            async with self._condition:
                if self._lifecycle_state is not AdapterLifecycleState.CONNECTED:
                    raise AgentConnectionError("Connection changed before event stream started")
                self._active_streams.add(stream)
            while not stream.stop_requested:
                task = asyncio.create_task(anext(stream.source))
                stream.next_task = task
                native_cause = None
                native_error = None
                try:
                    event = await task
                except StopAsyncIteration:
                    break
                except asyncio.CancelledError:
                    if stream.stop_requested:
                        break
                    raise
                except AgentError as exc:
                    native_cause = AgentNativeCause.from_exception(exc)
                    native_error = reconstruct_agent_error(exc)
                except Exception as exc:  # noqa: BLE001 - sanitize stream producer failures
                    native_cause = AgentNativeCause.from_exception(exc)
                finally:
                    if stream.next_task is task:
                        stream.next_task = None
                if native_cause is not None:
                    self._raise_sanitized(
                        native_error or AgentProtocolError("Native event stream failed"),
                        native_cause,
                    )
                if stream.stop_requested:
                    break
                if event.session_id not in (None, session_id):
                    raise AgentSessionError("Adapter emitted an event for a different session")
                yield event
        finally:
            if stream is not None:
                await self._close_stream(stream)
            else:
                await self._end_operation()

    async def cancel(self, session_id: UUID) -> None:
        """Cancel native execution and close active streams for an owned session."""
        async with self._operation("cancellation"):
            self._require_owned_session(session_id)
            await self._stop_streams(session_id)
            await self._native_call(
                self._cancel,
                session_id,
                error_type=AgentProtocolError,
                message="Session cancellation failed",
            )

    async def respond_approval(self, response: ApprovalResponse) -> None:
        """Submit an approval decision without changing its request identifier."""
        async with self._operation("approval_handling"):
            await self._native_call(
                self._respond_approval,
                response,
                error_type=AgentProtocolError,
                message="Approval response failed",
            )

    async def _native_call(
        self,
        operation: Callable[..., Awaitable[_T]],
        *args: object,
        error_type: type[AgentError],
        message: str,
        **kwargs: object,
    ) -> _T:
        """Run a native hook and retain only a safe summary if it fails."""
        failure: AgentNativeCause | None = None
        public_error: AgentError | None = None
        result: _T | None = None
        try:
            result = await operation(*args, **kwargs)
        except asyncio.CancelledError:
            raise
        except AgentError as exc:
            failure = AgentNativeCause.from_exception(exc)
            public_error = reconstruct_agent_error(exc)
        except Exception as exc:  # noqa: BLE001 - sanitize native hook failures
            failure = AgentNativeCause.from_exception(exc)
        if failure is not None:
            self._raise_sanitized(public_error or error_type(message), failure)
        return result  # type: ignore[return-value]

    @staticmethod
    def _raise_sanitized(error: AgentError, cause: AgentNativeCause) -> None:
        """Chain only safe causes and clear ambient exception context before re-raise."""
        try:
            raise error from cause
        except AgentError as raised:
            raised.__context__ = None
            raise

    def _is_transitioning(self) -> bool:
        return self._lifecycle_state in (
            AdapterLifecycleState.CONNECTING,
            AdapterLifecycleState.DISCONNECTING,
        )

    async def _set_lifecycle(self, state: AdapterLifecycleState) -> None:
        async with self._condition:
            self._lifecycle_state = state
            self._condition.notify_all()

    async def _cleanup_failed_connect(self) -> None:
        with suppress(Exception):
            await self._disconnect()

    @asynccontextmanager
    async def _operation(self, capability: str | None = None):
        await self._begin_operation(capability)
        try:
            yield
        finally:
            await self._end_operation()

    async def _begin_operation(self, capability: str | None = None) -> None:
        async with self._condition:
            if self._lifecycle_state is not AdapterLifecycleState.CONNECTED:
                raise AgentConnectionError("Adapter is not connected")
            if capability is not None:
                if self._capabilities is None:
                    raise AgentCapabilityError("Capabilities have not been discovered")
                if not getattr(self._capabilities, capability):
                    raise AgentCapabilityError(f"Agent does not support {capability}")
            self._active_operations += 1

    async def _end_operation(self) -> None:
        async with self._condition:
            self._active_operations -= 1
            self._condition.notify_all()

    def _validate_session(self, session: AgentSession) -> None:
        if not isinstance(session, AgentSession):
            raise AgentSessionError("A shared AgentSession is required")
        if session.agent_id is not self.agent_id:
            raise AgentSessionError("Session belongs to a different agent")
        known_native_id = self._sessions.get(session.session_id)
        if known_native_id is not None and known_native_id != session.native_session_id:
            raise AgentSessionError("Session identifier conflicts with its native mapping")

    def _register_session_now(self, session: AgentSession, expected_id: UUID | None = None) -> None:
        self._validate_session(session)
        if expected_id is not None and session.session_id != expected_id:
            raise AgentSessionError("Adapter resumed a different session")
        self._sessions[session.session_id] = session.native_session_id

    async def _register_session(self, session: AgentSession) -> None:
        async with self._condition:
            if self._lifecycle_state is not AdapterLifecycleState.CONNECTED:
                raise AgentConnectionError("Connection changed during session operation")
            self._register_session_now(session)

    def _require_owned_session(self, session_id: UUID) -> None:
        if not isinstance(session_id, UUID) or session_id not in self._sessions:
            raise AgentSessionError("Session is not owned by this adapter")

    async def _close_stream(self, stream: _ActiveStream) -> None:
        async with self._condition:
            if stream.released:
                return
            if stream.closing:
                owner = False
            else:
                stream.closing = True
                stream.stop_requested = True
                owner = True
        if not owner:
            await stream.closed.wait()
            return
        try:
            task = stream.next_task
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            close = getattr(stream.source, "aclose", None)
            if close is not None:
                with suppress(Exception):
                    await close()
        finally:
            async with self._condition:
                if not stream.released:
                    stream.released = True
                    self._active_streams.discard(stream)
                    self._active_operations -= 1
                    stream.closed.set()
                    self._condition.notify_all()

    async def _stop_streams(self, session_id: UUID | None = None) -> None:
        async with self._condition:
            streams = tuple(
                stream
                for stream in self._active_streams
                if session_id is None or stream.session_id == session_id
            )
            for stream in streams:
                stream.stop_requested = True
        for stream in streams:
            await self._close_stream(stream)

    @abstractmethod
    async def _connect(self) -> None:
        """Open native protocol resources; partial setup is cleaned through `_disconnect`."""

    @abstractmethod
    async def _disconnect(self) -> None:
        """Close native resources and every producer created by `_stream_events`."""

    @abstractmethod
    async def _discover_capabilities(self) -> AgentCapabilities:
        """Return explicit supported and unsupported feature flags."""

    @abstractmethod
    async def _create_session(
        self, *, metadata: Mapping[str, object] | None = None
    ) -> AgentSession: ...

    @abstractmethod
    async def _resume_session(self, session: AgentSession) -> AgentSession: ...

    @abstractmethod
    async def _list_sessions(self) -> tuple[AgentSession, ...]: ...

    @abstractmethod
    async def _send_message(self, message: AgentMessage) -> AgentMessage: ...

    @abstractmethod
    def _stream_events(self, session_id: UUID) -> AsyncIterator[AgentEvent]: ...

    @abstractmethod
    async def _cancel(self, session_id: UUID) -> None:
        """Cancel native execution and stop its stream producer before returning."""

    @abstractmethod
    async def _respond_approval(self, response: ApprovalResponse) -> None: ...
