from __future__ import annotations

import asyncio
import json
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio

from lothyr_ai.agents.base import AdapterLifecycleState, AgentAdapter
from lothyr_ai.core.agent import (
    AgentCapabilities,
    AgentEvent,
    AgentId,
    AgentMessage,
    AgentMessageRole,
    AgentSession,
    AgentSessionStatus,
    ApprovalDecision,
    ApprovalResponse,
)
from lothyr_ai.core.errors import (
    AgentAuthenticationError,
    AgentCapabilityError,
    AgentConnectionError,
    AgentErrorCode,
    AgentNativeCause,
    AgentProtocolError,
    AgentSessionError,
)
from tests.fakes.agent_adapter import AdapterTestControls, FailureFactory


class AgentAdapterContract:
    """Reusable public-contract tests for adapters backed by deterministic fakes.

    A subclass supplies `capability_profile`, `adapter_factory`, and `controls`.
    Factories accept a profile plus one-shot native-hook failure factories. The
    controls expose asyncio gates and hook counts so concurrency checks need no
    sleeps or real native protocol. Override cleanup_adapter for extra resources.
    """

    capability_profile: AgentCapabilities
    expected_native_event_types: tuple[str, ...] | None = None
    preserves_session_metadata = False
    control_timeout_seconds = 5.0

    def adapter_factory(
        self,
        *,
        capabilities: AgentCapabilities,
        failures: Mapping[str, FailureFactory] | None = None,
    ) -> AgentAdapter:
        raise NotImplementedError

    def controls(self, adapter: AgentAdapter) -> AdapterTestControls:
        raise NotImplementedError

    async def _wait_for_control(self, event: asyncio.Event, description: str) -> None:
        try:
            await asyncio.wait_for(event.wait(), timeout=self.control_timeout_seconds)
        except TimeoutError:
            pytest.fail(
                f"contract harness timed out after {self.control_timeout_seconds:g}s "
                f"waiting for {description}; check the fake hook gate and adapter cleanup"
            )

    async def _await_bounded(self, awaitable: Awaitable[Any], description: str) -> Any:
        task = asyncio.ensure_future(awaitable)
        _, pending = await asyncio.wait({task}, timeout=self.control_timeout_seconds)
        if pending:
            task.cancel()
            _, pending = await asyncio.wait(
                {task}, timeout=self.control_timeout_seconds
            )
            state = "cancellation is still pending" if pending else "operation was cancelled"
            pytest.fail(
                f"contract harness timed out after {self.control_timeout_seconds:g}s "
                f"waiting for {description}; {state}"
            )
        return task.result()

    async def cleanup_adapter(self, adapter: AgentAdapter) -> None:
        if adapter.lifecycle_state is not AdapterLifecycleState.DISCONNECTED:
            await self._await_bounded(adapter.disconnect(), "adapter cleanup disconnect")

    @asynccontextmanager
    async def adapter_scope(
        self,
        *,
        capabilities: AgentCapabilities | None = None,
        failures: Mapping[str, FailureFactory] | None = None,
    ) -> AsyncIterator[AgentAdapter]:
        adapter = self.adapter_factory(
            capabilities=self.capability_profile if capabilities is None else capabilities,
            failures=failures,
        )
        baseline_tasks = set(asyncio.all_tasks())
        active_error: BaseException | None = None
        try:
            yield adapter
        except BaseException as error:
            active_error = error
            raise
        finally:
            controls = self.controls(adapter)
            for gate in (
                controls.release_connect,
                controls.release_disconnect,
                controls.release_discovery,
                controls.release_send,
                controls.release_stream,
            ):
                gate.set()
            cleanup_errors: list[BaseException] = []
            cleanup_task = asyncio.create_task(
                self.cleanup_adapter(adapter), name="agent-adapter-contract-cleanup"
            )
            cleanup_cancel_requested = False
            done, pending = await asyncio.wait(
                {cleanup_task}, timeout=self.control_timeout_seconds
            )
            if pending:
                cleanup_errors.append(
                    TimeoutError(
                        "contract harness timed out waiting for adapter cleanup; "
                        f"operation=disconnect, limit={self.control_timeout_seconds:g}s"
                    )
                )
                cleanup_task.cancel()
                cleanup_cancel_requested = True
                done, pending = await asyncio.wait(
                    {cleanup_task}, timeout=self.control_timeout_seconds
                )
                if pending:
                    cleanup_errors.append(
                        TimeoutError(
                            "adapter cleanup task did not finish after cancellation; "
                            f"task={cleanup_task.get_name()}"
                        )
                    )
            for task in done:
                if task.cancelled():
                    if not cleanup_cancel_requested:
                        cleanup_errors.append(
                            asyncio.CancelledError("adapter cleanup was cancelled")
                        )
                else:
                    cleanup_error = task.exception()
                    if cleanup_error is not None:
                        cleanup_errors.append(cleanup_error)

            leaked = set(asyncio.all_tasks()) - baseline_tasks - {asyncio.current_task()}
            task_leak_error: AssertionError | None = None
            if leaked:
                for task in leaked:
                    task.cancel()
                done, pending = await asyncio.wait(
                    leaked, timeout=self.control_timeout_seconds
                )
                for task in done:
                    if not task.cancelled():
                        task_error = task.exception()
                        if task_error is not None:
                            cleanup_errors.append(task_error)
                task_names = ", ".join(sorted(task.get_name() for task in leaked))
                task_leak_error = AssertionError(
                    "adapter contract left tasks running; cancellation and join attempted: "
                    + task_names
                )
                if pending:
                    task_leak_error.add_note(
                        "canceled task(s) did not finish within "
                        f"{self.control_timeout_seconds:g}s for: "
                        + ", ".join(sorted(task.get_name() for task in pending))
                    )
                cleanup_errors.append(task_leak_error)

            if active_error is not None:
                for cleanup_error in cleanup_errors:
                    active_error.add_note(
                        "adapter contract cleanup also failed: "
                        f"{type(cleanup_error).__name__}; primary failure preserved"
                    )
                    if cleanup_error is task_leak_error:
                        active_error.add_note(str(task_leak_error))
                        for note in getattr(task_leak_error, "__notes__", ()):
                            active_error.add_note(note)
            elif cleanup_errors:
                primary_cleanup_error, *secondary_errors = cleanup_errors
                for cleanup_error in secondary_errors:
                    primary_cleanup_error.add_note(
                        "additional teardown failure: "
                        f"{type(cleanup_error).__name__}"
                    )
                    if cleanup_error is task_leak_error:
                        primary_cleanup_error.add_note(str(task_leak_error))
                        for note in getattr(task_leak_error, "__notes__", ()):
                            primary_cleanup_error.add_note(note)
                raise primary_cleanup_error

    @pytest_asyncio.fixture
    async def contract_adapter(self) -> AsyncIterator[AgentAdapter]:
        async with self.adapter_scope() as adapter:
            yield adapter

    async def _connected(self, adapter: AgentAdapter) -> AgentCapabilities:
        await self._await_bounded(adapter.connect(), "adapter connect")
        return await self._await_bounded(
            adapter.discover_capabilities(), "capability discovery"
        )

    async def _owned_session(self, adapter: AgentAdapter) -> AgentSession:
        """Use any advertised session operation to establish ownership."""
        profile = await self._await_bounded(
            adapter.discover_capabilities(), "capability discovery for owned session"
        )
        if profile.session_creation:
            return await self._await_bounded(adapter.create_session(), "session creation")
        if profile.session_resume:
            session = AgentSession(
                uuid4(), adapter.agent_id, f"contract-native-session-{uuid4()}"
            )
            return await self._await_bounded(
                adapter.resume_session(session), "session restoration"
            )
        if profile.session_list:
            try:
                sessions = await self._await_bounded(
                    adapter.list_sessions(), "session listing for owned session"
                )
            except AgentSessionError as error:
                pytest.skip(
                    "operation requires a valid owned session; session listing rejected "
                    f"its result ({type(error).__name__})"
                )
            if isinstance(sessions, tuple):
                for session in sessions:
                    if (
                        isinstance(session, AgentSession)
                        and session.agent_id == adapter.agent_id
                        and isinstance(session.session_id, UUID)
                        and isinstance(session.native_session_id, str)
                        and bool(session.native_session_id.strip())
                        and session.status is AgentSessionStatus.ACTIVE
                    ):
                        return session
                pytest.skip(
                    "operation requires a listed owned active AgentSession with a UUID "
                    "and nonempty native session ID; no suitable session was returned"
                )
            pytest.skip(
                "operation requires a valid owned session; list_sessions did not return "
                "a tuple of AgentSession values"
            )
        pytest.skip(
            "operation requires an owned session; profile advertises no session creation, "
            "restoration, or listing capability"
        )

    async def _disconnect_from_test_harness(
        self, adapter: AgentAdapter, requested: asyncio.Event
    ) -> None:
        requested.set()
        await adapter.disconnect()

    def _require_capabilities(self, *names: str) -> None:
        missing = [name for name in names if not getattr(self.capability_profile, name)]
        if missing:
            pytest.skip(f"adapter profile does not advertise: {', '.join(missing)}")

    @pytest.mark.asyncio
    async def test_lifecycle_is_idempotent_and_reconnectable(self, contract_adapter):
        adapter = contract_adapter
        assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED
        await self._await_bounded(adapter.connect(), "adapter connect")
        assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED
        await self._await_bounded(adapter.connect(), "idempotent adapter connect")
        capabilities = await self._await_bounded(
            adapter.discover_capabilities(), "capability discovery"
        )
        assert capabilities == self.capability_profile
        await self._await_bounded(adapter.disconnect(), "adapter disconnect")
        assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED
        await self._await_bounded(adapter.disconnect(), "idempotent adapter disconnect")
        with pytest.raises(AgentConnectionError):
            await self._await_bounded(
                adapter.discover_capabilities(), "discovery while disconnected"
            )
        await self._await_bounded(adapter.connect(), "adapter reconnect")
        assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED

    @pytest.mark.asyncio
    async def test_connection_and_shutdown_leave_no_tasks(self):
        async with self.adapter_scope() as adapter:
            baseline = set(asyncio.all_tasks())
            await self._await_bounded(adapter.connect(), "adapter connect")
            await self._await_bounded(adapter.discover_capabilities(), "capability discovery")
            await self._await_bounded(adapter.disconnect(), "adapter disconnect")
            leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
            assert not leaked, f"tasks leaked by connect/disconnect: {leaked!r}"

    @pytest.mark.asyncio
    async def test_connect_disconnect_race_serializes_without_sleeps(self):
        async with self.adapter_scope() as adapter:
            controls = self.controls(adapter)
            controls.release_connect.clear()
            connecting = asyncio.create_task(adapter.connect())
            await self._wait_for_control(controls.connect_started, "native connect hook")
            disconnect_requested = asyncio.Event()
            disconnecting = asyncio.create_task(
                self._disconnect_from_test_harness(adapter, disconnect_requested)
            )
            await self._wait_for_control(disconnect_requested, "disconnect request")
            assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTING
            controls.release_connect.set()
            await self._await_bounded(
                asyncio.gather(connecting, disconnecting), "connect/disconnect race"
            )
            assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED
            assert controls.calls["connect"] == 1
            assert controls.calls["disconnect"] == 1

    @pytest.mark.asyncio
    async def test_operation_during_disconnect_is_rejected_until_transport_closes(self):
        async with self.adapter_scope() as adapter:
            await self._connected(adapter)
            controls = self.controls(adapter)
            controls.release_disconnect.clear()
            disconnect_requested = asyncio.Event()
            disconnecting = asyncio.create_task(
                self._disconnect_from_test_harness(adapter, disconnect_requested)
            )
            await self._wait_for_control(disconnect_requested, "disconnect request")
            await self._wait_for_control(controls.disconnect_started, "native disconnect hook")
            assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTING
            with pytest.raises(AgentConnectionError):
                await self._await_bounded(
                    adapter.discover_capabilities(), "discovery while disconnecting"
                )
            controls.release_disconnect.set()
            await self._await_bounded(disconnecting, "native disconnect completion")

    @pytest.mark.asyncio
    async def test_disconnect_drains_an_inflight_supported_operation(self):
        self._require_capabilities("message_submission")
        async with self.adapter_scope() as adapter:
            await self._connected(adapter)
            session = await self._owned_session(adapter)
            message = AgentMessage(uuid4(), session.session_id, AgentMessageRole.USER, "hello")
            controls = self.controls(adapter)
            controls.release_send.clear()
            sending = asyncio.create_task(adapter.send_message(message))
            await self._wait_for_control(controls.send_started, "message submission hook")
            disconnect_requested = asyncio.Event()
            disconnecting = asyncio.create_task(
                self._disconnect_from_test_harness(adapter, disconnect_requested)
            )
            await self._wait_for_control(disconnect_requested, "disconnect request")
            assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTING
            with pytest.raises(AgentConnectionError):
                await self._await_bounded(
                    adapter.discover_capabilities(), "discovery during in-flight drain"
                )
            assert controls.calls["disconnect"] == 0, (
                "native disconnect started before the in-flight message drained"
            )
            controls.release_send.set()
            assert await self._await_bounded(sending, "in-flight message submission") == message
            await self._wait_for_control(controls.disconnect_started, "native disconnect hook")
            await self._await_bounded(disconnecting, "disconnect after operation drain")
            assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED

    @pytest.mark.asyncio
    async def test_capabilities_are_required_before_dependent_operations(self, contract_adapter):
        self._require_capabilities("session_list")
        adapter = contract_adapter
        with pytest.raises(AgentConnectionError):
            await self._await_bounded(adapter.list_sessions(), "listing before connect")
        await self._await_bounded(adapter.connect(), "adapter connect")
        with pytest.raises(AgentCapabilityError):
            await self._await_bounded(adapter.list_sessions(), "unsupported session listing")
        assert await self._await_bounded(
            adapter.discover_capabilities(), "capability discovery"
        ) == self.capability_profile

    @pytest.mark.asyncio
    async def test_unsupported_capabilities_fail_before_native_hooks(self):
        unsupported = AgentCapabilities()
        async with self.adapter_scope(capabilities=unsupported) as adapter:
            await self._connected(adapter)
            controls = self.controls(adapter)
            before = controls.calls.copy()
            session = AgentSession(
                uuid4(), adapter.agent_id, f"contract-native-session-{uuid4()}"
            )
            message = AgentMessage(
                uuid4(), session.session_id, AgentMessageRole.USER, "not sent"
            )
            operations: tuple[tuple[str, Callable[[], object]], ...] = (
                ("create_session", lambda: adapter.create_session()),
                ("resume_session", lambda: adapter.resume_session(session)),
                ("list_sessions", lambda: adapter.list_sessions()),
                ("send_message", lambda: adapter.send_message(message)),
                ("cancel", lambda: adapter.cancel(session.session_id)),
                ("respond_approval", lambda: adapter.respond_approval(
                    ApprovalResponse(uuid4(), ApprovalDecision.APPROVED)
                )),
                ("stream_events", lambda: anext(adapter.stream_events(session.session_id))),
            )
            for operation_name, operation in operations:
                with pytest.raises(AgentCapabilityError):
                    await self._await_bounded(
                        operation(), f"unsupported {operation_name} operation"
                    )
            assert controls.calls == before

    @pytest.mark.asyncio
    async def test_each_unadvertised_profile_operation_is_rejected(self):
        capability_operations = {
            "session_creation": lambda adapter, session: adapter.create_session(),
            "session_resume": lambda adapter, session: adapter.resume_session(session),
            "session_list": lambda adapter, session: adapter.list_sessions(),
            "message_submission": lambda adapter, session: adapter.send_message(
                AgentMessage(uuid4(), session.session_id, AgentMessageRole.USER, "no")
            ),
            "cancellation": lambda adapter, session: adapter.cancel(session.session_id),
            "approval_handling": lambda adapter, session: adapter.respond_approval(
                ApprovalResponse(uuid4(), ApprovalDecision.APPROVED)
            ),
            "streaming": lambda adapter, session: anext(
                adapter.stream_events(session.session_id)
            ),
        }
        for capability, operation in capability_operations.items():
            if not getattr(self.capability_profile, capability):
                continue
            profile = replace(self.capability_profile, **{capability: False})
            async with self.adapter_scope(capabilities=profile) as adapter:
                await self._connected(adapter)
                session = AgentSession(
                    uuid4(), adapter.agent_id, f"contract-native-session-{uuid4()}"
                )
                before = self.controls(adapter).calls.copy()
                with pytest.raises(AgentCapabilityError):
                    await self._await_bounded(
                        operation(adapter, session), f"unsupported {capability} operation"
                    )
                assert self.controls(adapter).calls == before

    @pytest.mark.asyncio
    async def test_session_creation_returns_opaque_native_id(self, contract_adapter):
        self._require_capabilities("session_creation")
        adapter = contract_adapter
        await self._connected(adapter)
        metadata = {"purpose": "contract", "nested": {"items": ["before"]}}
        session = await self._await_bounded(
            adapter.create_session(metadata=metadata), "session creation"
        )
        metadata["nested"]["items"].append("after")
        assert session.agent_id is adapter.agent_id
        assert isinstance(session.session_id, UUID)
        assert isinstance(session.native_session_id, str)
        assert session.native_session_id.strip()
        assert session.session_id != session.native_session_id
        if self.preserves_session_metadata:
            assert session.metadata["purpose"] == "contract"
            assert session.metadata["nested"]["items"] == ("before",)

    @pytest.mark.asyncio
    async def test_session_restoration_preserves_internal_and_native_ids(self, contract_adapter):
        self._require_capabilities("session_resume")
        adapter = contract_adapter
        await self._connected(adapter)
        restored = AgentSession(
            uuid4(), adapter.agent_id, f"contract-native-session-{uuid4()}"
        )
        resumed = await self._await_bounded(
            adapter.resume_session(restored), "session restoration"
        )
        assert isinstance(resumed.session_id, UUID)
        assert resumed.session_id == restored.session_id
        assert resumed.native_session_id == restored.native_session_id

    @pytest.mark.asyncio
    async def test_session_listing_is_independently_supported(self, contract_adapter):
        self._require_capabilities("session_list")
        adapter = contract_adapter
        await self._connected(adapter)
        sessions = await self._await_bounded(adapter.list_sessions(), "session listing")
        assert isinstance(sessions, tuple)

    @pytest.mark.asyncio
    async def test_message_submission_is_independently_supported(self, contract_adapter):
        self._require_capabilities("message_submission")
        adapter = contract_adapter
        await self._connected(adapter)
        session = await self._owned_session(adapter)
        message = AgentMessage(uuid4(), session.session_id, AgentMessageRole.USER, "hello")
        assert await self._await_bounded(
            adapter.send_message(message), "message submission"
        ) == message

    @pytest.mark.asyncio
    async def test_cancellation_is_independently_supported(self, contract_adapter):
        self._require_capabilities("cancellation")
        adapter = contract_adapter
        await self._connected(adapter)
        session = await self._owned_session(adapter)
        await self._await_bounded(adapter.cancel(session.session_id), "session cancellation")
        assert self.controls(adapter).calls["cancel"] == 1

    @pytest.mark.asyncio
    async def test_event_streaming_is_independently_supported(self, contract_adapter):
        self._require_capabilities("streaming")
        adapter = contract_adapter
        await self._connected(adapter)
        session = await self._owned_session(adapter)
        events = await self._await_bounded(
            self._collect_events(adapter, session.session_id), "event stream completion"
        )
        assert events
        assert all(isinstance(event, AgentEvent) for event in events)
        assert all(event.session_id == session.session_id for event in events)
        assert all(event.native_session_id == session.native_session_id for event in events)

    async def _collect_events(self, adapter: AgentAdapter, session_id) -> list[AgentEvent]:
        return [event async for event in adapter.stream_events(session_id)]

    def _assert_immutable_payload(self, value: object) -> None:
        if isinstance(value, Mapping):
            with pytest.raises(TypeError):
                value["contract_mutation"] = True
            for nested in value.values():
                self._assert_immutable_payload(nested)
        elif isinstance(value, tuple):
            if value:
                with pytest.raises(TypeError):
                    value[0] = True
            for nested in value:
                self._assert_immutable_payload(nested)
        elif isinstance(value, frozenset):
            with pytest.raises(AttributeError):
                value.add("contract_mutation")
            for nested in value:
                self._assert_immutable_payload(nested)
        else:
            assert not isinstance(value, (dict, list, set, bytearray))

    @pytest.mark.asyncio
    async def test_approval_response_when_advertised(self, contract_adapter):
        self._require_capabilities("approval_handling")
        adapter = contract_adapter
        await self._connected(adapter)
        response = ApprovalResponse(uuid4(), ApprovalDecision.APPROVED)
        await self._await_bounded(
            adapter.respond_approval(response), "approval response delivery"
        )
        recorded = self.controls(adapter).approval_responses
        assert len(recorded) == 1
        assert recorded[0].request_id == response.request_id
        assert recorded[0].decision is response.decision
        assert recorded[0] == response

    @pytest.mark.asyncio
    async def test_foreign_session_rejected_for_message_submission(self):
        self._require_capabilities("message_submission")
        async with self.adapter_scope() as first:
            await self._connected(first)
            owned = await self._owned_session(first)
            async with self.adapter_scope() as second:
                await self._connected(second)
                message = AgentMessage(uuid4(), owned.session_id, AgentMessageRole.USER, "foreign")
                with pytest.raises(AgentSessionError):
                    await self._await_bounded(
                        second.send_message(message), "message using foreign session UUID"
                    )

    @pytest.mark.asyncio
    async def test_foreign_session_rejected_for_cancellation(self):
        self._require_capabilities("cancellation")
        async with self.adapter_scope() as first:
            await self._connected(first)
            owned = await self._owned_session(first)
            async with self.adapter_scope() as second:
                await self._connected(second)
                with pytest.raises(AgentSessionError):
                    await self._await_bounded(
                        second.cancel(owned.session_id), "cancellation using foreign session UUID"
                    )

    @pytest.mark.asyncio
    async def test_foreign_agent_session_is_rejected_when_resume_is_advertised(self):
        self._require_capabilities("session_resume")
        async with self.adapter_scope() as adapter:
            await self._connected(adapter)
            foreign_agent = next(agent for agent in AgentId if agent is not adapter.agent_id)
            foreign = AgentSession(
                uuid4(), foreign_agent, f"contract-native-session-{uuid4()}"
            )
            with pytest.raises(AgentSessionError):
                await self._await_bounded(
                    adapter.resume_session(foreign), "foreign session restoration"
                )

    @pytest.mark.asyncio
    async def test_unknown_session_id_is_rejected_for_message_submission(self, contract_adapter):
        self._require_capabilities("message_submission")
        adapter = contract_adapter
        await self._connected(adapter)
        unknown_id = uuid4()
        with pytest.raises(AgentSessionError):
            await self._await_bounded(
                adapter.send_message(
                    AgentMessage(uuid4(), unknown_id, AgentMessageRole.USER, "unknown")
                ),
                "message submission for unknown session",
            )

    @pytest.mark.asyncio
    async def test_unknown_session_id_is_rejected_for_cancellation(self, contract_adapter):
        self._require_capabilities("cancellation")
        adapter = contract_adapter
        await self._connected(adapter)
        with pytest.raises(AgentSessionError):
            await self._await_bounded(adapter.cancel(uuid4()), "cancellation for unknown session")

    @pytest.mark.asyncio
    async def test_unknown_session_id_is_rejected_for_streaming(self, contract_adapter):
        self._require_capabilities("streaming")
        adapter = contract_adapter
        await self._connected(adapter)
        with pytest.raises(AgentSessionError):
            await self._await_bounded(
                anext(adapter.stream_events(uuid4())), "stream for unknown session"
            )

    @pytest.mark.asyncio
    async def test_events_preserve_associations_payload_and_serializability(self, contract_adapter):
        self._require_capabilities("streaming")
        adapter = contract_adapter
        await self._connected(adapter)
        session = await self._owned_session(adapter)
        events = await self._await_bounded(
            self._collect_events(adapter, session.session_id), "event stream completion"
        )
        assert all(isinstance(event, AgentEvent) for event in events)
        assert [event.session_id for event in events] == [session.session_id] * len(events)
        assert all(event.agent_id == adapter.agent_id.value for event in events)
        assert all(event.native_session_id == session.native_session_id for event in events)
        assert all(event.correlation_id is not None for event in events)
        assert events
        if self.expected_native_event_types is not None:
            assert tuple(event.native_event_type for event in events) == self.expected_native_event_types
        assert all(event.timestamp.utcoffset().total_seconds() == 0 for event in events)
        assert all(isinstance(event.native_event_type, str) and event.native_event_type for event in events)
        for event in events:
            self._assert_immutable_payload(event.native_payload)
        assert json.loads(json.dumps([event.to_dict() for event in events], allow_nan=False))

    @pytest.mark.asyncio
    async def test_failed_connection_cleans_up_and_can_reconnect(self):
        async with self.adapter_scope(
            failures={"connect": lambda: RuntimeError("CONNECT_SYNTHETIC_504")}
        ) as adapter:
            controls = self.controls(adapter)
            with pytest.raises(AgentConnectionError) as raised:
                await self._await_bounded(adapter.connect(), "failing adapter connect")
            assert adapter.lifecycle_state is AdapterLifecycleState.FAILED
            assert controls.calls["disconnect"] == 1
            assert "CONNECT_SYNTHETIC_504" not in str(raised.value)
            with pytest.raises(AgentConnectionError):
                await self._await_bounded(
                    adapter.discover_capabilities(), "capability discovery after failed connect"
                )
            await self._await_bounded(adapter.connect(), "adapter reconnect after failure")
            assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED

    @pytest.mark.asyncio
    async def test_native_disconnect_failure_uses_connection_fallback(self):
        async with self.adapter_scope(
            failures={"disconnect": lambda: RuntimeError("DISCONNECT_SYNTHETIC_505")}
        ) as adapter:
            await self._connected(adapter)
            with pytest.raises(AgentConnectionError) as raised:
                await self._await_bounded(adapter.disconnect(), "failing adapter disconnect")
            rendered = "".join(traceback.format_exception(raised.value))
            assert adapter.lifecycle_state is AdapterLifecycleState.FAILED
            assert isinstance(raised.value.__cause__, AgentNativeCause)
            assert "DISCONNECT_SYNTHETIC_505" not in rendered
            assert raised.value.__context__ is None

    @pytest.mark.asyncio
    async def test_native_message_failure_uses_protocol_fallback(self):
        self._require_capabilities("message_submission")
        async with self.adapter_scope(
            failures={"send_message": lambda: RuntimeError("MESSAGE_SYNTHETIC_506")}
        ) as adapter:
            await self._connected(adapter)
            session = await self._owned_session(adapter)
            message = AgentMessage(uuid4(), session.session_id, AgentMessageRole.USER, "hello")
            with pytest.raises(AgentProtocolError) as raised:
                await self._await_bounded(
                    adapter.send_message(message), "failing message submission"
                )
            rendered = "".join(traceback.format_exception(raised.value))
            assert isinstance(raised.value.__cause__, AgentNativeCause)
            assert "MESSAGE_SYNTHETIC_506" not in rendered

    @pytest.mark.asyncio
    async def test_consumer_closure_cleans_native_producer(self):
        self._require_capabilities("streaming")
        async with self.adapter_scope() as adapter:
            await self._connected(adapter)
            session = await self._owned_session(adapter)
            stream = adapter.stream_events(session.session_id)
            await self._await_bounded(anext(stream), "first stream event")
            await self._await_bounded(stream.aclose(), "native producer closure")
            controls = self.controls(adapter)
            assert controls.stream_cleaned.is_set()
            with pytest.raises(StopAsyncIteration):
                await self._await_bounded(anext(stream), "closed stream completion")

    @pytest.mark.asyncio
    async def test_stream_iteration_error_is_typed_and_cleans_producer(self):
        self._require_capabilities("streaming")
        from lothyr_ai.core.errors import AgentNativeCause

        async with self.adapter_scope(
            failures={"stream_iteration": lambda: RuntimeError("token=CONTRACT_SYNTHETIC_801")}
        ) as adapter:
            await self._connected(adapter)
            session = await self._owned_session(adapter)
            with pytest.raises(AgentProtocolError) as raised:
                await self._await_bounded(
                    anext(adapter.stream_events(session.session_id)), "failing stream iteration"
                )
            rendered = "".join(traceback.format_exception(raised.value))
            assert isinstance(raised.value.__cause__, AgentNativeCause)
            assert raised.value.__context__ is None
            assert "CONTRACT_SYNTHETIC_801" not in rendered
            assert self.controls(adapter).stream_cleaned.is_set()

    @pytest.mark.asyncio
    async def test_stream_creation_error_is_typed_without_creating_a_producer(self):
        self._require_capabilities("streaming")
        async with self.adapter_scope(
            failures={"stream_create": lambda: RuntimeError("stream factory failed")}
        ) as adapter:
            await self._connected(adapter)
            session = await self._owned_session(adapter)
            controls = self.controls(adapter)
            with pytest.raises(AgentProtocolError):
                await self._await_bounded(
                    anext(adapter.stream_events(session.session_id)), "failing stream creation"
                )
            assert controls.calls["stream_create"] == 1
            assert controls.calls["stream_iteration"] == 0
            assert not controls.stream_cleaned.is_set()

    @pytest.mark.asyncio
    async def test_session_cancel_closes_active_stream_without_orphans(self):
        self._require_capabilities("streaming", "cancellation")
        async with self.adapter_scope() as adapter:
            await self._connected(adapter)
            session = await self._owned_session(adapter)
            controls = self.controls(adapter)
            controls.release_stream.clear()
            baseline = set(asyncio.all_tasks())

            async def consume() -> None:
                with pytest.raises(StopAsyncIteration):
                    await anext(adapter.stream_events(session.session_id))

            consumer = asyncio.create_task(consume())
            await self._wait_for_control(controls.stream_started, "stream producer start")
            await self._await_bounded(
                adapter.cancel(session.session_id), "session cancellation with active stream"
            )
            await self._await_bounded(consumer, "consumer after session cancellation")
            assert controls.calls["cancel"] == 1
            assert controls.stream_cleaned.is_set()
            assert consumer.done()
            assert not (set(asyncio.all_tasks()) - baseline - {asyncio.current_task()})

    @pytest.mark.asyncio
    async def test_disconnect_closes_active_stream_without_orphans(self):
        self._require_capabilities("streaming")
        async with self.adapter_scope() as adapter:
            await self._connected(adapter)
            session = await self._owned_session(adapter)
            controls = self.controls(adapter)
            controls.release_stream.clear()
            baseline = set(asyncio.all_tasks())

            async def consume() -> None:
                with pytest.raises(StopAsyncIteration):
                    await anext(adapter.stream_events(session.session_id))

            controls.stream_cleaned.clear()
            controls.release_stream.clear()
            controls.stream_started.clear()
            consumer = asyncio.create_task(consume())
            await self._wait_for_control(controls.stream_started, "stream producer restart")
            await self._await_bounded(adapter.disconnect(), "disconnect with active stream")
            await self._await_bounded(consumer, "consumer after adapter disconnect")
            assert controls.stream_cleaned.is_set()
            assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED
            assert not (set(asyncio.all_tasks()) - baseline - {asyncio.current_task()})

    @pytest.mark.asyncio
    async def test_stream_consumer_cancellation_propagates_and_cleans_producer(self):
        self._require_capabilities("streaming")
        async with self.adapter_scope() as adapter:
            await self._connected(adapter)
            session = await self._owned_session(adapter)
            controls = self.controls(adapter)
            controls.release_stream.clear()
            baseline = set(asyncio.all_tasks())
            consumer = asyncio.create_task(anext(adapter.stream_events(session.session_id)))
            await self._wait_for_control(controls.stream_started, "stream producer start")
            consumer.cancel()
            with pytest.raises(asyncio.CancelledError):
                await self._await_bounded(consumer, "cancelled stream consumer")
            assert controls.stream_cleaned.is_set()
            assert consumer.cancelled()
            assert not (set(asyncio.all_tasks()) - baseline - {asyncio.current_task()})

    @pytest.mark.asyncio
    async def test_typed_errors_keep_class_code_retryability_and_safe_context(self):
        original_errors: list[AgentAuthenticationError] = []

        def authentication_failure() -> AgentAuthenticationError:
            error = AgentAuthenticationError(
                "Authorization: Bearer CONTRACT_SYNTHETIC_302",
                code=AgentErrorCode.AUTHENTICATION,
                context={"reason": "denied", "api_token": "CONTRACT_SYNTHETIC_302"},
                retryable=False,
                native_code="AUTH_401",
            )
            original_errors.append(error)
            return error

        async with self.adapter_scope(
            failures={"discover_capabilities": authentication_failure}
        ) as adapter:
            await self._await_bounded(adapter.connect(), "connect before typed failure")
            with pytest.raises(AgentAuthenticationError) as raised:
                await self._await_bounded(
                    adapter.discover_capabilities(), "failing capability discovery"
                )
            error = raised.value
            assert error.code is AgentErrorCode.AUTHENTICATION
            assert error.retryable is False
            assert error.context["reason"] == "denied"
            assert error.context["api_token"] == "[REDACTED]"
            assert "CONTRACT_SYNTHETIC_302" not in str(error)
            assert isinstance(error.__cause__, AgentNativeCause)
            assert error.__context__ is None
            assert error is not original_errors[0]
            assert error.__cause__ is not original_errors[0]
            assert all(value is not original_errors[0] for value in vars(error.__cause__).values())

    @pytest.mark.asyncio
    async def test_asyncio_cancellation_is_not_reclassified_as_agent_error(self):
        async with self.adapter_scope(
            failures={"discover_capabilities": asyncio.CancelledError}
        ) as adapter:
            await self._await_bounded(adapter.connect(), "connect before cancellation")
            with pytest.raises(asyncio.CancelledError):
                await self._await_bounded(
                    adapter.discover_capabilities(), "cancelled capability discovery"
                )
            assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED
