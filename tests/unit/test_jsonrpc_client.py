from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

import pytest

from lothyr_ai.agents.adapters.codex.client import (
    JSONRPCClient,
    JSONRPCError,
    JSONRPCNotification,
    JSONRPCServerRequest,
)


class FakeTransport:
    """Transporte falso para testar o cliente JSON-RPC isoladamente."""

    def __init__(self) -> None:
        self._read_queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._written_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._closed = False
        self._eof = False

    def write(self, data: bytes) -> Coroutine[None, None, None]:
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
            # Simula um objeto com atributos closed, eof, data
            return _ReadResult(data=None, closed=True, eof=False)
        if result == b"":
            # EOF
            return _ReadResult(data=None, closed=False, eof=True)
        return _ReadResult(data=result, closed=False, eof=False)

    def is_running(self) -> bool:
        return not self._closed

    async def close(self) -> None:
        self._closed = True
        await self._read_queue.put(None)

    def feed_line(self, line: str) -> None:
        """Insere uma linha JSON para ser lida pelo cliente."""
        self._read_queue.put_nowait(line.encode("utf-8") + b"\n")

    def feed_eof(self) -> None:
        self._eof = True
        self._read_queue.put_nowait(b"")


class _ReadResult:
    def __init__(self, data: bytes | None, closed: bool, eof: bool) -> None:
        self.data = data
        self.closed = closed
        self.eof = eof


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport()


@pytest.fixture
async def client(transport: FakeTransport) -> JSONRPCClient:
    c = JSONRPCClient(transport, request_timeout=5.0)
    await c.start()
    yield c
    await c.stop()


class TestJSONRPCClientLifecycle:
    """Testes de ciclo de vida do cliente JSON-RPC."""

    def test_is_started_false_before_start(self, transport: FakeTransport) -> None:
        c = JSONRPCClient(transport)
        assert c.is_started is False

    @pytest.mark.asyncio
    async def test_start_and_stop(self, client: JSONRPCClient) -> None:
        assert client.is_started is True
        assert client.pending_count == 0

    @pytest.mark.asyncio
    async def test_stop_is_idempotent(self, client: JSONRPCClient) -> None:
        await c_stop(client)
        await c_stop(client)


async def c_stop(client: JSONRPCClient) -> None:
    await client.stop()


class TestJSONRPCClientRequestResponse:
    """Testes de requisição/resposta do cliente JSON-RPC."""

    @pytest.mark.asyncio
    async def test_send_request_receives_response(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        # Inicia uma requisição em background
        req_task = asyncio.create_task(
            client.send_request("initialize", {"clientInfo": {}})
        )

        # Lê a requisição escrita pelo cliente
        written = await transport.wait_for_write()
        import json
        message = json.loads(written.decode("utf-8"))
        assert message["jsonrpc"] == "2.0"
        assert message["method"] == "initialize"
        assert "id" in message

        # Responde à requisição
        req_id = message["id"]
        response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"capabilities": {}},
        }
        transport.feed_line(json.dumps(response))

        result = await req_task
        assert result.is_error is False
        assert result.result == {"capabilities": {}}

    @pytest.mark.asyncio
    async def test_send_request_receives_error(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        req_task = asyncio.create_task(
            client.send_request("turn/start", {"threadId": "abc"})
        )

        written = await transport.wait_for_write()
        import json
        message = json.loads(written.decode("utf-8"))
        req_id = message["id"]

        error_response = {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32600, "message": "Invalid Request"},
        }
        transport.feed_line(json.dumps(error_response))

        with pytest.raises(JSONRPCError) as raised:
            await req_task
        assert raised.value.code == -32600
        assert raised.value.message == "Invalid Request"

    @pytest.mark.asyncio
    async def test_concurrent_requests(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        # Inicia múltiplas requisições concorrentes
        tasks = [
            asyncio.create_task(client.send_request(f"method/{i}", {"idx": i}))
            for i in range(5)
        ]

        # Lê todas as requisições escritas
        request_ids = []
        for _ in range(5):
            written = await transport.wait_for_write()
            message = json.loads(written.decode("utf-8"))
            request_ids.append(message["id"])
            assert message["method"] == f"method/{message['params']['idx']}"

        # Responde cada requisição na ordem inversa
        for req_id in reversed(request_ids):
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"echo": req_id},
            }
            transport.feed_line(json.dumps(response))

        results = await asyncio.gather(*tasks)
        assert len(results) == 5
        for i, result in enumerate(results):
            assert result.is_error is False
            assert result.result["echo"] == request_ids[i]

    @pytest.mark.asyncio
    async def test_request_timeout(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        req_task = asyncio.create_task(
            client.send_request("slow/method", {}, timeout=0.5)
        )

        # Não responde: deixa timeout ocorrer
        with pytest.raises(TimeoutError):
            await req_task

        # Requisição deve ter sido removida dos pendentes
        assert client.pending_count == 0

    @pytest.mark.asyncio
    async def test_send_request_before_start_raises(
        self, transport: FakeTransport
    ) -> None:
        c = JSONRPCClient(transport)
        with pytest.raises(ConnectionError):
            await c.send_request("method", {})


class TestJSONRPCClientNotification:
    """Testes de notificações do cliente JSON-RPC."""

    @pytest.mark.asyncio
    async def test_send_notification(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        await client.send_notification("initialized", {"capabilities": {}})

        written = await transport.wait_for_write()
        import json
        message = json.loads(written.decode("utf-8"))
        assert message["jsonrpc"] == "2.0"
        assert message["method"] == "initialized"
        assert "id" not in message  # notificações não têm id
        assert message["params"] == {"capabilities": {}}

    @pytest.mark.asyncio
    async def test_receive_notification_dispatched_to_handler(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        received: list[JSONRPCNotification] = []

        async def handler(n: JSONRPCNotification) -> None:
            received.append(n)

        client.register_notification_handler("thread/started", handler)

        notification = {
            "jsonrpc": "2.0",
            "method": "thread/started",
            "params": {"threadId": "abc"},
        }
        transport.feed_line(json.dumps(notification))

        # Aguarda o dispatch
        await asyncio.sleep(0.1)

        assert len(received) == 1
        assert received[0].method == "thread/started"
        assert received[0].params == {"threadId": "abc"}

    @pytest.mark.asyncio
    async def test_notification_without_handler_is_ignored(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        notification = {
            "jsonrpc": "2.0",
            "method": "unknown/method",
            "params": {},
        }
        transport.feed_line(json.dumps(notification))

        # Não deve lançar exceção
        await asyncio.sleep(0.1)

    @pytest.mark.asyncio
    async def test_multiple_handlers_for_same_method(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        calls: list[str] = []

        async def handler1(n: JSONRPCNotification) -> None:
            calls.append("handler1")

        async def handler2(n: JSONRPCNotification) -> None:
            calls.append("handler2")

        client.register_notification_handler("thread/event", handler1)
        client.register_notification_handler("thread/event", handler2)

        notification = {
            "jsonrpc": "2.0",
            "method": "thread/event",
            "params": {},
        }
        transport.feed_line(json.dumps(notification))

        await asyncio.sleep(0.1)

        assert calls == ["handler1", "handler2"]


class TestJSONRPCClientTransportClosed:
    """Testes de fechamento do transporte."""

    @pytest.mark.asyncio
    async def test_transport_closed_cancels_pending_requests(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        req_task = asyncio.create_task(
            client.send_request("slow/method", {})
        )

        # Fecha o transporte enquanto a requisição está pendente
        await transport.close()

        with pytest.raises(ConnectionError):
            await req_task

        assert client.pending_count == 0

    @pytest.mark.asyncio
    async def test_transport_eof_cancels_pending_requests(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        req_task = asyncio.create_task(
            client.send_request("slow/method", {})
        )

        # Envia EOF
        transport.feed_eof()

        with pytest.raises(ConnectionError):
            await req_task

        assert client.pending_count == 0

    @pytest.mark.asyncio
    async def test_send_request_after_close_raises(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        await transport.close()
        await client.stop()

        with pytest.raises(ConnectionError):
            await client.send_request("method", {})


class TestJSONRPCClientServerRequests:
    """Testes de Server Requests (requisições iniciadas pelo servidor)."""

    @pytest.mark.asyncio
    async def test_server_request_success_response(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        received: list[JSONRPCServerRequest] = []

        async def handler(req: JSONRPCServerRequest) -> dict:
            received.append(req)
            return {"approved": True}

        client.register_request_handler("item/commandExecution/requestApproval", handler)

        # Servidor envia uma requisição de aprovação
        transport.feed_line(json.dumps({
            "jsonrpc": "2.0",
            "id": "srv_req_123",
            "method": "item/commandExecution/requestApproval",
            "params": {"command": "ls -la"},
        }))

        # Aguarda resposta
        await asyncio.sleep(0.2)

        # Verifica que handler foi chamado com os dados corretos
        assert len(received) == 1
        assert received[0].method == "item/commandExecution/requestApproval"
        assert received[0].request_id == "srv_req_123"
        assert received[0].params == {"command": "ls -la"}

        # Verifica que a resposta foi enviada de volta com o mesmo ID
        response = json.loads((await transport.wait_for_write(timeout=2.0)).decode("utf-8"))
        assert response["jsonrpc"] == "2.0"
        assert response["id"] == "srv_req_123"
        assert response["result"] == {"approved": True}

    @pytest.mark.asyncio
    async def test_server_request_handler_error(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        async def handler(req: JSONRPCServerRequest) -> dict:
            raise RuntimeError("Handler failed")

        client.register_request_handler("item/commandExecution/requestApproval", handler)

        transport.feed_line(json.dumps({
            "jsonrpc": "2.0",
            "id": "srv_req_456",
            "method": "item/commandExecution/requestApproval",
            "params": {},
        }))

        await asyncio.sleep(0.2)

        response = json.loads((await transport.wait_for_write(timeout=2.0)).decode("utf-8"))
        assert response["id"] == "srv_req_456"
        assert "error" in response
        assert response["error"]["code"] == -32603
        assert "Internal error" in response["error"]["message"]

    @pytest.mark.asyncio
    async def test_server_request_without_handler(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        transport.feed_line(json.dumps({
            "jsonrpc": "2.0",
            "id": "srv_req_789",
            "method": "unknown/method",
            "params": {},
        }))

        await asyncio.sleep(0.2)

        response = json.loads((await transport.wait_for_write(timeout=2.0)).decode("utf-8"))
        assert response["id"] == "srv_req_789"
        assert "error" in response
        assert response["error"]["code"] == -32601
        assert "Method not found" in response["error"]["message"]

    @pytest.mark.asyncio
    async def test_server_request_preserves_original_id(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        async def handler(req: JSONRPCServerRequest) -> dict:
            return {"ok": True}

        client.register_request_handler("test/method", handler)

        transport.feed_line(json.dumps({
            "jsonrpc": "2.0",
            "id": 42,
            "method": "test/method",
            "params": {"key": "value"},
        }))

        await asyncio.sleep(0.2)

        response = json.loads((await transport.wait_for_write(timeout=2.0)).decode("utf-8"))
        # ID numérico deve ser preservado
        assert response["id"] == 42

    @pytest.mark.asyncio
    async def test_server_request_no_duplicate_response(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        call_count = 0

        async def handler(req: JSONRPCServerRequest) -> dict:
            nonlocal call_count
            call_count += 1
            return {"ok": True}

        client.register_request_handler("test/method", handler)

        # Envia a mesma requisição duas vezes (deve responder só uma vez)
        req = json.dumps({
            "jsonrpc": "2.0",
            "id": "dup_req",
            "method": "test/method",
            "params": {},
        })
        transport.feed_line(req)
        transport.feed_line(req)

        await asyncio.sleep(0.3)

        # Deve haver apenas uma resposta
        responses = []
        while not transport._written_queue.empty():
            responses.append(json.loads((await transport.wait_for_write(timeout=0.5)).decode("utf-8")))

        assert len(responses) == 1
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_server_request_does_not_block_reader(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        notifications_received: list[str] = []

        async def notif_handler(n: JSONRPCNotification) -> None:
            notifications_received.append(n.method)

        async def slow_handler(req: JSONRPCServerRequest) -> dict:
            await asyncio.sleep(0.5)
            return {"ok": True}

        # Registra handlers ANTES de enviar mensagens
        client.register_notification_handler("thread/started", notif_handler)
        client.register_request_handler("slow/method", slow_handler)

        # Envia Server Request
        transport.feed_line(json.dumps({
            "jsonrpc": "2.0",
            "id": "slow_req",
            "method": "slow/method",
            "params": {},
        }))

        # Envia notificação enquanto handler está rodando (não deve bloquear)
        transport.feed_line(json.dumps({
            "jsonrpc": "2.0",
            "method": "thread/started",
            "params": {"threadId": "abc"},
        }))

        # Aguarda tempo suficiente para o handler lento terminar
        await asyncio.sleep(0.7)

        # A notificação deve ter sido processada mesmo com handler lento
        assert "thread/started" in notifications_received

    @pytest.mark.asyncio
    async def test_server_request_without_handler_method_not_found(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        transport.feed_line(json.dumps({
            "jsonrpc": "2.0",
            "id": "no_handler",
            "method": "unknown/operation",
            "params": {},
        }))

        await asyncio.sleep(0.2)

        response = json.loads((await transport.wait_for_write(timeout=2.0)).decode("utf-8"))
        assert response["id"] == "no_handler"
        assert "error" in response
        assert response["error"]["code"] == -32601


class _RaisingWriteTransport:
    """Transporte que levanta exceção genérica ao escrever."""

    def __init__(self) -> None:
        self._read_queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._closed = False

    def write(self, data: bytes) -> Any:
        async def _w() -> None:
            raise RuntimeError("write boom")

        return _w()

    async def read(self) -> Any:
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
        self._read_queue.put_nowait(line.encode("utf-8") + b"\n")

    def feed_eof(self) -> None:
        self._read_queue.put_nowait(b"")


class TestJSONRPCClientServerRequestAuditFixes:
    """Testes da correção pontual da R1 (classificação, IDs, ciclo de vida)."""

    @pytest.mark.asyncio
    async def test_unknown_delayed_response_not_answered(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        handled: list[JSONRPCServerRequest] = []

        async def handler(req: JSONRPCServerRequest) -> dict:
            handled.append(req)
            return {"ok": True}

        client.register_request_handler("item/commandExecution/requestApproval", handler)

        # Response desconhecida/atrasada: id fora de _pending, sem method, com result
        transport.feed_line(json.dumps({
            "jsonrpc": "2.0",
            "id": "ghost_resp_1",
            "result": {"whatever": 1},
        }))
        await asyncio.sleep(0.3)

        # Não deve haver resposta enviada para essa Response
        assert transport._written_queue.empty()
        # E o handler de Server Request não deve ter sido chamado
        assert handled == []

    @pytest.mark.asyncio
    async def test_server_request_id_type_no_collision(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        received_ids: list[Any] = []

        async def handler(req: JSONRPCServerRequest) -> dict:
            received_ids.append(req.original_id)
            return {"ok": True}

        client.register_request_handler("test/method", handler)

        # id int 1 e id str "1" devem ser tratados como requisições distintas
        transport.feed_line(json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "test/method", "params": {}
        }))
        transport.feed_line(json.dumps({
            "jsonrpc": "2.0", "id": "1", "method": "test/method", "params": {}
        }))
        await asyncio.sleep(0.3)

        assert received_ids == [1, "1"]

        responses = []
        while not transport._written_queue.empty():
            responses.append(json.loads((await transport.wait_for_write(timeout=0.5)).decode("utf-8")))
        ids = [r["id"] for r in responses]
        assert 1 in ids and "1" in ids
        assert len(ids) == 2

    @pytest.mark.asyncio
    async def test_server_request_id_reuse_after_completion(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        call_count = 0

        async def handler(req: JSONRPCServerRequest) -> dict:
            nonlocal call_count
            call_count += 1
            return {"n": call_count}

        client.register_request_handler("test/method", handler)

        # Reutiliza IDs após conclusão (deve funcionar, sem crescer estrutura)
        for i in range(3):
            transport.feed_line(json.dumps({
                "jsonrpc": "2.0",
                "id": f"reuse_{i}",
                "method": "test/method",
                "params": {},
            }))
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.3)

        assert call_count == 3
        # Só IDs em voo devem existir; após conclusão, estrutura vazia
        assert len(client._inflight_server_requests) == 0

    @pytest.mark.asyncio
    async def test_eof_cancels_inflight_server_requests(
        self, client: JSONRPCClient, transport: FakeTransport
    ) -> None:
        import json

        started = asyncio.Event()
        finished = asyncio.Event()

        async def handler(req: JSONRPCServerRequest) -> dict:
            started.set()
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                finished.set()
                raise
            return {"ok": True}

        client.register_request_handler("slow/method", handler)

        transport.feed_line(json.dumps({
            "jsonrpc": "2.0", "id": "slow1", "method": "slow/method", "params": {}
        }))
        await started.wait()

        # EOF inesperado deve cancelar tasks de Server Request
        transport.feed_eof()
        await asyncio.sleep(0.3)

        assert finished.is_set()
        assert len(client._server_request_tasks) == 0

    @pytest.mark.asyncio
    async def test_no_handler_write_exception_does_not_kill_loop(self) -> None:
        import json

        transport = _RaisingWriteTransport()
        client = JSONRPCClient(transport, request_timeout=2.0)
        await client.start()
        try:
            # Server Request sem handler: write levanta RuntimeError
            transport.feed_line(json.dumps({
                "jsonrpc": "2.0", "id": "x1", "method": "unknown/m", "params": {}
            }))
            await asyncio.sleep(0.3)

            # Notificação depois deve ser processada -> leitor ainda vivo
            notifications: list[str] = []

            async def notif_handler(n: JSONRPCNotification) -> None:
                notifications.append(n.method)

            client.register_notification_handler("thread/started", notif_handler)
            transport.feed_line(json.dumps({
                "jsonrpc": "2.0", "method": "thread/started", "params": {}
            }))
            await asyncio.sleep(0.3)

            assert "thread/started" in notifications
        finally:
            await client.stop()
