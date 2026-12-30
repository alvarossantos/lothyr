from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from lothyr_ai.agents.adapters.codex.client import (
    JSONRPCClient,
    JSONRPCNotification,
    JSONRPCResponse,
    JSONRPCServerRequest,
)
from lothyr_ai.agents.base import AgentAdapter
from lothyr_ai.core.agent import (
    AgentCapabilities,
    AgentEvent,
    AgentEventCategory,
    AgentId,
    AgentMessage,
    AgentMessageRole,
    AgentSession,
    AgentSessionStatus,
    ApprovalDecision,
    ApprovalResponse,
)
from lothyr_ai.core.errors import (
    AgentConnectionError,
    AgentProtocolError,
    AgentSessionError,
    AgentTimeoutError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CodexTimeouts:
    """Orçamentos de tempo por categoria (Decisão B), com defaults explícitos.

    - startup: orçamento total de inicialização/ligação (cria o cliente e
      completa o handshake).
    - handshake: timeout da requisição ``initialize``.
    - operation: timeout da resposta de operação JSON-RPC comum.
    - shutdown: orçamento de ``disconnect`` (parar o cliente e aguardar).
    - stream_idle: inatividade máxima do stream ativo (sem evento).

    Não há retry automático de operações com efeitos colaterais; um timeout
    produz :class:`AgentTimeoutError` sanitizado (sem payloads brutos).
    """

    startup: float = 10.0
    handshake: float = 10.0
    operation: float = 30.0
    shutdown: float = 10.0
    stream_idle: float = 60.0

# ServerRequest de aprovação do schema 0.180.0 (ServerRequest.json, oneOf).
_APPROVAL_SERVER_REQUEST_METHODS = (
    "item/commandExecution/requestApproval",
    "item/fileChange/requestApproval",
    "item/tool/requestUserInput",
    "mcpServer/elicitation/request",
    "item/permissions/requestApproval",
)


def _build_approval_response(
    method: str, decision: str
) -> dict[str, Any]:
    """Constrói a resposta de aprovação no formato do schema por método.

    - ``item/commandExecution/requestApproval`` e
      ``item/fileChange/requestApproval``: ``{"decision": <enum>}``.
    - ``item/permissions/requestApproval``: ``{"permissions": {...}}``
      (permissões concedidas vazias por padrão; o adapter só registra a
      decisão, sem detalhar grants — ver R3 para grants completos).
    - ``item/tool/requestUserInput``: ``{"answers": {}}``.
    - ``mcpServer/elicitation/request``: ``{"action": "decline"}``.
    """
    if method in (
        "item/commandExecution/requestApproval",
        "item/fileChange/requestApproval",
    ):
        return {"decision": decision}
    if method == "item/permissions/requestApproval":
        return {"permissions": {}, "scope": "turn"}
    if method == "item/tool/requestUserInput":
        return {"answers": {}}
    # mcpServer/elicitation/request e demais métodos desconhecidos.
    return {"action": "decline"}


def _map_event_category(native_event_type: str) -> AgentEventCategory:
    """Mapeia um tipo de evento nativo para uma categoria do LOTHYR.

    Os identificadores usam a notação com barras do schema 0.180.0
    (ex.: ``item/agentMessage/delta``).
    """
    mapping: dict[str, AgentEventCategory] = {
        "thread/started": AgentEventCategory.SESSION_CREATED,
        "thread/status/changed": AgentEventCategory.STATE_CHANGED,
        "thread/readState/changed": AgentEventCategory.STATE_CHANGED,
        "turn/started": AgentEventCategory.AGENT_STARTED,
        "turn/completed": AgentEventCategory.AGENT_STOPPED,
        "item/agentMessage/delta": AgentEventCategory.MESSAGE_RECEIVED,
        "item/agentMessage/completed": AgentEventCategory.MESSAGE_RECEIVED,
        "item/completed": AgentEventCategory.AGENT_STOPPED,
        "item/plan/delta": AgentEventCategory.EXECUTION_UPDATED,
        "item/commandExecution/outputDelta": AgentEventCategory.EXECUTION_UPDATED,
        "command/exec/outputDelta": AgentEventCategory.EXECUTION_UPDATED,
        "turn/diff/updated": AgentEventCategory.EXECUTION_UPDATED,
        "turn/plan/updated": AgentEventCategory.EXECUTION_UPDATED,
        "error": AgentEventCategory.ERROR,
        "connection/established": AgentEventCategory.CONNECTION_ESTABLISHED,
        "connection/lost": AgentEventCategory.CONNECTION_LOST,
        "authentication/succeeded": AgentEventCategory.AUTHENTICATION_SUCCEEDED,
        "authentication/failed": AgentEventCategory.AUTHENTICATION_FAILED,
    }
    return mapping.get(native_event_type, AgentEventCategory.NATIVE_EVENT)


# Métodos de notificação reais do schema 0.180.0 (ServerNotification.json,
# oneOf) que compõem o streaming de uma sessão. Todos carregam ``threadId``;
# notificações de escopo conexão (sem threadId) ficam fora do filtro por sessão.
_STREAM_NOTIFICATION_METHODS = (
    "item/agentMessage/delta",
    "item/agentMessage/completed",
    "item/completed",
    "item/started",
    "item/plan/delta",
    "turn/started",
    "turn/completed",
    "turn/diff/updated",
    "turn/plan/updated",
    "item/commandExecution/outputDelta",
)


def _build_stream_event(
    notification: JSONRPCNotification,
    native_session_id: str,
    session_id: Any,
) -> AgentEvent | None:
    """Converte uma notificação real no evento LOTHYR correspondente.

    Retorna ``None`` para notificações de outra sessão ou de escopo
    conexão (sem ``threadId`` atribuível a esta sessão).
    """
    params = notification.params or {}
    thread_id = params.get("threadId")
    if thread_id is None:
        return None
    if thread_id != native_session_id:
        return None

    method = notification.method
    return AgentEvent(
        event_id=uuid.uuid4(),
        category=_map_event_category(method),
        native_event_type=method,
        native_payload=params,
        agent_id=AgentId.CODEX.value,
        session_id=session_id,
        native_session_id=native_session_id,
        correlation_id=None,
    )


async def _stream_events_impl(
    self: CodexAdapter,
    session_id: Any,
    native_session_id: str,
) -> AsyncIterator[AgentEvent]:
    """Implementação do streaming com notificações reais e backpressure."""
    client = self._client
    if client is None:
        raise AgentConnectionError("Client not initialized")

    # Fila limitada: backpressure por limite de memória. Quando cheia,
    # descartamos eventos incrementais (mantendo o buffer de texto para
    # que o conteúdo final seja entregue na conclusão) e contamos a perda.
    event_queue: asyncio.Queue[AgentEvent] = asyncio.Queue(
        maxsize=self._stream_queue_size
    )
    text_buffers: dict[tuple[str, str, str], str] = {}
    dropped = 0

    handlers: list[tuple[str, Callable[[JSONRPCNotification], Awaitable[None]]]] = []

    def _enqueue(event: AgentEvent) -> None:
        nonlocal dropped
        try:
            event_queue.put_nowait(event)
        except asyncio.QueueFull:
            dropped += 1

    async def handler(notification: JSONRPCNotification) -> None:
        method = notification.method
        params = notification.params or {}
        thread_id = params.get("threadId")
        if thread_id is None or thread_id != native_session_id:
            return

        if method == "item/agentMessage/delta":
            key = (thread_id, params.get("turnId", ""), params.get("itemId", ""))
            text_buffers[key] = text_buffers.get(key, "") + params.get("delta", "")
            event = AgentEvent(
                event_id=uuid.uuid4(),
                category=AgentEventCategory.MESSAGE_RECEIVED,
                native_event_type=method,
                native_payload={**params, "accumulated": text_buffers[key]},
                agent_id=AgentId.CODEX.value,
                session_id=session_id,
                native_session_id=native_session_id,
                correlation_id=None,
            )
            _enqueue(event)
            return

        if method in ("item/agentMessage/completed", "item/completed"):
            item = params.get("item") or {}
            item_id = str(item.get("id", params.get("itemId", "")))
            key = (thread_id, params.get("turnId", ""), item_id)
            final_text = item.get("text") or text_buffers.get(key, "")
            if item.get("type") == "agentMessage" or final_text:
                event = AgentEvent(
                    event_id=uuid.uuid4(),
                    category=AgentEventCategory.MESSAGE_RECEIVED,
                    native_event_type=method,
                    native_payload={**params, "text": final_text},
                    agent_id=AgentId.CODEX.value,
                    session_id=session_id,
                    native_session_id=native_session_id,
                    correlation_id=None,
                )
                _enqueue(event)
            text_buffers.pop(key, None)
            return

        if method == "turn/completed":
            for key in [k for k in text_buffers if k[0] == thread_id]:
                text_buffers.pop(key, None)
            event = _build_stream_event(notification, native_session_id, session_id)
            if event is not None:
                _enqueue(event)
            return

        event = _build_stream_event(notification, native_session_id, session_id)
        if event is not None:
            _enqueue(event)

    # Registra handlers por método REAL (o cliente despacha por método exato;
    # o wildcard "thread/*" nunca casava).
    for method in _STREAM_NOTIFICATION_METHODS:
        client.register_notification_handler(method, handler)
        handlers.append((method, handler))

    try:
        loop = asyncio.get_running_loop()
        last_event = loop.time()
        idle_timeout = self._timeouts.stream_idle
        while client is not None and client.is_started:
            # Poll adaptativo: acorda antes do limite de inatividade para
            # não perder a janela (responde mesmo com stream_idle pequeno).
            remaining = idle_timeout - (loop.time() - last_event)
            poll = min(1.0, max(0.05, remaining))
            try:
                event = await asyncio.wait_for(event_queue.get(), timeout=poll)
                last_event = loop.time()
                yield event
            except TimeoutError:
                if not (client is not None and client.is_started):
                    break
                if loop.time() - last_event >= idle_timeout:
                    raise AgentTimeoutError(
                        f"Codex stream idle timeout after {idle_timeout:g}s"
                    ) from None
                continue
    finally:
        # Remove os handlers para não vazar entre streams/sessões.
        for method, h in handlers:
            client.unregister_notification_handler(method, h)


class CodexAdapter(AgentAdapter):
    """Adapter para o Codex App Server via JSON-RPC 2.0.

    Integra-se ao AgentManager através de um objeto de transporte gerenciado
    (Transport) e utiliza um cliente JSON-RPC 2.0 para comunicação com o
    servidor do Codex.

    O adapter não encerra o subprocesso: essa autoridade pertence
    exclusivamente ao AgentManager.
    """

    agent_id = AgentId.CODEX

    def __init__(
        self,
        transport: Any,
        *,
        request_timeout: float = 30.0,
        stream_queue_size: int = 256,
        timeouts: CodexTimeouts | None = None,
    ) -> None:
        super().__init__()
        self._transport = transport
        self._client: JSONRPCClient | None = None
        # `timeouts` tem precedência; `request_timeout` é o atalho de
        # compatibilidade para a categoria `operation`.
        self._timeouts = timeouts or CodexTimeouts(operation=request_timeout)
        self._request_timeout = self._timeouts.operation
        self._stream_queue_size = max(1, stream_queue_size)
        self._thread_id: str | None = None
        self._turn_id: str | None = None
        # Aprovações: o servidor envia ServerRequest de aprovação; o adapter
        # registra handlers que aguardam a decisão do usuário (via _respond_approval).
        self._approval_futures: dict[str, asyncio.Future[str]] = {}
        self._approval_handlers_registered = False
        self._native_to_lothyr_sessions: dict[str, str] = {}  # native -> lothyr UUID
        self._lothyr_to_native_sessions: dict[str, str] = {}  # lothyr UUID -> native

    async def _send_json_rpc(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> JSONRPCResponse:
        """Envia uma requisição JSON-RPC aplicando a categoria `operation`.

        Traduz ``TimeoutError`` do cliente para :class:`AgentTimeoutError`
        sanitizado (sem payloads brutos), sem retry automático.
        """
        if self._client is None:
            raise AgentConnectionError("Client not initialized")
        try:
            return await self._client.send_request(
                method, params, timeout=timeout or self._timeouts.operation
            )
        except TimeoutError:
            raise AgentTimeoutError(
                f"Codex operation '{method}' timed out"
            ) from None

    async def _connect(self) -> None:
        """Abre o transporte e realiza o handshake de inicialização.

        Aplica ``startup`` (orçamento total de ligação) e ``handshake``
        (timeout da requisição ``initialize``).
        """
        self._client = JSONRPCClient(
            self._transport, request_timeout=self._timeouts.operation
        )
        await self._client.start()

        try:
            # Orçamento total de startup/ligação.
            async with asyncio.timeout(self._timeouts.startup):
                # Handshake: initialize (timeout próprio da categoria).
                await self._send_json_rpc(
                    "initialize",
                    {
                        "clientInfo": {
                            "name": "lothyr-ai",
                            "version": "0.1.0",
                        },
                        "capabilities": {},
                    },
                    timeout=self._timeouts.handshake,
                )
                # Notificação: initialized
                await self._client.send_notification("initialized", {})
            # Registra handlers de aprovação (ServerRequests do servidor)
            self._register_approval_handlers()
        except AgentTimeoutError:
            await self._client.stop()
            self._client = None
            raise
        except TimeoutError:
            await self._client.stop()
            self._client = None
            raise AgentTimeoutError("Codex startup timed out") from None
        except Exception:
            await self._client.stop()
            self._client = None
            raise

    def _register_approval_handlers(self) -> None:
        """Registra handlers para ServerRequests de aprovação do servidor.

        O servidor envia requisições de aprovação (ex.: comando, arquivo,
        permissões) e o cliente responde a cada uma com a decisão do usuário,
        no formato JSON-RPC do schema 0.180.0. O handler aguarda a decisão
        (via ``_respond_approval``) e retorna a resposta do método.
        """
        if self._client is None or self._approval_handlers_registered:
            return
        self._approval_handlers_registered = True

        def _make_handler(method: str):
            async def _approval_handler(
                req: JSONRPCServerRequest,
            ) -> dict[str, Any]:
                key = req.request_id or ""
                fut = self._approval_futures.get(key)
                if fut is None:
                    fut = asyncio.get_running_loop().create_future()
                    self._approval_futures[key] = fut
                try:
                    decision = await asyncio.wait_for(
                        fut, timeout=self._request_timeout
                    )
                except TimeoutError:
                    # Aprovação expirada: remove o future pendente para não
                    # deixar estado obsoleto (o requester já abandonou).
                    self._approval_futures.pop(key, None)
                    raise AgentProtocolError(
                        "Approval response timed out"
                    ) from None
                return _build_approval_response(method, decision)

            return _approval_handler

        for method in _APPROVAL_SERVER_REQUEST_METHODS:
            self._client.register_request_handler(
                method, _make_handler(method)
            )

    async def _respond_approval(self, response: ApprovalResponse) -> None:
        """Resolve uma solicitação de aprovação pendente com a decisão.

        O fluxo real: o servidor envia um ServerRequest de aprovação
        (ex.: ``item/commandExecution/requestApproval``) e o cliente
        responde a ele com a decisão. Este método armazena a decisão no
        futuro da requisição correspondente; o handler do método constrói
        a resposta no formato do schema.
        """
        if self._client is None:
            raise AgentConnectionError("Client not initialized")

        key = str(response.request_id)
        fut = self._approval_futures.get(key)
        if fut is None or fut.done():
            raise AgentSessionError(
                f"No pending approval request for id={key}"
            )

        # Mapeia a decisão do LOTHYR para o enum do schema do Codex.
        decision_map = {
            ApprovalDecision.APPROVED: "accept",
            ApprovalDecision.REJECTED: "decline",
            ApprovalDecision.CANCELLED: "decline",
        }
        decision = decision_map.get(response.decision, "decline")
        fut.set_result(decision)

    async def _disconnect(self) -> None:
        """Fecha o cliente e cancela pendentes, respeitando ``shutdown``."""
        try:
            async with asyncio.timeout(self._timeouts.shutdown):
                await self._disconnect_impl()
        except TimeoutError:
            raise AgentTimeoutError("Codex shutdown timed out") from None

    async def _disconnect_impl(self) -> None:
        if self._client is not None:
            await self._client.stop()
            self._client = None
        self._thread_id = None
        self._turn_id = None
        # Cancela aprovações pendentes para não deixar futuros órfãos.
        for fut in self._approval_futures.values():
            if not fut.done():
                fut.cancel()
        self._approval_futures.clear()

    async def _discover_capabilities(self) -> AgentCapabilities:
        """Descobre as capacidades do servidor Codex."""
        if self._client is None:
            raise AgentConnectionError("Client not initialized")

        response = await self._send_json_rpc("modelProvider/capabilities/read", {})
        if response.is_error:
            raise AgentProtocolError(
                f"Capability discovery failed: {response.error}"
            )

        result = response.result or {}
        # ModelProviderCapabilitiesReadResponse (schema 0.180.0) expõe
        # ``imageGeneration`` e ``webSearch``. O ``AgentCapabilities`` do
        # LOTHYR não mapeia esses dois campos; as flags de sessão não são
        # fornecidas por este endpoint e refletem as operações implementadas.
        session_creation = bool(result.get("sessionCreation", True))
        return AgentCapabilities(
            session_creation=session_creation,
            message_submission=bool(result.get("messageSubmission", True)),
            cancellation=bool(result.get("cancellation", True)),
            approval_handling=bool(result.get("approvalHandling", True)),
            streaming=bool(result.get("streaming", True)),
            session_resume=bool(result.get("sessionResume", True)),
            session_list=bool(result.get("sessionList", True)),
        )

    async def _create_session(
        self,
        *,
        metadata: Mapping[str, object] | None = None,
    ) -> AgentSession:
        """Cria uma nova thread no Codex e mapeia para sessão LOTHYR.

        Usa ``thread/start`` com os parâmetros do schema 0.180.0
        (``ThreadStartParams`` não possui campo ``metadata``; envia
        apenas parâmetros válidos/omited).
        """
        if self._client is None:
            raise AgentConnectionError("Client not initialized")

        # ThreadStartParams: nenhum campo obrigatório; ``metadata`` não é válido.
        params: dict[str, Any] = {}
        if metadata:
            # Campos válidos do ThreadStartParams, quando aplicáveis.
            if "cwd" in metadata:
                params["cwd"] = metadata["cwd"]
            if "model" in metadata:
                params["model"] = metadata["model"]
            if "developerInstructions" in metadata:
                params["developerInstructions"] = metadata["developerInstructions"]

        response = await self._send_json_rpc("thread/start", params)
        if response.is_error:
            raise AgentSessionError(
                f"Session creation failed: {response.error}"
            )

        result = response.result or {}
        # ThreadStartResponse: objeto ``thread`` com ``id``
        thread_obj = result.get("thread") or result
        native_thread_id = thread_obj.get("id") or thread_obj.get("threadId")
        if not native_thread_id:
            raise AgentProtocolError(
                "thread/start response missing thread id"
            )

        session = AgentSession(
            session_id=uuid.uuid4(),
            agent_id=AgentId.CODEX,
            native_session_id=str(native_thread_id),
            status=AgentSessionStatus.ACTIVE,
            metadata=dict(metadata or {}),
        )

        self._thread_id = str(native_thread_id)
        self._native_to_lothyr_sessions[str(native_thread_id)] = str(
            session.session_id
        )
        self._lothyr_to_native_sessions[str(session.session_id)] = str(
            native_thread_id
        )

        return session

    async def _resume_session(self, session: AgentSession) -> AgentSession:
        """Retoma uma thread existente no Codex."""
        if self._client is None:
            raise AgentConnectionError("Client not initialized")

        response = await self._send_json_rpc(
            "thread/resume",
            {"threadId": session.native_session_id},
        )
        if response.is_error:
            raise AgentSessionError(
                f"Session resume failed: {response.error}"
            )

        self._thread_id = session.native_session_id
        self._native_to_lothyr_sessions[session.native_session_id] = str(
            session.session_id
        )
        self._lothyr_to_native_sessions[str(session.session_id)] = (
            session.native_session_id
        )

        return session

    async def _list_sessions(self) -> tuple[AgentSession, ...]:
        """Lista threads existentes no Codex."""
        if self._client is None:
            raise AgentConnectionError("Client not initialized")

        response = await self._send_json_rpc("thread/list", {})
        if response.is_error:
            raise AgentSessionError(
                f"Session listing failed: {response.error}"
            )

        result = response.result or {}
        # ThreadListResponse: ``data`` é array de ``Thread`` (cada um com ``id``).
        threads = result.get("data", [])
        sessions: list[AgentSession] = []
        for thread in threads:
            native_id = str(thread.get("id", ""))
            if not native_id:
                continue
            lothyr_id = self._native_to_lothyr_sessions.get(native_id)
            if lothyr_id is None:
                lothyr_id = str(uuid.uuid4())
                self._native_to_lothyr_sessions[native_id] = lothyr_id
                self._lothyr_to_native_sessions[lothyr_id] = native_id
            sessions.append(
                AgentSession(
                    session_id=uuid.UUID(lothyr_id),
                    agent_id=AgentId.CODEX,
                    native_session_id=native_id,
                    status=AgentSessionStatus.ACTIVE,
                )
            )
        return tuple(sessions)

    async def _send_message(self, message: AgentMessage) -> AgentMessage:
        """Envia uma mensagem para uma thread do Codex."""
        if self._client is None:
            raise AgentConnectionError("Client not initialized")

        native_session_id = self._lothyr_to_native_sessions.get(
            str(message.session_id)
        )
        if native_session_id is None:
            raise AgentSessionError(
                f"Session {message.session_id} not found in Codex"
            )

        response = await self._send_json_rpc(
            "turn/start",
            {
                "threadId": native_session_id,
                # TurnStartParams.input: array de UserInput (texto).
                "input": [{"type": "text", "text": message.content}],
            },
        )
        if response.is_error:
            raise AgentProtocolError(
                f"Message submission failed: {response.error}"
            )

        result = response.result or {}
        # TurnStartResponse: objeto ``turn`` com ``id`` (turnId), ``items``, ``status``
        turn_obj = result.get("turn") or result
        turn_id = turn_obj.get("id")
        if turn_id:
            self._turn_id = str(turn_id)

        # O conteúdo do assistente é entregue via streaming (itens do turno)
        # em R3; aqui retornamos a referência do turno.
        return AgentMessage(
            message_id=uuid.uuid4(),
            session_id=message.session_id,
            role=AgentMessageRole.ASSISTANT,
            content="",
            native_message_id=str(turn_id) if turn_id else None,
        )

    async def _stream_events(
        self, session_id: Any
    ) -> AsyncIterator[AgentEvent]:
        """Stream de eventos de uma thread do Codex.

        Usa notificações reais do schema (métodos com barras, não o
        wildcard ``"thread/*"`` que nunca casava no cliente), acumula
        deltas do assistente e aplica backpressure via fila limitada.
        """
        native_session_id = self._lothyr_to_native_sessions.get(str(session_id))
        if native_session_id is None:
            raise AgentSessionError(
                f"Session {session_id} not found in Codex"
            )
        async for event in _stream_events_impl(self, session_id, native_session_id):
            yield event

    async def _cancel(self, session_id: Any) -> None:
        """Interrompe o turno atual de uma sessão."""
        if self._client is None:
            raise AgentConnectionError("Client not initialized")

        native_session_id = self._lothyr_to_native_sessions.get(str(session_id))
        if native_session_id is None:
            raise AgentSessionError(
                f"Session {session_id} not found in Codex"
            )

        await self._send_json_rpc(
            "turn/interrupt",
            {
                "threadId": native_session_id,
                # TurnInterruptParams exige threadId E turnId.
                "turnId": self._turn_id or "",
            },
        )
