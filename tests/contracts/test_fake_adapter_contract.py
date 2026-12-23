import asyncio
from uuid import uuid4

import pytest

from lothyr_ai.agents.base import AgentCapabilityError
from lothyr_ai.core.agent import (
    AgentCapabilities,
    AgentEventCategory,
    AgentId,
    AgentMessage,
    AgentMessageRole,
    AgentSession,
    AgentSessionStatus,
    ApprovalDecision,
    ApprovalResponse,
)
from lothyr_ai.core.errors import AgentSessionError
from tests.contracts.agent_adapter_contract import AgentAdapterContract
from tests.fakes.agent_adapter import AdapterTestControls, FailureFactory, FakeAgentAdapter


class TestFakeAdapterContract(AgentAdapterContract):
    capability_profile = AgentCapabilities(
        session_creation=True,
        message_submission=True,
        cancellation=True,
        approval_handling=True,
        streaming=True,
        session_resume=True,
        session_list=True,
    )
    expected_native_event_types = (
        "fake.message",
        "fake.progress",
        "future.fake/unknown",
    )
    preserves_session_metadata = True

    def adapter_factory(
        self,
        *,
        capabilities: AgentCapabilities,
        failures: dict[str, FailureFactory] | None = None,
    ) -> FakeAgentAdapter:
        return FakeAgentAdapter(
            agent_id=AgentId.CODEX,
            capabilities=capabilities,
            failures=failures,
        )

    def controls(self, adapter: FakeAgentAdapter) -> AdapterTestControls:
        return adapter.controls

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "capability,session_source",
        (
            ("session_creation", None),
            ("session_resume", None),
            ("session_list", None),
            ("message_submission", "session_creation"),
            ("message_submission", "session_resume"),
            ("cancellation", "session_creation"),
            ("cancellation", "session_resume"),
            ("streaming", "session_creation"),
            ("streaming", "session_resume"),
            ("approval_handling", None),
        ),
    )
    async def test_optional_operations_pass_with_partial_profiles(
        self, capability, session_source
    ):
        profile_values = {capability: True}
        if session_source is not None:
            profile_values[session_source] = True
        profile = AgentCapabilities(**profile_values)
        async with self.adapter_scope(capabilities=profile) as adapter:
            await self._connected(adapter)
            controls = self.controls(adapter)
            if capability == "session_creation":
                session = await self._await_bounded(
                    adapter.create_session(), "partial-profile session creation"
                )
                assert session.agent_id is adapter.agent_id
                assert controls.calls["create_session"] == 1
            elif capability == "session_resume":
                restored = AgentSession(uuid4(), adapter.agent_id, "same-native-id")
                assert await self._await_bounded(
                    adapter.resume_session(restored), "partial-profile session restoration"
                ) == restored
                assert controls.calls["resume_session"] == 1
            elif capability == "session_list":
                assert await self._await_bounded(
                    adapter.list_sessions(), "partial-profile session listing"
                ) == ()
                assert controls.calls["list_sessions"] == 1
            elif capability == "message_submission":
                session = await self._session_from_source(adapter, session_source)
                message = AgentMessage(
                    uuid4(), session.session_id, AgentMessageRole.USER, "partial profile"
                )
                assert await self._await_bounded(
                    adapter.send_message(message), "partial-profile message submission"
                ) == message
                assert controls.calls["send_message"] == 1
                assert controls.calls["create_session"] == (
                    1 if session_source == "session_creation" else 0
                )
                assert controls.calls["resume_session"] == (
                    1 if session_source == "session_resume" else 0
                )
            elif capability == "cancellation":
                session = await self._session_from_source(adapter, session_source)
                await self._await_bounded(
                    adapter.cancel(session.session_id), "partial-profile cancellation"
                )
                assert controls.calls["cancel"] == 1
                assert controls.calls["create_session"] == (
                    1 if session_source == "session_creation" else 0
                )
                assert controls.calls["resume_session"] == (
                    1 if session_source == "session_resume" else 0
                )
            elif capability == "streaming":
                session = await self._session_from_source(adapter, session_source)
                events = await self._await_bounded(
                    self._collect_events(adapter, session.session_id),
                    "partial-profile stream completion",
                )
                assert events
                assert controls.calls["stream_iteration"] == 1
                assert controls.calls["create_session"] == (
                    1 if session_source == "session_creation" else 0
                )
                assert controls.calls["resume_session"] == (
                    1 if session_source == "session_resume" else 0
                )
            else:
                response = ApprovalResponse(uuid4(), ApprovalDecision.APPROVED)
                await self._await_bounded(
                    adapter.respond_approval(response), "partial-profile approval response"
                )
                assert controls.approval_responses == [response]

    async def _session_from_source(self, adapter, source):
        if source == "session_resume":
            restored = AgentSession(
                uuid4(), adapter.agent_id, f"fake-restored-native-{uuid4()}"
            )
            return await self._await_bounded(
                adapter.resume_session(restored), "restored session setup"
            )
        return await self._await_bounded(adapter.create_session(), "created session setup")

    @pytest.mark.asyncio
    async def test_fake_duplicate_native_ids_keep_distinct_lothyr_session_ids(self):
        async with self.adapter_scope() as first:
            await self._connected(first)
            first_session = await self._await_bounded(
                first.create_session(), "first fake session creation"
            )
            async with self.adapter_scope() as second:
                await self._connected(second)
                second_session = await self._await_bounded(
                    second.create_session(), "second fake session creation"
                )
        assert first_session.native_session_id == second_session.native_session_id
        assert first_session.session_id != second_session.session_id

    @pytest.mark.asyncio
    async def test_fake_event_categories_and_fixture_payload_are_preserved(self):
        async with self.adapter_scope() as adapter:
            await self._connected(adapter)
            session = await self._await_bounded(
                adapter.create_session(), "fake event session creation"
            )
            events = await self._await_bounded(
                self._collect_events(adapter, session.session_id), "fake event collection"
            )
        assert [event.category for event in events] == [
            AgentEventCategory.MESSAGE_RECEIVED,
            AgentEventCategory.STREAM_PROGRESS,
            AgentEventCategory.NATIVE_EVENT,
        ]
        assert events[-1].native_payload["unmodeled"] == ("preserved",)

    @pytest.mark.asyncio
    async def test_owned_session_can_come_from_listing(self):
        profile = AgentCapabilities(session_list=True, message_submission=True)
        async with self.adapter_scope(capabilities=profile) as adapter:
            await self._connected(adapter)
            listed = AgentSession(
                uuid4(), adapter.agent_id, "listed-native-session", AgentSessionStatus.ACTIVE
            )
            adapter.sessions[listed.session_id] = listed
            assert await self._owned_session(adapter) == listed
            message = AgentMessage(
                uuid4(), listed.session_id, AgentMessageRole.USER, "from listed session"
            )
            assert await self._await_bounded(
                adapter.send_message(message), "message using listed session"
            ) == message

    @pytest.mark.asyncio
    async def test_owned_session_skips_foreign_session_listing(self):
        profile = AgentCapabilities(session_list=True, message_submission=True)
        async with self.adapter_scope(capabilities=profile) as adapter:
            await self._connected(adapter)
            foreign = AgentSession(
                uuid4(), AgentId.OPENCODE, "foreign-listed-native-session"
            )
            adapter.sessions[foreign.session_id] = foreign
            with pytest.raises(pytest.skip.Exception, match="session listing rejected"):
                await self._owned_session(adapter)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "scenario,hook",
        (
            ("foreign_message", "send_message"),
            ("foreign_cancel", "cancel"),
            ("unknown_message", "send_message"),
            ("unknown_cancel", "cancel"),
            ("unknown_stream", "stream_create"),
        ),
    )
    async def test_rejected_session_does_not_invoke_native_operation_hook(
        self, scenario, hook
    ):
        async with self.adapter_scope() as first:
            await self._connected(first)
            owned = await self._await_bounded(
                first.create_session(), "foreign-session fixture creation"
            ) if scenario.startswith("foreign_") else None
            async with self.adapter_scope() as adapter:
                await self._connected(adapter)
                controls = self.controls(adapter)
                before = controls.calls[hook]
                session_id = owned.session_id if owned is not None else uuid4()
                with pytest.raises(AgentSessionError):
                    if scenario.endswith("message"):
                        message = AgentMessage(
                            uuid4(), session_id, AgentMessageRole.USER, "rejected"
                        )
                        await self._await_bounded(
                            adapter.send_message(message), f"{scenario} rejection"
                        )
                    elif scenario.endswith("cancel"):
                        await self._await_bounded(
                            adapter.cancel(session_id), f"{scenario} rejection"
                        )
                    else:
                        await self._await_bounded(
                            anext(adapter.stream_events(session_id)),
                            f"{scenario} rejection",
                        )
                assert controls.calls[hook] == before, (
                    f"{scenario} reached native hook {hook} despite session rejection"
                )

    @pytest.mark.asyncio
    async def test_capability_rediscovery_replaces_cached_profile(self):
        async with self.adapter_scope() as adapter:
            await self._await_bounded(adapter.connect(), "adapter connect")
            assert await self._await_bounded(
                adapter.discover_capabilities(), "initial capability discovery"
            ) == self.capability_profile
            adapter.capabilities = AgentCapabilities()
            assert await self._await_bounded(
                adapter.discover_capabilities(), "capability rediscovery"
            ) == AgentCapabilities()
            with pytest.raises(AgentCapabilityError):
                await self._await_bounded(
                    adapter.list_sessions(), "unsupported session listing after rediscovery"
                )
            assert adapter.controls.calls["list_sessions"] == 0

    @pytest.mark.asyncio
    async def test_harness_preserves_primary_failure_when_teardown_fails(self, monkeypatch):
        primary_error = AssertionError("primary assertion")

        async def fail_cleanup(adapter):
            raise RuntimeError("synthetic teardown failure")

        monkeypatch.setattr(self, "cleanup_adapter", fail_cleanup)
        release = asyncio.Event()
        started = asyncio.Event()
        task = None
        with pytest.raises(AssertionError, match="primary assertion") as raised:
            async with self.adapter_scope() as adapter:
                await self._await_bounded(adapter.connect(), "adapter connect")
                async def blocked_test_task():
                    started.set()
                    await release.wait()

                task = asyncio.create_task(blocked_test_task(), name="contract-primary-leak")
                await self._wait_for_control(started, "primary-failure task start")
                raise primary_error
        assert raised.value is primary_error
        assert task is not None and task.cancelled()
        assert any("primary failure preserved" in note for note in raised.value.__notes__)
        assert any("AssertionError" in note for note in raised.value.__notes__)

    @pytest.mark.asyncio
    async def test_cleanup_failure_is_reported_after_remaining_tasks_are_cancelled(
        self, monkeypatch
    ):
        cleanup_error = RuntimeError("synthetic cleanup failure without primary")

        async def fail_cleanup(adapter):
            raise cleanup_error

        monkeypatch.setattr(self, "cleanup_adapter", fail_cleanup)
        release = asyncio.Event()
        started = asyncio.Event()
        task = None
        with pytest.raises(RuntimeError, match="synthetic cleanup failure") as raised:
            async with self.adapter_scope() as adapter:
                await self._await_bounded(adapter.connect(), "adapter connect")

                async def blocked_test_task():
                    started.set()
                    await release.wait()

                task = asyncio.create_task(blocked_test_task(), name="contract-cleanup-leak")
                await self._wait_for_control(started, "cleanup-failure task start")
        assert raised.value is cleanup_error
        assert task is not None and task.cancelled()
        assert any("additional teardown failure: AssertionError" in note for note in raised.value.__notes__)

    @pytest.mark.asyncio
    async def test_teardown_reports_bounded_diagnostic_for_task_ignoring_cancellation(
        self, monkeypatch
    ):
        monkeypatch.setattr(self, "control_timeout_seconds", 0.01)
        initial_release = asyncio.Event()
        cancellation_release = asyncio.Event()
        started = asyncio.Event()
        task = None
        with pytest.raises(AssertionError, match="adapter contract left tasks running") as raised:
            async with self.adapter_scope():
                async def stubborn_task():
                    started.set()
                    try:
                        await initial_release.wait()
                    except asyncio.CancelledError:
                        await cancellation_release.wait()

                task = asyncio.create_task(stubborn_task(), name="contract-stubborn-task")
                await self._wait_for_control(started, "stubborn task start")
        assert any("did not finish within 0.01s" in note for note in raised.value.__notes__)
        cancellation_release.set()
        assert task is not None
        done, pending = await asyncio.wait({task}, timeout=0.5)
        assert task in done and not pending
