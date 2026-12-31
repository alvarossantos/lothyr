"""Unit tests for open_agent_session and async terminal chat loop."""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from lothyr_ai.context.runtime import open_knowledge_runtime
from lothyr_ai.core.agent import AgentId, AgentMessage, AgentMessageRole, AgentSession
from lothyr_ai.orchestration.agent_session import (
    default_adapter_factory,
    open_agent_session,
)
from lothyr_ai.orchestration.context_service import ContextOrchestrator
from lothyr_ai.ui.terminal import TerminalApp


class _FakeManager:
    def __init__(self) -> None:
        self.events: list[str] = []

    async def start(self, agent_id: AgentId, *, cwd: str | Path | None = None) -> str:
        self.events.append(f"start:{agent_id.value}")
        return "fake-transport"

    async def stop(self, agent_id: AgentId, timeout: float = 5.0) -> None:
        self.events.append(f"stop:{agent_id.value}")


class _FakeAdapter:
    def __init__(self, events: list[str], session_id: UUID) -> None:
        self._events = events
        self._session_id = session_id

    async def connect(self) -> None:
        self._events.append("connect")

    async def discover_capabilities(self) -> None:
        self._events.append("discover_capabilities")

    async def create_session(self) -> AgentSession:
        self._events.append("create_session")
        return AgentSession(
            session_id=self._session_id,
            agent_id=AgentId.CODEX,
            native_session_id="native-1",
        )

    async def send_message(self, message: AgentMessage) -> AgentMessage:
        self._events.append("send_message")
        return AgentMessage(
            message_id=uuid4(),
            session_id=message.session_id,
            role=AgentMessageRole.ASSISTANT,
            content=f"ASYNC:{message.content}",
        )

    async def disconnect(self) -> None:
        self._events.append("disconnect")


def test_open_agent_session_lifecycle_and_cleanup() -> None:
    manager = _FakeManager()
    expected_session_id = uuid4()

    async def _run() -> None:
        async with open_agent_session(
            AgentId.CODEX,
            manager=manager,  # type: ignore[arg-type]
            adapter_factory=lambda agent_id, transport: _FakeAdapter(
                manager.events, expected_session_id
            ),  # type: ignore[arg-type,return-value]
        ) as connected:
            assert connected.agent_id is AgentId.CODEX
            assert connected.session_id == expected_session_id
            assert manager.events == ["start:codex", "connect", "discover_capabilities", "create_session"]

    asyncio.run(_run())
    assert manager.events == [
        "start:codex",
        "connect",
        "discover_capabilities",
        "create_session",
        "disconnect",
        "stop:codex",
    ]


def test_open_agent_session_cleans_up_on_error() -> None:
    manager = _FakeManager()
    expected_session_id = uuid4()

    async def _run() -> None:
        with pytest.raises(RuntimeError, match="boom"):
            async with open_agent_session(
                AgentId.CODEX,
                manager=manager,  # type: ignore[arg-type]
                adapter_factory=lambda agent_id, transport: _FakeAdapter(
                    manager.events, expected_session_id
                ),  # type: ignore[arg-type,return-value]
            ):
                raise RuntimeError("boom")

    asyncio.run(_run())
    assert manager.events[-2:] == ["disconnect", "stop:codex"]


def test_default_adapter_factory_rejects_unsupported_agent() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        default_adapter_factory(AgentId.OPENCODE, object())


def test_terminal_run_async_uses_active_event_loop(tmp_path: Path) -> None:
    events: list[str] = []
    outputs: list[str] = []
    inputs = iter(["Arquitetura", "/quit"])
    session_id = uuid4()

    async def _run() -> None:
        with open_knowledge_runtime(
            vault_path=tmp_path / "vault",
            index_path=tmp_path / "cache" / "index.db",
        ) as runtime:
            runtime.store.write_note("arch.md", "# Arquitetura\nAsync loop OK.\n")
            orch = ContextOrchestrator(runtime.store)
            app = TerminalApp(
                runtime,
                orch,
                adapter=_FakeAdapter(events, session_id),  # type: ignore[arg-type]
                session_id=session_id,
                input_fn=lambda _: next(inputs),
                output_fn=outputs.append,
            )
            assert await app.run_async() == 0

    asyncio.run(_run())
    joined = "\n".join(outputs)
    assert "[fontes: arch.md]" in joined
    assert "ASYNC:" in joined
    assert events == ["send_message"]


class _StreamingFakeAdapter(_FakeAdapter):
    def __init__(self, events: list[str], session_id: UUID, *, hang: bool = False) -> None:
        super().__init__(events, session_id)
        self._hang = hang
        self._turn_started = asyncio.Event()

    async def send_message(self, message: AgentMessage) -> AgentMessage:
        self._events.append("send_message")
        self._turn_started.set()
        return AgentMessage(
            message_id=uuid4(),
            session_id=message.session_id,
            role=AgentMessageRole.ASSISTANT,
            content="",
        )

    async def stream_events(self, session_id: UUID):
        await self._turn_started.wait()
        from lothyr_ai.core.events import AgentEvent, AgentEventCategory

        yield AgentEvent(
            event_id=uuid4(),
            category=AgentEventCategory.MESSAGE_RECEIVED,
            native_event_type="item/agentMessage/delta",
            native_payload={"delta": "Olá "},
            agent_id=AgentId.CODEX.value,
            session_id=session_id,
            native_session_id="native-1",
            correlation_id=None,
        )
        yield AgentEvent(
            event_id=uuid4(),
            category=AgentEventCategory.MESSAGE_RECEIVED,
            native_event_type="item/agentMessage/delta",
            native_payload={"delta": "mundo!"},
            agent_id=AgentId.CODEX.value,
            session_id=session_id,
            native_session_id="native-1",
            correlation_id=None,
        )
        if self._hang:
            await asyncio.sleep(30)
        yield AgentEvent(
            event_id=uuid4(),
            category=AgentEventCategory.AGENT_STOPPED,
            native_event_type="turn/completed",
            native_payload={},
            agent_id=AgentId.CODEX.value,
            session_id=session_id,
            native_session_id="native-1",
            correlation_id=None,
        )

    async def cancel(self, session_id: UUID) -> None:
        self._events.append("cancel")


def test_terminal_streams_deltas_and_sources_before_completion(tmp_path: Path) -> None:
    events: list[str] = []
    outputs: list[str] = []
    inputs = iter(["Arquitetura", "/quit"])
    session_id = uuid4()

    async def _run() -> None:
        with open_knowledge_runtime(
            vault_path=tmp_path / "vault",
            index_path=tmp_path / "cache" / "index.db",
        ) as runtime:
            runtime.store.write_note("arch.md", "# Arquitetura\nStreaming OK.\n")
            orch = ContextOrchestrator(runtime.store)
            app = TerminalApp(
                runtime,
                orch,
                adapter=_StreamingFakeAdapter(events, session_id),  # type: ignore[arg-type]
                session_id=session_id,
                input_fn=lambda _: next(inputs),
                output_fn=outputs.append,
            )
            assert await app.run_async() == 0

    asyncio.run(_run())
    assert "[fontes: arch.md]" in outputs
    assert "Olá " in outputs
    assert "mundo!" in outputs
    assert events == ["send_message"]


def test_terminal_cancels_turn_on_cancelled_error(tmp_path: Path) -> None:
    events: list[str] = []
    outputs: list[str] = []
    session_id = uuid4()

    async def _run() -> None:
        with open_knowledge_runtime(
            vault_path=tmp_path / "vault",
            index_path=tmp_path / "cache" / "index.db",
        ) as runtime:
            runtime.store.write_note("arch.md", "# Arquitetura\nCancel OK.\n")
            orch = ContextOrchestrator(runtime.store)
            app = TerminalApp(
                runtime,
                orch,
                adapter=_StreamingFakeAdapter(events, session_id, hang=True),  # type: ignore[arg-type]
                session_id=session_id,
                output_fn=outputs.append,
            )
            task = asyncio.create_task(app.handle_line_async("Arquitetura"))
            await asyncio.sleep(0.05)
            task.cancel()
            assert await task is True

    asyncio.run(_run())
    assert "cancel" in events
    assert "[turno cancelado]" in outputs


class _FailingConnectAdapter(_FakeAdapter):
    """Adapter que falha no connect."""

    async def connect(self) -> None:
        self._events.append("connect")
        raise RuntimeError("handshake refused")


class _FailingDisconnectAdapter(_FakeAdapter):
    """Adapter que falha no disconnect."""

    async def disconnect(self) -> None:
        self._events.append("disconnect")
        raise OSError("transport closed")


class _FailingDiscoverAdapter(_FakeAdapter):
    """Adapter que falha no discover_capabilities."""

    async def discover_capabilities(self) -> None:
        self._events.append("discover_capabilities")
        raise RuntimeError("capabilities unavailable")


def test_open_agent_session_connect_failure_cleans_up() -> None:
    """Falha no connect deve propagar o erro e ainda parar o manager."""
    manager = _FakeManager()

    async def _run() -> None:
        with pytest.raises(RuntimeError, match="handshake refused"):
            async with open_agent_session(
                AgentId.CODEX,
                manager=manager,
                adapter_factory=lambda agent_id, transport: _FailingConnectAdapter(
                    manager.events, uuid4()
                ),
            ):
                pass  # pragma: no cover - nunca alcançado

    asyncio.run(_run())
    assert manager.events == ["start:codex", "connect", "disconnect", "stop:codex"]


def test_open_agent_session_discover_failure_cleans_up() -> None:
    """Falha no discover_capabilities deve desconectar o adapter e parar o manager."""
    manager = _FakeManager()

    async def _run() -> None:
        with pytest.raises(RuntimeError, match="capabilities unavailable"):
            async with open_agent_session(
                AgentId.CODEX,
                manager=manager,
                adapter_factory=lambda agent_id, transport: _FailingDiscoverAdapter(
                    manager.events, uuid4()
                ),
            ):
                pass  # pragma: no cover - nunca alcançado

    asyncio.run(_run())
    assert manager.events == [
        "start:codex",
        "connect",
        "discover_capabilities",
        "disconnect",
        "stop:codex",
    ]


def test_open_agent_session_disconnect_failure_is_swallowed() -> None:
    """Erro no disconnect não deve impedir o stop do manager."""
    manager = _FakeManager()

    async def _run() -> None:
        async with open_agent_session(
            AgentId.CODEX,
            manager=manager,
            adapter_factory=lambda agent_id, transport: _FailingDisconnectAdapter(
                manager.events, uuid4()
            ),
        ) as connected:
            assert connected.agent_id is AgentId.CODEX

    asyncio.run(_run())
    assert manager.events == [
        "start:codex",
        "connect",
        "discover_capabilities",
        "create_session",
        "disconnect",
        "stop:codex",
    ]
