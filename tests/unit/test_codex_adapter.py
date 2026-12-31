from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import pytest

from lothyr_ai.agents.adapters.codex import CodexAdapter, CodexTimeouts
from lothyr_ai.agents.base import AdapterLifecycleState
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
    AgentCapabilityError,
    AgentSessionError,
    AgentTimeoutError,
)


class _ReadResult:
    def __init__(self, data: bytes | None, closed: bool, eof: bool) -> None:
        self.data = data
        self.closed = closed
        self.eof = eof


class FakeTransport:
    """Transporte falso para testar o CodexAdapter isoladamente."""

    def __init__(self) -> None:
        self._read_queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._written_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._closed = False

    def write(self, data: bytes) -> Any:
        """Escreve dados no transporte falso."""

        async def _write() -> None:
            if self._closed:
                raise ConnectionError("Transport is closed")
            self._written_queue.put_nowait(data)

        return _write()

    async def wait_for_write(self, timeout: float = 5.0) -> bytes:
        """Aguarda uma escrita ser concluída e retorna os dados."""
        return await asyncio.wait_for(self._written_queue.get(), timeout=timeout)

    async def read(self) -> Any:
        """Lê uma linha do transporte falso."""
        result = await self._read_queue.get()
        if result is None:
            return _ReadResult(data=None, closed=True, eof=False)
        if result == b"":
            return _ReadResult(data=None, closed=False, eof=True)
        return _ReadResult(data=result, closed=False, eof=False)

    def is_running(self) -> bool:
        return not self._closed

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        self._closed = True
        await self._read_queue.put(None)

    def feed_line(self, line: str) -> None:
        """Insere uma linha JSON para ser lida pelo cliente."""
        self._read_queue.put_nowait(line.encode("utf-8") + b"\n")

    def feed_eof(self) -> None:
        self._read_queue.put_nowait(b"")


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport()


@pytest.fixture
async def adapter(transport: FakeTransport) -> CodexAdapter:
    a = CodexAdapter(transport, request_timeout=5.0)
    yield a


async def _connect_adapter(adapter: CodexAdapter, transport: FakeTransport) -> None:
    """Conecta o adapter simulando a resposta do servidor Codex."""
    connect_task = asyncio.create_task(adapter.connect())

    # Consome o initialize enviado pelo adapter
    written = await transport.wait_for_write()
    message = json.loads(written.decode("utf-8"))
    assert message["method"] == "initialize"
    req_id = message["id"]

    # Responde ao initialize
    response = {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {"capabilities": {}},
    }
    transport.feed_line(json.dumps(response))

    await connect_task
    assert adapter.lifecycle_state == AdapterLifecycleState.CONNECTED

    # Drena escritas pendentes (ex: notificação initialized)
    while not transport._written_queue.empty():
        await transport.wait_for_write(timeout=1.0)


async def _discover_capabilities(
    adapter: CodexAdapter, transport: FakeTransport
) -> AgentCapabilities:
    """Descobre capacidades simulando a resposta do servidor Codex."""
    caps_task = asyncio.create_task(adapter.discover_capabilities())

    written = await transport.wait_for_write()
    message = json.loads(written.decode("utf-8"))
    assert message["method"] == "modelProvider/capabilities/read"

    req_id = message["id"]
    response = {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {
            # ModelProviderCapabilitiesReadResponse (schema 0.180.0):
            # expõe imageGeneration/webSearch; flags de sessão vêm dos
            # defaults do adapter.
            "imageGeneration": False,
            "webSearch": False,
        },
    }
    transport.feed_line(json.dumps(response))

    caps = await caps_task
    return caps


async def _wait_for_approval(
    adapter: CodexAdapter, request_id: str, timeout: float = 3.0
) -> None:
    """Aguarda o read loop registrar o future de uma aprovação pendente."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if request_id in adapter._approval_futures:
            return
        await asyncio.sleep(0.01)
    raise AssertionError(
        f"Approval request {request_id} not registered"
    )


class TestCodexAdapterLifecycle:
    """Testes de ciclo de vida do CodexAdapter."""

    def test_agent_id_is_codex(self, adapter: CodexAdapter) -> None:
        assert adapter.agent_id == AgentId.CODEX

    def test_initial_state_is_disconnected(self, adapter: CodexAdapter) -> None:
        assert adapter.lifecycle_state == AdapterLifecycleState.DISCONNECTED

    @pytest.mark.asyncio
    async def test_connect_and_disconnect(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)
        assert adapter.lifecycle_state == AdapterLifecycleState.CONNECTED
        await adapter.disconnect()
        assert adapter.lifecycle_state == AdapterLifecycleState.DISCONNECTED


class TestCodexAdapterCapabilities:
    """Testes de descoberta de capacidades do CodexAdapter."""

    @pytest.mark.asyncio
    async def test_discover_capabilities(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)

        caps_task = asyncio.create_task(adapter.discover_capabilities())

        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "modelProvider/capabilities/read"

        req_id = message["id"]
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                # Schema real 0.180.0: ModelProviderCapabilitiesReadResponse
                # expõe imageGeneration/webSearch (flags de sessão = defaults).
                "imageGeneration": False,
                "webSearch": True,
            },
        }
        transport.feed_line(json.dumps(response))

        caps = await caps_task
        # Resposta real só expõe imageGeneration/webSearch; as flags de
        # sessão usam os defaults do adapter (operações implementadas).
        assert caps.session_creation is True
        assert caps.message_submission is True
        assert caps.cancellation is True
        assert caps.approval_handling is True
        assert caps.streaming is True
        # O endpoint real não expõe session_resume/session_list; o adapter
        # implementa thread/resume e thread/list, então defaults são True.
        assert caps.session_resume is True
        assert caps.session_list is True


class TestCodexAdapterSessions:
    """Testes de sessões do CodexAdapter."""

    @pytest.mark.asyncio
    async def test_create_session(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)

        session_task = asyncio.create_task(adapter.create_session())

        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "thread/start"

        req_id = message["id"]
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"thread": {"id": "thread_abc_123"}},
        }
        transport.feed_line(json.dumps(response))

        session = await session_task
        assert session.agent_id == AgentId.CODEX
        assert session.native_session_id == "thread_abc_123"
        assert session.status == AgentSessionStatus.ACTIVE
        assert isinstance(session.session_id, __import__("uuid").UUID)


class TestCodexAdapterListSessions:
    """Testes de listagem de sessões (thread/list com schema real)."""

    @pytest.mark.asyncio
    async def test_list_sessions_uses_data_and_id(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)

        list_task = asyncio.create_task(adapter.list_sessions())

        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "thread/list"
        assert message["params"] == {}

        req_id = message["id"]
        # ThreadListResponse: ``data`` é array de ``Thread`` (cada um com ``id``).
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "data": [
                    {"id": "thread_1"},
                    {"id": "thread_2"},
                ]
            },
        }
        transport.feed_line(json.dumps(response))

        sessions = await list_task
        assert len(sessions) == 2
        assert {s.native_session_id for s in sessions} == {
            "thread_1",
            "thread_2",
        }


class TestCodexAdapterCapabilitiesUnsupported:
    """Teste de capacidade não suportada -> AgentCapabilityError."""

    @pytest.mark.asyncio
    async def test_resume_unsupported_raises(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)

        caps_task = asyncio.create_task(adapter.discover_capabilities())
        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        req_id = message["id"]
        # sessionResume=False explicitamente -> resume deve ser bloqueado
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"sessionResume": False, "sessionList": True},
        }
        transport.feed_line(json.dumps(response))
        caps = await caps_task
        assert caps.session_resume is False

        # Cria sessão via thread/start
        create_task = asyncio.create_task(adapter.create_session())
        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        req_id = message["id"]
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"thread": {"id": "thread_r"}},
                }
            )
        )
        session = await create_task

        # resume_session deve lançar AgentCapabilityError
        with pytest.raises(AgentCapabilityError):
            await adapter.resume_session(session)


class TestCodexAdapterMessages:
    """Testes de envio de mensagens do CodexAdapter."""

    @pytest.mark.asyncio
    async def test_send_message(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)

        # Cria uma sessão primeiro
        session_task = asyncio.create_task(adapter.create_session())
        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "thread/start"
        req_id = message["id"]
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"thread": {"id": "thread_abc_123"}},
        }
        transport.feed_line(json.dumps(response))
        session = await session_task

        # Envia uma mensagem
        msg = AgentMessage(
            message_id=__import__("uuid").uuid4(),
            session_id=session.session_id,
            role=AgentMessageRole.USER,
            content="hello",
        )
        send_task = asyncio.create_task(adapter.send_message(msg))

        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "turn/start"
        assert message["params"]["threadId"] == "thread_abc_123"
        # TurnStartParams.input: array de UserInput (texto), NÃO "prompt".
        assert message["params"]["input"] == [{"type": "text", "text": "hello"}]
        assert "prompt" not in message["params"]

        req_id = message["id"]
        # TurnStartResponse: objeto ``turn`` com ``id`` (turnId).
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"turn": {"id": "turn_456", "status": "inProgress"}},
        }
        transport.feed_line(json.dumps(response))

        result = await send_task
        assert result.role == AgentMessageRole.ASSISTANT
        # O conteúdo do assistente é entregue via streaming (R3); o turn/start
        # devolve a referência do turno (turnId), não o texto final.
        assert result.native_message_id == "turn_456"
        assert result.content == ""

    @pytest.mark.asyncio
    async def test_send_message_unknown_session_raises(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)

        msg = AgentMessage(
            message_id=__import__("uuid").uuid4(),
            session_id=__import__("uuid").uuid4(),
            role=AgentMessageRole.USER,
            content="hello",
        )
        with pytest.raises(AgentSessionError):
            await adapter.send_message(msg)


class TestCodexAdapterCancel:
    """Testes de cancelamento do CodexAdapter."""

    @pytest.mark.asyncio
    async def test_cancel(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)

        # Cria sessão
        session_task = asyncio.create_task(adapter.create_session())
        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "thread/start"
        req_id = message["id"]
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"thread": {"id": "thread_abc_123"}},
        }
        transport.feed_line(json.dumps(response))
        session = await session_task

        # Inicia um turno para estabelecer o turnId atual
        msg = AgentMessage(
            message_id=__import__("uuid").uuid4(),
            session_id=session.session_id,
            role=AgentMessageRole.USER,
            content="hello",
        )
        send_task = asyncio.create_task(adapter.send_message(msg))
        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "turn/start"
        req_id = message["id"]
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"turn": {"id": "turn_456"}},
        }
        transport.feed_line(json.dumps(response))
        await send_task

        # Cancela
        cancel_task = asyncio.create_task(adapter.cancel(session.session_id))

        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "turn/interrupt"
        assert message["params"]["threadId"] == "thread_abc_123"
        # TurnInterruptParams exige threadId E turnId.
        assert message["params"]["turnId"] == "turn_456"

        req_id = message["id"]
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {},
        }
        transport.feed_line(json.dumps(response))

        await cancel_task


class TestCodexAdapterApproval:
    """Testes de aprovação do CodexAdapter (fluxo ServerRequest)."""

    @pytest.mark.asyncio
    async def test_respond_approval_command_execution(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        """Servidor envia ServerRequest de aprovação; adapter responde com
        ``{"decision": "accept"}`` no formato do schema."""
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)

        approval_id = __import__("uuid").uuid4()
        # Servidor envia o ServerRequest de aprovação (id = string UUID,
        # válido em RequestId = string|number)
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": str(approval_id),
                    "method": "item/commandExecution/requestApproval",
                    "params": {"threadId": "thread_abc_123"},
                }
            )
        )
        # Aguarda o read loop registrar a requisição de aprovação (future)
        await _wait_for_approval(adapter, str(approval_id))

        approval = ApprovalResponse(
            request_id=approval_id,
            decision=ApprovalDecision.APPROVED,
            reason="User approved",
        )
        approve_task = asyncio.create_task(adapter.respond_approval(approval))

        # O adapter responde ao ServerRequest com a decisão no schema
        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["jsonrpc"] == "2.0"
        assert message["id"] == str(approval_id)
        # CommandExecutionRequestApprovalResponse: requer "decision"
        assert message["result"] == {"decision": "accept"}

        await approve_task

    @pytest.mark.asyncio
    async def test_respond_approval_decline(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        """Decisão REJECTED gera ``{"decision": "decline"}``."""
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)

        approval_id = __import__("uuid").uuid4()
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": str(approval_id),
                    "method": "item/fileChange/requestApproval",
                    "params": {},
                }
            )
        )

        # Aguarda o read loop registrar a requisição de aprovação (future)
        await _wait_for_approval(adapter, str(approval_id))

        approval = ApprovalResponse(
            request_id=approval_id,
            decision=ApprovalDecision.REJECTED,
            reason="Not allowed",
        )
        approve_task = asyncio.create_task(adapter.respond_approval(approval))

        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["id"] == str(approval_id)
        assert message["result"] == {"decision": "decline"}

        await approve_task


class TestCodexAdapterDisconnect:
    """Testes de desconexão do CodexAdapter."""

    @pytest.mark.asyncio
    async def test_disconnect_stops_client(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)
        assert adapter.lifecycle_state == AdapterLifecycleState.CONNECTED

        await adapter.disconnect()
        assert adapter.lifecycle_state == AdapterLifecycleState.DISCONNECTED


async def _create_session_and_start_turn(
    adapter: CodexAdapter, transport: FakeTransport
) -> AgentSession:
    """Conecta, cria sessão e inicia um turno (para ter turnId)."""
    await _connect_adapter(adapter, transport)
    await _discover_capabilities(adapter, transport)

    create_task = asyncio.create_task(adapter.create_session())
    written = await transport.wait_for_write()
    message = json.loads(written.decode("utf-8"))
    assert message["method"] == "thread/start"
    req_id = message["id"]
    transport.feed_line(
        json.dumps(
            {"jsonrpc": "2.0", "id": req_id, "result": {"thread": {"id": "thread_stream"}}}
        )
    )
    session = await create_task

    msg = AgentMessage(
        message_id=__import__("uuid").uuid4(),
        session_id=session.session_id,
        role=AgentMessageRole.USER,
        content="hello",
    )
    send_task = asyncio.create_task(adapter.send_message(msg))
    written = await transport.wait_for_write()
    message = json.loads(written.decode("utf-8"))
    assert message["method"] == "turn/start"
    req_id = message["id"]
    transport.feed_line(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"turn": {"id": "turn_stream", "status": "inProgress"}},
            }
        )
    )
    await send_task
    return session


class TestCodexAdapterStreaming:
    """Testes de streaming (R3) com notificações reais do schema."""

    @pytest.mark.asyncio
    async def test_stream_accumulates_deltas_and_flushes(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        session = await _create_session_and_start_turn(adapter, transport)

        result: list[AgentEvent] = []

        async def _run() -> list[AgentEvent]:
            async for event in adapter.stream_events(session.session_id):
                result.append(event)
                if event.native_payload.get("text") == "Hello, world":
                    break
            return result

        collector = asyncio.create_task(_run())
        await asyncio.sleep(0.05)  # registra handlers antes de injetar

        # Deltas do assistente (método REAL do schema)
        for chunk in ("Hello", ", ", "world"):
            transport.feed_line(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "method": "item/agentMessage/delta",
                        "params": {
                            "threadId": "thread_stream",
                            "turnId": "turn_stream",
                            "itemId": "item_1",
                            "delta": chunk,
                        },
                    }
                )
            )
        # Conclusão do item com texto final
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "item/agentMessage/completed",
                    "params": {
                        "threadId": "thread_stream",
                        "turnId": "turn_stream",
                        "item": {
                            "id": "item_1",
                            "type": "agentMessage",
                            "text": "Hello, world",
                        },
                    },
                }
            )
        )

        events = await asyncio.wait_for(collector, timeout=3.0)
        texts = [
            e.native_payload.get("accumulated") or e.native_payload.get("text")
            for e in events
            if e.native_event_type in ("item/agentMessage/delta", "item/agentMessage/completed")
        ]
        # O flush final entrega o texto completo acumulado
        assert any(t == "Hello, world" for t in texts if t), texts
        # O último evento de texto é a mensagem completa
        assert texts[-1] == "Hello, world"

    @pytest.mark.asyncio
    async def test_stream_ignores_other_sessions(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        session = await _create_session_and_start_turn(adapter, transport)

        # Coleta em background para consumir e registrar handlers.
        collected: list[AgentEvent] = []

        async def _reader() -> None:
            async for event in adapter.stream_events(session.session_id):
                collected.append(event)

        reader = asyncio.create_task(_reader())
        await asyncio.sleep(0.05)

        # Notificação da sessão própria (deve chegar)
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "item/agentMessage/delta",
                    "params": {
                        "threadId": "thread_stream",
                        "turnId": "turn_stream",
                        "itemId": "item_1",
                        "delta": "own",
                    },
                }
            )
        )
        # Notificação de OUTRA sessão (não deve chegar)
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "item/agentMessage/delta",
                    "params": {
                        "threadId": "thread_other",
                        "turnId": "turn_other",
                        "itemId": "item_x",
                        "delta": "noise",
                    },
                }
            )
        )
        await asyncio.sleep(0.2)

        reader.cancel()
        with pytest.raises(asyncio.CancelledError):
            await reader

        deltas = [
            e.native_payload.get("accumulated")
            for e in collected
            if e.native_event_type == "item/agentMessage/delta"
        ]
        assert deltas == ["own"], deltas

    @pytest.mark.asyncio
    async def test_stream_backpressure_bounded_queue(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        # Fila pequena para exercitar backpressure
        adapter._stream_queue_size = 4
        session = await _create_session_and_start_turn(adapter, transport)

        result: list[AgentEvent] = []

        async def _run() -> list[AgentEvent]:
            async for event in adapter.stream_events(session.session_id):
                result.append(event)
                if event.native_payload.get("text") == "x" * 50:
                    break
            return result

        collector = asyncio.create_task(_run())
        await asyncio.sleep(0.05)  # registra handlers antes de injetar

        # Muitos deltas: a fila (4) enche e o backpressure descarta incrementais,
        # mas o flush final ainda entrega o texto completo.
        for i in range(50):
            transport.feed_line(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "method": "item/agentMessage/delta",
                        "params": {
                            "threadId": "thread_stream",
                            "turnId": "turn_stream",
                            "itemId": "item_1",
                            "delta": "x",
                        },
                    }
                )
            )
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "item/agentMessage/completed",
                    "params": {
                        "threadId": "thread_stream",
                        "turnId": "turn_stream",
                        "item": {
                            "id": "item_1",
                            "type": "agentMessage",
                            "text": "x" * 50,
                        },
                    },
                }
            )
        )

        events = await asyncio.wait_for(collector, timeout=3.0)
        # Ainda assim o conteúdo final é entregue íntegro
        final_texts = [
            e.native_payload.get("text")
            for e in events
            if e.native_event_type in ("item/agentMessage/completed", "item/completed")
        ]
        assert "x" * 50 in final_texts

    @pytest.mark.asyncio
    async def test_stream_unregisters_handlers_on_close(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        session = await _create_session_and_start_turn(adapter, transport)

        stream_task = asyncio.create_task(
            _collect_events(adapter.stream_events(session.session_id))
        )
        await asyncio.sleep(0.05)
        # Há handlers registrados para métodos reais
        assert adapter._client is not None
        registered = adapter._client._notification_handlers
        assert "item/agentMessage/delta" in registered

        stream_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await stream_task
        await asyncio.sleep(0.05)
        # Após o fechamento, o handler foi removido
        assert "item/agentMessage/delta" not in registered


class TestCodexAdapterStreamCancelAndErrors:
    """Cancelamento e erro no meio do stream (PR A, item 2)."""

    @pytest.mark.asyncio
    async def test_stream_cancel_mid_stream_no_orphans(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        """Cancelar no meio do stream encerra o iterador sem tarefas órfãs."""
        session = await _create_session_and_start_turn(adapter, transport)
        baseline = set(asyncio.all_tasks())

        stream_task = asyncio.create_task(
            _collect_events(adapter.stream_events(session.session_id))
        )
        await asyncio.sleep(0.1)  # registra handlers e começa a consumir

        # Injeta alguns deltas antes de cancelar
        for delta in ("a", "b"):
            transport.feed_line(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "method": "item/agentMessage/delta",
                        "params": {
                            "threadId": "thread_stream",
                            "turnId": "turn_stream",
                            "itemId": "item_1",
                            "delta": delta,
                        },
                    }
                )
            )
        await asyncio.sleep(0.1)

        # Cancelamento ativo: o servidor confirma com turn/completed
        cancel_task = asyncio.create_task(adapter.cancel(session.session_id))
        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        assert message["method"] == "turn/interrupt"
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "result": {"turn": {"id": "turn_stream", "status": "cancelled"}},
                }
            )
        )
        # turn/completed encerra o stream
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "turn/completed",
                    "params": {"threadId": "thread_stream", "turnId": "turn_stream"},
                }
            )
        )

        events = await asyncio.wait_for(stream_task, 3.0)
        await cancel_task
        await asyncio.sleep(0.1)

        # O stream entregou os deltas antes do cancelamento
        deltas = [
            e.native_payload.get("accumulated")
            for e in events
            if e.native_event_type == "item/agentMessage/delta"
        ]
        assert deltas == ["a", "ab"], deltas

        # Não há tarefas órfãs
        leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
        assert not leaked, f"tarefas órfãs após cancelar stream: {leaked!r}"

    @pytest.mark.asyncio
    async def test_stream_connection_eof_terminates_cleanly(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        """EOF na conexão encerra o stream sem erro e sem tarefas órfãs."""
        session = await _create_session_and_start_turn(adapter, transport)
        baseline = set(asyncio.all_tasks())

        stream_task = asyncio.create_task(
            _collect_events(adapter.stream_events(session.session_id))
        )
        await asyncio.sleep(0.1)

        # Fecha a conexão (simula o servidor caindo)
        transport.feed_eof()

        await asyncio.wait_for(stream_task, 3.0)
        await asyncio.sleep(0.1)

        # O stream terminou sem exceção (o cliente detectou o EOF)
        leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
        assert not leaked, f"tarefas órfãs após EOF: {leaked!r}"

    @pytest.mark.asyncio
    async def test_stream_invalid_notification_does_not_break(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        """Notificação com estrutura inválida não quebra o stream."""
        session = await _create_session_and_start_turn(adapter, transport)
        baseline = set(asyncio.all_tasks())

        stream = adapter.stream_events(session.session_id)
        stream_task = asyncio.create_task(anext(stream))
        await asyncio.sleep(0.1)

        # Notificação com parâmetros nulos (não deve quebrar o handler)
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "item/agentMessage/delta",
                    "params": None,
                }
            )
        )
        # Notificação de método desconhecido (deve ser ignorada silenciosamente)
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "unknown/method",
                    "params": {},
                }
            )
        )
        # Delta válido depois da notificação inválida (stream continua)
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "item/agentMessage/delta",
                    "params": {
                        "threadId": "thread_stream",
                        "turnId": "turn_stream",
                        "itemId": "item_1",
                        "delta": "ok",
                    },
                }
            )
        )

        # Lê o primeiro evento (o delta válido "ok")
        event = await asyncio.wait_for(stream_task, 3.0)
        assert event.native_event_type == "item/agentMessage/delta"
        assert event.native_payload.get("accumulated") == "ok"

        # Cancela o stream externamente
        stream_task = asyncio.create_task(anext(stream))
        stream_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await stream_task
        await stream.aclose()
        await asyncio.sleep(0.1)

        # Não há tarefas órfãs
        leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
        assert not leaked, f"tarefas órfãs após notificação inválida: {leaked!r}"



async def _collect_events(
    source: AsyncIterator[AgentEvent],
) -> list[AgentEvent]:
    """Consome até o fim do stream (com guarda contra hang)."""
    events: list[AgentEvent] = []
    async for event in source:
        events.append(event)
    return events


# ---------------------------------------------------------------------------
# R4 — Timeouts (Decisão B), concorrência e limpeza de aprovações
# ---------------------------------------------------------------------------


class _HangingClient:
    """Client falso cujo ``stop`` hangia, para exercitar o orçamento de shutdown."""

    async def stop(self) -> None:
        await asyncio.sleep(30)


async def _wait_method(transport: FakeTransport, method: str) -> dict[str, Any]:
    """Drena escritas até a requisição ``method`` e a retorna."""
    while True:
        written = await transport.wait_for_write()
        message = json.loads(written.decode("utf-8"))
        if message.get("method") == method:
            return message


async def _create_session_only(
    adapter: CodexAdapter, transport: FakeTransport
) -> AgentSession:
    """Cria uma sessão (thread/start) respondendo no transporte falso."""
    task = asyncio.create_task(adapter.create_session())
    msg = await _wait_method(transport, "thread/start")
    transport.feed_line(
        json.dumps(
            {"jsonrpc": "2.0", "id": msg["id"], "result": {"thread": {"id": "native-t1"}}}
        )
    )
    return await task


class TestCodexAdapterTimeouts:
    """R4: as 5 categorias de timeout (Decisão B), com defaults e configuração."""

    @pytest.mark.asyncio
    async def test_handshake_timeout(self, transport: FakeTransport) -> None:
        # handshake=0.3 (startup=10): só o handshake pode disparar.
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                handshake=0.3, startup=10.0, operation=10.0, shutdown=10.0,
                stream_idle=60.0,
            ),
        )
        connect_task = asyncio.create_task(adapter.connect())
        await transport.wait_for_write()  # initialize enviado; não respondo
        with pytest.raises(AgentTimeoutError):
            await asyncio.wait_for(connect_task, 2)
        assert adapter.lifecycle_state is AdapterLifecycleState.FAILED

    @pytest.mark.asyncio
    async def test_startup_timeout(self, transport: FakeTransport) -> None:
        # startup=0.3 (handshake=10): só o orçamento total de startup dispara.
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                startup=0.3, handshake=10.0, operation=10.0, shutdown=10.0,
                stream_idle=60.0,
            ),
        )
        connect_task = asyncio.create_task(adapter.connect())
        await transport.wait_for_write()
        with pytest.raises(AgentTimeoutError):
            await asyncio.wait_for(connect_task, 2)
        assert adapter.lifecycle_state is AdapterLifecycleState.FAILED

    @pytest.mark.asyncio
    async def test_operation_timeout(self, transport: FakeTransport) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                operation=0.3, handshake=5.0, startup=5.0, shutdown=5.0,
                stream_idle=60.0,
            ),
        )
        await _connect_adapter(adapter, transport)
        discover_task = asyncio.create_task(adapter.discover_capabilities())
        await _wait_method(transport, "modelProvider/capabilities/read")
        # Não respondo: a operação expira em 0.3s
        with pytest.raises(AgentTimeoutError):
            await asyncio.wait_for(discover_task, 2)
        # A ligação permanece válida (o timeout é da operação, não da conexão)
        assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED

    @pytest.mark.asyncio
    async def test_timeout_error_does_not_leak_payload(
        self, transport: FakeTransport
    ) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                operation=0.3, handshake=5.0, startup=5.0, shutdown=5.0,
                stream_idle=60.0,
            ),
        )
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)
        session = await _create_session_only(adapter, transport)
        secret = "SUPERSECRET-token-123"
        message = AgentMessage(
            uuid4(), session.session_id, AgentMessageRole.USER, secret
        )
        send_task = asyncio.create_task(adapter.send_message(message))
        await _wait_method(transport, "turn/start")  # requisição em voo
        with pytest.raises(AgentTimeoutError) as excinfo:
            await asyncio.wait_for(send_task, 2)
        error = str(excinfo.value)
        # O payload sensível não deve vazar para a mensagem de erro sanitizada.
        assert secret not in error
        assert len(error) < 500  # erro claro, sem dump de payload bruto

    @pytest.mark.asyncio
    async def test_shutdown_timeout(self, transport: FakeTransport) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                shutdown=0.3, startup=5.0, handshake=5.0, operation=5.0,
                stream_idle=60.0,
            ),
        )
        await _connect_adapter(adapter, transport)
        # Substitui o cliente por um que hangia no stop, para exercitar
        # o orçamento de shutdown (sem vazar o loop de leitura real).
        await adapter._client.stop()  # type: ignore[union-attr]
        adapter._client = _HangingClient()  # type: ignore[assignment]
        with pytest.raises(AgentTimeoutError):
            await asyncio.wait_for(adapter.disconnect(), 2)
        assert adapter.lifecycle_state is AdapterLifecycleState.FAILED

    @pytest.mark.asyncio
    async def test_stream_idle_timeout(self, transport: FakeTransport) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                stream_idle=0.3, handshake=5.0, startup=5.0, operation=5.0,
                shutdown=5.0,
            ),
        )
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)
        session = await _create_session_only(adapter, transport)
        # Nenhum evento chega: o stream deve expirar por inatividade.
        stream_task = asyncio.create_task(
            anext(adapter.stream_events(session.session_id))
        )
        with pytest.raises(AgentTimeoutError):
            await asyncio.wait_for(stream_task, 2)


class TestCodexAdapterConcurrencyCleanup:
    """R4: cancelamento/desconexão com operações em andamento, sem órfãos."""

    @pytest.mark.asyncio
    async def test_cancel_inflight_operation_no_orphans(
        self, transport: FakeTransport
    ) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                operation=5.0, handshake=5.0, startup=5.0, shutdown=5.0,
                stream_idle=60.0,
            ),
        )
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)
        session = await _create_session_only(adapter, transport)
        baseline = set(asyncio.all_tasks())

        message = AgentMessage(
            uuid4(), session.session_id, AgentMessageRole.USER, "hello"
        )
        send_task = asyncio.create_task(adapter.send_message(message))
        await _wait_method(transport, "turn/start")  # em voo, sem resposta
        send_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await send_task
        await asyncio.sleep(0.1)

        assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED
        leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
        assert not leaked, f"tarefas órfãs após cancelamento: {leaked!r}"

        # Ainda operacional: uma descoberta subsequente funciona.
        discover_task = asyncio.create_task(adapter.discover_capabilities())
        caps_msg = await _wait_method(transport, "modelProvider/capabilities/read")
        transport.feed_line(
            json.dumps({"jsonrpc": "2.0", "id": caps_msg["id"], "result": {}})
        )
        caps = await asyncio.wait_for(discover_task, 2)
        assert caps is not None

    @pytest.mark.asyncio
    async def test_disconnect_drains_concurrent_operations(
        self, transport: FakeTransport
    ) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                operation=0.5, handshake=5.0, startup=5.0, shutdown=5.0,
                stream_idle=60.0,
            ),
        )
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)
        session = await _create_session_only(adapter, transport)
        baseline = set(asyncio.all_tasks())

        message = AgentMessage(
            uuid4(), session.session_id, AgentMessageRole.USER, "hello"
        )
        s1 = asyncio.create_task(adapter.send_message(message))
        s2 = asyncio.create_task(adapter.send_message(message))
        await asyncio.sleep(0.1)  # ambas em voo (turn/start sem resposta)
        disconnect_task = asyncio.create_task(adapter.disconnect())

        results = await asyncio.wait_for(
            asyncio.gather(s1, s2, disconnect_task, return_exceptions=True), 3
        )
        assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED
        # Operações em voo terminaram (por timeout) e a desconexão drenou-as.
        assert sum(isinstance(r, BaseException) for r in results[:2]) == 2
        leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
        assert not leaked, f"tarefas órfãs após desconexão: {leaked!r}"

    @pytest.mark.asyncio
    async def test_cancel_stream_no_orphans(self, transport: FakeTransport) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                operation=5.0, handshake=5.0, startup=5.0, shutdown=5.0,
                stream_idle=30.0,  # stream aberto o suficiente para cancelar
            ),
        )
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)
        session = await _create_session_only(adapter, transport)
        baseline = set(asyncio.all_tasks())

        stream = adapter.stream_events(session.session_id)
        stream_task = asyncio.create_task(anext(stream))
        await asyncio.sleep(0.2)  # stream ativo (aguardando eventos)
        stream_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await stream_task
        await stream.aclose()  # garante o finally/unregister de handlers
        await asyncio.sleep(0.1)

        assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED
        leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
        assert not leaked, f"tarefas órfãs após cancelar stream: {leaked!r}"


class TestCodexAdapterApprovalCleanup:
    """R4: aprovação com timeout/desconexão, sem futuros órfãos."""

    @pytest.mark.asyncio
    async def test_respond_approval_without_pending_raises(
        self, adapter: CodexAdapter, transport: FakeTransport
    ) -> None:
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)
        approval = ApprovalResponse(uuid4(), ApprovalDecision.APPROVED)
        with pytest.raises(AgentSessionError):
            await adapter.respond_approval(approval)

    @pytest.mark.asyncio
    async def test_disconnect_cancels_pending_approval_no_orphans(
        self, transport: FakeTransport
    ) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                operation=5.0, handshake=5.0, startup=5.0, shutdown=5.0,
                stream_idle=60.0,
            ),
        )
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)
        baseline = set(asyncio.all_tasks())

        approval_id = uuid4()
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": str(approval_id),
                    "method": "item/commandExecution/requestApproval",
                    "params": {},
                }
            )
        )
        await _wait_for_approval(adapter, str(approval_id))
        future = adapter._approval_futures.get(str(approval_id))
        assert future is not None and not future.done()

        await adapter.disconnect()
        assert adapter.lifecycle_state is AdapterLifecycleState.DISCONNECTED
        assert future.cancelled()
        leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
        assert not leaked, f"tarefas órfãs após desconexão com aprovação: {leaked!r}"

    @pytest.mark.asyncio
    async def test_approval_timeout_cleans_pending(
        self, transport: FakeTransport
    ) -> None:
        adapter = CodexAdapter(
            transport,
            timeouts=CodexTimeouts(
                operation=0.3, handshake=5.0, startup=5.0, shutdown=5.0,
                stream_idle=60.0,
            ),
        )
        await _connect_adapter(adapter, transport)
        await _discover_capabilities(adapter, transport)
        baseline = set(asyncio.all_tasks())

        approval_id = uuid4()
        transport.feed_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": str(approval_id),
                    "method": "item/commandExecution/requestApproval",
                    "params": {},
                }
            )
        )
        await _wait_for_approval(adapter, str(approval_id))
        # Não responde: o handler expira e limpa o future pendente.
        await asyncio.sleep(0.8)
        assert str(approval_id) not in adapter._approval_futures
        assert adapter.lifecycle_state is AdapterLifecycleState.CONNECTED
        leaked = set(asyncio.all_tasks()) - baseline - {asyncio.current_task()}
        assert not leaked, f"tarefas órfãs após timeout de aprovação: {leaked!r}"
