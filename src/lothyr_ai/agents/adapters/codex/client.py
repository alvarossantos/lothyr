from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class JSONRPCRequest:
    """Requisição JSON-RPC 2.0."""

    method: str
    params: dict[str, Any] | None = None
    request_id: str | None = None
    notification: bool = False

    def to_dict(self) -> dict[str, Any]:
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": self.method}
        if self.params is not None:
            message["params"] = self.params
        if not self.notification and self.request_id is not None:
            message["id"] = self.request_id
        return message


@dataclass(slots=True)
class JSONRPCResponse:
    """Resposta JSON-RPC 2.0."""

    request_id: str | int
    result: Any | None = None
    error: dict[str, Any] | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JSONRPCResponse:
        return cls(
            request_id=data.get("id"),
            result=data.get("result"),
            error=data.get("error"),
        )

    @property
    def is_error(self) -> bool:
        return self.error is not None


@dataclass(slots=True)
class JSONRPCNotification:
    """Notificação JSON-RPC 2.0 (sem resposta esperada)."""

    method: str
    params: dict[str, Any] | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JSONRPCNotification:
        return cls(
            method=data.get("method", ""),
            params=data.get("params"),
        )


@dataclass(slots=True)
class PendingRequest:
    """Requisição pendente aguardando resposta."""

    request_id: str
    future: asyncio.Future[JSONRPCResponse]
    created_at: float


@dataclass(slots=True)
class JSONRPCServerRequest:
    """Requisição JSON-RPC 2.0 recebida de um servidor (Server Request)."""

    method: str
    params: dict[str, Any] | None = None
    request_id: str | None = None
    original_id: Any = None


class JSONRPCClient:
    """Cliente JSON-RPC 2.0 sobre um objeto de transporte gerenciado.

    Fornece comunicação bidirecional sobre o ``Transport`` do
    ``AgentManager``:

    - Envio de requisições com IDs correlacionadas e espera por respostas.
    - Notificações unidirecionais (sem resposta esperada).
    - Requisições concorrentes com correlação por ID.
    - Timeouts e cancelamento de operações pendentes.
    - Tratamento de erros do protocolo JSON-RPC.
    - Tratamento de EOF e encerramento inesperado do transporte.

    O cliente não encerra o subprocesso: essa autoridade pertence
    exclusivamente ao ``AgentManager``.
    """

    def __init__(
        self,
        transport: Any,
        *,
        request_timeout: float = 30.0,
    ) -> None:
        self._transport = transport
        self._request_timeout = request_timeout
        self._pending: dict[str, PendingRequest] = {}
        self._lock = asyncio.Lock()
        self._notification_handlers: dict[str, list[Callable[[JSONRPCNotification], Coroutine[None, None, None]]]] = {}
        self._request_handlers: dict[str, list[Callable[[JSONRPCServerRequest], Coroutine[None, None, None]]]] = {}
        self._inflight_server_requests: set[Any] = set()
        self._read_task: asyncio.Task[None] | None = None
        self._server_request_tasks: set[asyncio.Task[None]] = set()
        self._started = False

    @property
    def is_started(self) -> bool:
        """Retorna True se o cliente foi iniciado."""
        return self._started

    @property
    def pending_count(self) -> int:
        """Retorna o número de requisições pendentes."""
        return len(self._pending)

    async def start(self) -> None:
        """Inicia o loop de leitura de mensagens do transporte."""
        if self._started:
            return
        self._started = True
        self._read_task = asyncio.create_task(self._read_loop())

    async def stop(self) -> None:
        """Para o loop de leitura e cancela requisições e handlers pendentes."""
        if not self._started:
            return
        self._started = False

        if self._read_task is not None:
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass
            self._read_task = None

        # Cancela tasks de Server Requests em andamento
        async with self._lock:
            server_tasks = list(self._server_request_tasks)
            self._server_request_tasks.clear()
        for task in server_tasks:
            task.cancel()
        if server_tasks:
            await asyncio.gather(*server_tasks, return_exceptions=True)

        # Cancela todas as requisições pendentes
        async with self._lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for pending_req in pending:
            if not pending_req.future.done():
                pending_req.future.set_exception(
                    asyncio.CancelledError("JSON-RPC client stopped")
                )

    async def send_request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> JSONRPCResponse:
        """Envia uma requisição JSON-RPC e aguarda a resposta.

        Args:
            method: Nome do método remoto.
            params: Parâmetros da requisição (opcional).
            timeout: Timeout em segundos (usa o padrão se não informado).

        Returns:
            Resposta JSON-RPC.

        Raises:
            asyncio.TimeoutError: Se a resposta não chegar no tempo esperado.
            ConnectionError: Se o transporte estiver fechado.
        """
        if not self._started:
            raise ConnectionError("JSON-RPC client not started")

        request_id = str(uuid.uuid4())
        request = JSONRPCRequest(method=method, params=params, request_id=request_id)
        loop = asyncio.get_running_loop()
        future: asyncio.Future[JSONRPCResponse] = loop.create_future()

        pending_req = PendingRequest(
            request_id=request_id,
            future=future,
            created_at=loop.time(),
        )

        async with self._lock:
            self._pending[request_id] = pending_req

        # Envia a requisição
        message = request.to_dict()
        line = (json.dumps(message) + "\n").encode("utf-8")
        await self._transport.write(line)

        # Aguarda a resposta
        timeout_value = timeout if timeout is not None else self._request_timeout
        try:
            response = await asyncio.wait_for(future, timeout=timeout_value)
        except TimeoutError:
            async with self._lock:
                self._pending.pop(request_id, None)
            raise
        except asyncio.CancelledError:
            async with self._lock:
                self._pending.pop(request_id, None)
            raise

        return response

    async def send_notification(
        self,
        method: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        """Envia uma notificação JSON-RPC (sem resposta esperada).

        Args:
            method: Nome do método remoto.
            params: Parâmetros da notificação (opcional).
        """
        if not self._started:
            raise ConnectionError("JSON-RPC client not started")

        request = JSONRPCRequest(
            method=method, params=params, notification=True
        )
        message = request.to_dict()
        line = (json.dumps(message) + "\n").encode("utf-8")
        await self._transport.write(line)

    def register_notification_handler(
        self,
        method: str,
        handler: Callable[[JSONRPCNotification], Coroutine[None, None, None]],
    ) -> None:
        """Registra um handler para notificações de um método específico."""
        if method not in self._notification_handlers:
            self._notification_handlers[method] = []
        self._notification_handlers[method].append(handler)

    def unregister_notification_handler(
        self,
        method: str,
        handler: Callable[[JSONRPCNotification], Coroutine[None, None, None]],
    ) -> None:
        """Remove um handler específico de notificação (ou todos do método)."""
        handlers = self._notification_handlers.get(method)
        if not handlers:
            return
        try:
            handlers.remove(handler)
        except ValueError:
            pass
        if not handlers:
            self._notification_handlers.pop(method, None)

    def register_request_handler(
        self,
        method: str,
        handler: Callable[[JSONRPCServerRequest], Coroutine[None, None, None]],
    ) -> None:
        """Registra um handler para Server Requests do servidor.

        O handler recebe um ``JSONRPCServerRequest`` com o ``method``,
        ``params`` e ``request_id`` originais, e deve retornar o valor
        de ``result`` a ser enviado como resposta. Levantar uma exceção
        resulta em resposta JSON-RPC ``error``.
        """
        if method not in self._request_handlers:
            self._request_handlers[method] = []
        self._request_handlers[method].append(handler)

    def unregister_request_handler(
        self,
        method: str,
    ) -> None:
        """Remove todos os handlers registrados para um método de Server Request."""
        self._request_handlers.pop(method, None)

    async def _read_loop(self) -> None:
        """Loop principal de leitura de mensagens do transporte."""
        while self._started:
            try:
                result = await self._transport.read()
            except (ConnectionError, BrokenPipeError, OSError):
                break

            if result.closed:
                break

            if result.eof:
                break

            if result.data is None:
                continue

            line = result.data
            if not line.strip():
                continue

            try:
                message = json.loads(line.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                logger.warning("Failed to parse JSON-RPC message: %r", line)
                continue

            await self._handle_message(message)

        # Transporte fechado: cancela requisições pendentes e tasks de Server Request
        async with self._lock:
            pending = list(self._pending.values())
            self._pending.clear()
            server_tasks = list(self._server_request_tasks)
            self._server_request_tasks.clear()
        for pending_req in pending:
            if not pending_req.future.done():
                pending_req.future.set_exception(
                    ConnectionError("Transport closed while request pending")
                )
        for task in server_tasks:
            task.cancel()
        if server_tasks:
            await asyncio.gather(*server_tasks, return_exceptions=True)

        self._started = False

    async def _handle_message(self, message: dict[str, Any]) -> None:
        """Trata uma mensagem JSON-RPC recebida.

        Distingue três categorias:

        - **Response**: tem ``id`` e corresponde a uma requisição pendente
          enviada pelo cliente. Resolve o Future correspondente.
        - **Notification**: não tem ``id``. Despacha para handlers de
          notificação por método exato.
        - **Server Request**: tem ``id`` mas não corresponde a nenhuma
          requisição pendente. Despacha para handlers de Server Request
          e responde ao servidor usando o mesmo ``id``.
        """
        jsonrpc = message.get("jsonrpc")
        if jsonrpc is not None and jsonrpc != "2.0":
            logger.warning("Message with unsupported jsonrpc=%r: %r", jsonrpc, message)
            return
        if jsonrpc is None:
            logger.debug("Message omitted jsonrpc field; treating as 2.0: %r", message)

        method = message.get("method")
        request_id = message.get("id")

        has_method = isinstance(method, str) and method != ""
        has_id = request_id is not None

        if has_method and has_id:
            # Server Request: method + id
            server_req = JSONRPCServerRequest(
                method=method,
                params=message.get("params"),
                request_id=str(request_id),
                original_id=request_id,
            )
            await self._handle_server_request(server_req)
        elif has_method and not has_id:
            # Notification: method sem id
            notification = JSONRPCNotification.from_dict(message)
            await self._dispatch_notification(notification)
        elif has_id and not has_method:
            # Response: id sem method (com result ou error)
            response = JSONRPCResponse.from_dict(message)
            async with self._lock:
                pending_req = self._pending.get(request_id)

            if pending_req is not None:
                async with self._lock:
                    self._pending.pop(request_id, None)

                if not pending_req.future.done():
                    if response.is_error:
                        pending_req.future.set_exception(
                            JSONRPCError(
                                response.error.get("code", -32603),
                                response.error.get("message", "Unknown error"),
                                response.error.get("data"),
                            )
                        )
                    else:
                        pending_req.future.set_result(response)
            else:
                # Response desconhecida/atrasada: ignorar e nunca responder
                logger.debug(
                    "Ignoring unknown/delayed Response id=%r", request_id
                )
        else:
            # Mensagem malformada: não derrubar o loop
            logger.warning("Malformed JSON-RPC message: %r", message)

    async def _handle_server_request(
        self,
        request: JSONRPCServerRequest,
    ) -> None:
        """Despacha uma Server Request para handlers e responde ao servidor.

        Impede respostas duplicadas para o mesmo id em voo, usando o
        ``original_id`` (tipo preservado) como chave. A chave é removida
        do conjunto ``_inflight_server_requests`` ao final do processamento,
        evitando crescimento ilimitado e permitindo reuso legítimo do id
        após a conclusão.
        """
        if request.original_id is None:
            logger.warning("Server Request without id, cannot respond")
            return

        key = request.original_id
        async with self._lock:
            if key in self._inflight_server_requests:
                logger.warning(
                    "Duplicate Server Request id %r, ignoring", key
                )
                return
            self._inflight_server_requests.add(key)

        handlers = self._request_handlers.get(request.method, [])
        if not handlers:
            # Método sem handler: responder com erro apropriado (isolado)
            await self._safe_respond(
                key,
                error={
                    "code": -32601,
                    "message": f"Method not found: {request.method}",
                },
            )
            async with self._lock:
                self._inflight_server_requests.discard(key)
            return

        # Executa handlers em task separada para não bloquear o leitor
        task = asyncio.create_task(
            self._execute_server_request(request, key, handlers)
        )
        async with self._lock:
            self._server_request_tasks.add(task)
        task.add_done_callback(self._on_server_request_task_done)

    async def _execute_server_request(
        self,
        request: JSONRPCServerRequest,
        key: Any,
        handlers: list[Callable[[JSONRPCServerRequest], Coroutine[None, None, None]]],
    ) -> None:
        """Executa handlers e responde; remove a chave de inflight no finally."""
        try:
            results: list[Any] = []
            for handler in handlers:
                try:
                    result = await handler(request)
                    if result is not None:
                        results.append(result)
                except Exception as exc:  # noqa: BLE001 - handler pode lançar qualquer exceção
                    await self._safe_respond(
                        key,
                        error={
                            "code": -32603,
                            "message": f"Internal error: {exc}",
                        },
                    )
                    return

            if len(results) == 0:
                await self._safe_respond(key, result=None)
            elif len(results) == 1:
                await self._safe_respond(key, result=results[0])
            else:
                # Múltiplos handlers: usar o último
                await self._safe_respond(key, result=results[-1])
        finally:
            async with self._lock:
                self._inflight_server_requests.discard(key)

    def _on_server_request_task_done(self, task: asyncio.Task[None]) -> None:
        """Callback quando uma task de Server Request termina."""
        try:
            task.result()
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001 - task pode falhar por qualquer motivo
            logger.warning("Server Request task failed: %s", exc)
        self._server_request_tasks.discard(task)

    async def _safe_respond(
        self,
        key: Any,
        *,
        result: Any | None = None,
        error: dict[str, Any] | None = None,
    ) -> None:
        """Envia resposta isolando exceções de transporte/serialização."""
        try:
            await self._respond_server_request(key, result=result, error=error)
        except Exception as exc:  # noqa: BLE001 - nunca derrubar o leitor
            logger.warning("Failed to respond to Server Request %r: %s", key, exc)

    async def _respond_server_request(
        self,
        request_id: Any,
        *,
        result: Any | None = None,
        error: dict[str, Any] | None = None,
    ) -> None:
        """Envia resposta JSON-RPC 2.0 para uma Server Request pelo Transport.

        Usa exatamente o ``original_id`` (tipo preservado) recebido do
        servidor. Exceções de transporte/serialização são capturadas para
        não derrubar o loop de leitura (o isolamento final é garantido
        por ``_safe_respond``).
        """
        if not self._started:
            return

        message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
        if error is not None:
            message["error"] = error
        else:
            message["result"] = result

        line = (json.dumps(message) + "\n").encode("utf-8")
        try:
            await self._transport.write(line)
        except (ConnectionError, BrokenPipeError, OSError):
            logger.debug(
                "Cannot respond to Server Request %r: transport closed",
                request_id,
            )

    async def _dispatch_notification(
        self, notification: JSONRPCNotification
    ) -> None:
        """Despacha uma notificação para os handlers registrados."""
        handlers = self._notification_handlers.get(notification.method, [])
        if not handlers:
            logger.debug("No handler for notification: %s", notification.method)
            return

        results = await asyncio.gather(
            *(handler(notification) for handler in handlers),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, Exception):
                logger.warning(
                    "Notification handler failed: %s", result
                )


class JSONRPCError(Exception):
    """Erro retornado por uma requisição JSON-RPC."""

    def __init__(
        self,
        code: int,
        message: str,
        data: Any | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.data = data
        super().__init__(f"JSON-RPC error {code}: {message}")
