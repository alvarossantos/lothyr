import asyncio
from collections.abc import AsyncIterator, Mapping
from uuid import UUID, uuid4

import pytest

from lothyr_ai.agents.base import (
    AdapterLifecycleState,
    AgentAdapter,
    AgentCapabilityError,
    AgentConnectionError,
    AgentError,
    AgentNativeCause,
    AgentProtocolError,
    AgentSessionError,
)
from lothyr_ai.core.agent import (
    AgentCapabilities,
    AgentEvent,
    AgentEventCategory,
    AgentId,
    AgentMessage,
    AgentMessageRole,
    AgentSession,
    ApprovalDecision,
    ApprovalResponse,
)
from lothyr_ai.core.errors import (
    AgentAuthenticationError,
    AgentTimeoutError,
)
from lothyr_ai.core.errors import AgentCapabilityError as CoreCapabilityError
from lothyr_ai.core.errors import AgentSessionError as CoreSessionError


def run_async(test_function):
    def wrapper(*args, **kwargs):
        return asyncio.run(test_function(*args, **kwargs))

    return wrapper


class FakeAdapter(AgentAdapter):
    def __init__(self, capabilities: AgentCapabilities | None = None, fail_connect=False):
        super().__init__()
        self.capabilities = capabilities or AgentCapabilities()
        self.fail_connect = fail_connect
        self.fail_cleanup = False
        self.block_connect = False
        self.block_discovery = False
        self.block_send = False
        self.block_stream = False
        self.raise_stream = False
        self.connect_started = asyncio.Event()
        self.release_connect = asyncio.Event()
        self.discovery_started = asyncio.Event()
        self.release_discovery = asyncio.Event()
        self.send_started = asyncio.Event()
        self.release_send = asyncio.Event()
        self.stream_started = asyncio.Event()
        self.stream_cleaned = asyncio.Event()
        self.created_metadata = None
        self.resumed_session = None
        self.sent_message = None
        self.cancelled_session = None
        self.approval_response = None
        self.disconnected = False
        self.session = AgentSession(uuid4(), AgentId.CODEX, "native-session")

    @property
    def agent_id(self) -> AgentId:
        return AgentId.CODEX

    async def _connect(self) -> None:
        self.connect_started.set()
        if self.block_connect:
            await self.release_connect.wait()
        if self.fail_connect:
            raise OSError("transport unavailable")

    async def _disconnect(self) -> None:
        self.disconnected = True
        if self.fail_cleanup:
            raise RuntimeError("cleanup failed")

    async def _discover_capabilities(self) -> AgentCapabilities:
        self.discovery_started.set()
        if self.block_discovery:
            await self.release_discovery.wait()
        return self.capabilities

    async def _create_session(
        self, *, metadata: Mapping[str, object] | None = None
    ) -> AgentSession:
        self.created_metadata = metadata
        return self.session

    async def _resume_session(self, session: AgentSession) -> AgentSession:
        self.resumed_session = session
        return session

    async def _list_sessions(self) -> tuple[AgentSession, ...]:
        return (self.session,)

    async def _send_message(self, message: AgentMessage) -> AgentMessage:
        self.send_started.set()
        if self.block_send:
            await self.release_send.wait()
        self.sent_message = message
        return message

    async def _stream_events(self, session_id: UUID) -> AsyncIterator[AgentEvent]:
        self.stream_started.set()
        try:
            if self.block_stream:
                await asyncio.Event().wait()
            if self.raise_stream:
                raise RuntimeError("fake stream failure")
            yield AgentEvent(
                uuid4(),
                AgentEventCategory.MESSAGE_RECEIVED,
                "fake.native/message",
                {"native": ["payload"]},
                session_id=session_id,
            )
        finally:
            self.stream_cleaned.set()

    async def _cancel(self, session_id: UUID) -> None:
        self.cancelled_session = session_id

    async def _respond_approval(self, response: ApprovalResponse) -> None:
        self.approval_response = response


def enabled_capabilities() -> AgentCapabilities:
    return AgentCapabilities(
        session_creation=True,
        session_resume=True,
        session_list=True,
        message_submission=True,
        streaming=True,
        cancellation=True,
        approval_handling=True,
    )


def test_abstract_adapter_cannot_be_instantiated_incompletely():
    with pytest.raises(TypeError):
        AgentAdapter()


@run_async
async def test_lifecycle_transitions_and_disconnect_cleanup_hook():
    adapter = FakeAdapter()

    assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED
    await adapter.connect()
    assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED
    await adapter.connect()
    await adapter.disconnect()
    assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED
    assert adapter.disconnected
    await adapter.disconnect()


@run_async
async def test_connect_failure_enters_failed_state():
    adapter = FakeAdapter(fail_connect=True)

    with pytest.raises(AgentConnectionError):
        await adapter.connect()
    assert adapter.lifecycle_state is AdapterLifecycleState.FAILED


@run_async
async def test_operations_require_connection_and_capability_discovery():
    adapter = FakeAdapter(enabled_capabilities())

    with pytest.raises(AgentConnectionError):
        await adapter.list_sessions()
    await adapter.connect()
    with pytest.raises(AgentCapabilityError):
        await adapter.list_sessions()

    await adapter.discover_capabilities()
    assert await adapter.list_sessions() == (adapter.session,)


@run_async
async def test_every_unsupported_operation_raises_explicit_capability_error():
    adapter = FakeAdapter(AgentCapabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    session = adapter.session
    message = AgentMessage(uuid4(), session.session_id, AgentMessageRole.USER, "hello")

    operations = (
        adapter.create_session(),
        adapter.resume_session(session),
        adapter.list_sessions(),
        adapter.send_message(message),
        adapter.cancel(session.session_id),
        adapter.respond_approval(ApprovalResponse(uuid4(), ApprovalDecision.APPROVED)),
    )
    for operation in operations:
        with pytest.raises(AgentCapabilityError):
            await operation
    with pytest.raises(AgentCapabilityError):
        await anext(adapter.stream_events(session.session_id))


@run_async
async def test_session_operations_use_shared_models():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()

    created = await adapter.create_session(metadata={"purpose": "test"})
    resumed = await adapter.resume_session(created)
    listed = await adapter.list_sessions()

    assert isinstance(created, AgentSession)
    assert isinstance(resumed, AgentSession)
    assert all(isinstance(session, AgentSession) for session in listed)
    assert adapter.created_metadata == {"purpose": "test"}
    assert adapter.resumed_session is created


@run_async
async def test_send_message_and_stream_preserve_shared_and_native_data():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    await adapter.create_session()
    message = AgentMessage(
        uuid4(), adapter.session.session_id, AgentMessageRole.USER, {"text": "hello"}
    )

    sent = await adapter.send_message(message)
    event = await anext(adapter.stream_events(adapter.session.session_id))

    assert sent is message
    assert adapter.sent_message is message
    assert isinstance(event, AgentEvent)
    assert event.native_event_type == "fake.native/message"
    assert event.native_payload["native"][0] == "payload"


@run_async
async def test_cancel_and_approval_keep_original_identifiers():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    await adapter.create_session()
    session_id = adapter.session.session_id
    request_id = uuid4()
    response = ApprovalResponse(request_id, ApprovalDecision.REJECTED, reason="denied")

    await adapter.cancel(session_id)
    await adapter.respond_approval(response)

    assert adapter.cancelled_session == session_id
    assert adapter.approval_response is response
    assert adapter.approval_response.request_id == request_id


@run_async
async def test_resume_rejects_session_for_another_agent():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    foreign_session = AgentSession(uuid4(), AgentId.HERMES, "hermes-native")

    with pytest.raises(AgentError, match="different agent"):
        await adapter.resume_session(foreign_session)


@run_async
async def test_concurrent_connect_and_disconnect_are_serialized():
    adapter = FakeAdapter(enabled_capabilities())
    adapter.block_connect = True

    connecting = asyncio.create_task(adapter.connect())
    await adapter.connect_started.wait()
    disconnecting = asyncio.create_task(adapter.disconnect())
    await asyncio.sleep(0)
    assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTING

    adapter.release_connect.set()
    await asyncio.gather(connecting, disconnecting)

    assert adapter.disconnected
    assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED


@run_async
async def test_operations_are_rejected_once_disconnect_starts_and_drain_before_close():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    session = await adapter.create_session()
    adapter.block_send = True
    message = AgentMessage(uuid4(), session.session_id, AgentMessageRole.USER, "hello")

    sending = asyncio.create_task(adapter.send_message(message))
    await adapter.send_started.wait()
    disconnecting = asyncio.create_task(adapter.disconnect())
    while adapter.lifecycle_state is not AdapterLifecycleState.DISCONNECTING:
        await asyncio.sleep(0)

    with pytest.raises(AgentConnectionError):
        await adapter.list_sessions()
    assert not adapter.disconnected
    adapter.release_send.set()
    await asyncio.gather(sending, disconnecting)
    assert adapter.disconnected


@run_async
async def test_capability_discovery_racing_disconnect_cannot_restore_capabilities():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    adapter.block_discovery = True
    discovering = asyncio.create_task(adapter.discover_capabilities())
    await adapter.discovery_started.wait()
    disconnecting = asyncio.create_task(adapter.disconnect())
    while adapter.lifecycle_state is not AdapterLifecycleState.DISCONNECTING:
        await asyncio.sleep(0)
    adapter.release_discovery.set()

    with pytest.raises(AgentConnectionError, match="Connection changed"):
        await discovering
    await disconnecting
    assert adapter._capabilities is None


@run_async
async def test_foreign_or_unknown_session_ids_are_rejected_consistently():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    foreign_id = uuid4()
    message = AgentMessage(uuid4(), foreign_id, AgentMessageRole.USER, "hello")

    with pytest.raises(AgentSessionError):
        await adapter.send_message(message)
    with pytest.raises(AgentSessionError):
        await anext(adapter.stream_events(foreign_id))
    with pytest.raises(AgentSessionError):
        await adapter.cancel(foreign_id)


@run_async
async def test_persisted_session_can_be_resumed_without_prior_in_memory_registration():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    persisted = AgentSession(uuid4(), AgentId.CODEX, "native-id-restored")

    resumed = await adapter.resume_session(persisted)
    sent = await adapter.send_message(
        AgentMessage(uuid4(), persisted.session_id, AgentMessageRole.USER, "restored")
    )

    assert resumed.session_id == persisted.session_id
    assert resumed.native_session_id == "native-id-restored"
    assert sent.session_id == persisted.session_id


@run_async
async def test_consumer_closing_stream_closes_native_iterator():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    session = await adapter.create_session()
    stream = adapter.stream_events(session.session_id)

    await anext(stream)
    await stream.aclose()

    assert adapter.stream_cleaned.is_set()
    assert not adapter._active_streams


@run_async
async def test_stream_exception_closes_native_iterator():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    session = await adapter.create_session()
    adapter.raise_stream = True

    with pytest.raises(AgentProtocolError, match="Native event stream failed") as raised:
        await anext(adapter.stream_events(session.session_id))

    assert isinstance(raised.value.__cause__, AgentNativeCause)
    assert raised.value.__context__ is None
    assert adapter.stream_cleaned.is_set()
    assert not adapter._active_streams


@run_async
async def test_disconnect_closes_an_active_blocked_stream():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    session = await adapter.create_session()
    adapter.block_stream = True

    async def consume() -> None:
        with pytest.raises(StopAsyncIteration):
            await anext(adapter.stream_events(session.session_id))

    consumer = asyncio.create_task(consume())
    await adapter.stream_started.wait()
    await adapter.disconnect()
    await consumer

    assert adapter.stream_cleaned.is_set()
    assert not adapter._active_streams
    assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED


@run_async
async def test_session_cancel_closes_its_active_stream():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    session = await adapter.create_session()
    adapter.block_stream = True

    async def consume() -> None:
        with pytest.raises(StopAsyncIteration):
            await anext(adapter.stream_events(session.session_id))

    consumer = asyncio.create_task(consume())
    await adapter.stream_started.wait()
    await adapter.cancel(session.session_id)
    await consumer

    assert adapter.cancelled_session == session.session_id
    assert adapter.stream_cleaned.is_set()
    assert not adapter._active_streams


@run_async
async def test_partial_connection_failure_cleans_up_and_allows_reconnection():
    adapter = FakeAdapter(fail_connect=True)

    with pytest.raises(AgentConnectionError) as raised:
        await adapter.connect()
    assert isinstance(raised.value.__cause__, AgentNativeCause)
    assert "builtins.OSError" in raised.value.__cause__.native_types
    assert adapter.disconnected
    assert adapter.lifecycle_state is AdapterLifecycleState.FAILED

    adapter.fail_connect = False
    await adapter.connect()
    assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED


@run_async
async def test_partial_connection_failure_preserves_original_cause_when_cleanup_fails():
    adapter = FakeAdapter(fail_connect=True)
    adapter.fail_cleanup = True

    with pytest.raises(AgentConnectionError) as raised:
        await adapter.connect()

    assert isinstance(raised.value.__cause__, AgentNativeCause)
    assert "builtins.OSError" in raised.value.__cause__.native_types


@run_async
async def test_typed_connection_and_disconnect_errors_keep_their_subclasses():
    adapter = FakeAdapter()

    async def fail_authentication() -> None:
        raise AgentAuthenticationError(
            "unsafe native message", code="auth_denied", context={"attempt": 2}
        )

    adapter._connect = fail_authentication
    with pytest.raises(AgentAuthenticationError) as connect_error:
        await adapter.connect()
    assert connect_error.value.code == "auth_denied"
    assert connect_error.value.context["attempt"] == 2
    assert isinstance(connect_error.value.__cause__, AgentNativeCause)
    assert connect_error.value.__context__ is None

    adapter = FakeAdapter()
    await adapter.connect()

    async def fail_disconnect() -> None:
        raise AgentConnectionError("native disconnect detail", retryable=False)

    adapter._disconnect = fail_disconnect
    with pytest.raises(AgentConnectionError) as disconnect_error:
        await adapter.disconnect()
    assert disconnect_error.value.retryable is False
    assert isinstance(disconnect_error.value.__cause__, AgentNativeCause)
    assert disconnect_error.value.__context__ is None


@run_async
async def test_typed_capability_session_timeout_and_stream_errors_are_preserved():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()

    async def fail_capabilities() -> AgentCapabilities:
        raise CoreCapabilityError("capability denied", code="capability_denied")

    adapter._discover_capabilities = fail_capabilities
    with pytest.raises(CoreCapabilityError) as capability_error:
        await adapter.discover_capabilities()
    assert capability_error.value.code == "capability_denied"

    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()
    await adapter.discover_capabilities()
    session = await adapter.create_session()

    async def fail_message(message: AgentMessage) -> AgentMessage:
        raise AgentTimeoutError("native timed out", retryable=True, native_code="ETIMEDOUT")

    adapter._send_message = fail_message
    message = AgentMessage(uuid4(), session.session_id, AgentMessageRole.USER, "hello")
    with pytest.raises(AgentTimeoutError) as timeout_error:
        await adapter.send_message(message)
    assert timeout_error.value.retryable is True
    assert timeout_error.value.native_code == "ETIMEDOUT"

    async def fail_sessions() -> tuple[AgentSession, ...]:
        raise CoreSessionError("native session rejected", code="session_rejected")

    adapter._list_sessions = fail_sessions
    with pytest.raises(CoreSessionError) as session_error:
        await adapter.list_sessions()
    assert session_error.value.code == "session_rejected"

    async def fail_stream(session_id: UUID) -> AsyncIterator[AgentEvent]:
        raise AgentProtocolError("native stream rejected", native_code="STREAM_INVALID")
        yield  # pragma: no cover

    adapter._stream_events = fail_stream
    with pytest.raises(AgentProtocolError) as stream_error:
        await anext(adapter.stream_events(session.session_id))
    assert stream_error.value.native_code == "STREAM_INVALID"
    assert isinstance(stream_error.value.__cause__, AgentNativeCause)
    assert stream_error.value.__context__ is None

    def fail_stream_creation(session_id: UUID) -> AsyncIterator[AgentEvent]:
        raise CoreSessionError("stream session failed", code="stream_session_failed")

    adapter._stream_events = fail_stream_creation
    with pytest.raises(CoreSessionError) as creation_error:
        await anext(adapter.stream_events(session.session_id))
    assert creation_error.value.code == "stream_session_failed"
    assert isinstance(creation_error.value.__cause__, AgentNativeCause)
    assert creation_error.value.__context__ is None


@run_async
async def test_unknown_native_operation_error_keeps_protocol_fallback_classification():
    adapter = FakeAdapter(enabled_capabilities())
    await adapter.connect()

    async def fail_capabilities() -> AgentCapabilities:
        raise RuntimeError("native detail with token=UNKNOWN_SYNTHETIC_312")

    adapter._discover_capabilities = fail_capabilities
    with pytest.raises(AgentProtocolError) as raised:
        await adapter.discover_capabilities()

    assert "UNKNOWN_SYNTHETIC_312" not in str(raised.value)
    assert isinstance(raised.value.__cause__, AgentNativeCause)
