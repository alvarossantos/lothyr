"""Contrato efetivamente coletado e executado para o AntigravityAdapter.

Espelha ``test_opencode_adapter_contract.py`` mas direcionado ao
``AntigravityAdapter`` (protocolo ACP, ``AgentId.ANTIGRAVITY``), sem rede
— usando ``ScriptedAntigravityTransport`` e ``HookedAntigravityAdapter``
que espelham o wire via transporte scriptado e injetam os gates/contadores
que o ``AgentAdapterContract`` espera.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

import pytest

from lothyr_ai.agents.adapters.antigravity import AntigravityAdapter
from lothyr_ai.agents.base import AgentAdapter
from lothyr_ai.core.agent import (
    AgentCapabilities,
    AgentEvent,
    AgentEventCategory,
    AgentId,
    AgentMessage,
    ApprovalResponse,
)
from tests.contracts.agent_adapter_contract import (
    AdapterTestControls,
    AgentAdapterContract,
    FailureFactory,
)


class _ReadResult:
    def __init__(self, data: bytes | None, closed: bool, eof: bool) -> None:
        self.data = data
        self.closed = closed
        self.eof = eof


class ScriptedAntigravityTransport:
    """Transporte falso scriptado para o schema Antigravity ACP.

    Responde automaticamente às requisições JSON-RPC que o adapter envia
    (initialize, thread/start|resume|list, turn/start|interrupt,
    modelProvider/capabilities/read), com ids e resultados coerentes com o
    schema, e expõe filas de leitura/escrita como o transporte real.
    """

    def __init__(self, capabilities: AgentCapabilities) -> None:
        self._read_queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._closed = False
        self._capabilities = capabilities
        self._thread_seq = 0
        self._turn_seq = 0

    async def write(self, data: bytes) -> None:
        if self._closed:
            raise ConnectionError("Transport is closed")
        try:
            message = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            return
        if "id" not in message:
            return  # notificação (ex.: "initialized"): sem resposta
        method = message.get("method", "")
        request_id = message["id"]
        result = self._result_for(method, message.get("params") or {})
        response = {"jsonrpc": "2.0", "id": request_id, "result": result}
        self._read_queue.put_nowait(json.dumps(response).encode("utf-8") + b"\n")

    def _result_for(self, method: str, params: dict[str, Any]) -> Any:
        if method == "initialize":
            return {}
        if method == "thread/start":
            self._thread_seq += 1
            return {"thread": {"id": f"native-thread-{self._thread_seq}"}}
        if method == "thread/resume":
            return {"thread": {"id": params.get("threadId", "native-thread")}}
        if method == "thread/list":
            return {"data": []}
        if method == "turn/start":
            self._turn_seq += 1
            return {"turn": {"id": f"turn-{self._turn_seq}", "status": "inProgress"}}
        if method == "turn/interrupt":
            return {}
        if method == "modelProvider/capabilities/read":
            p = self._capabilities
            return {
                "sessionCreation": p.session_creation,
                "messageSubmission": p.message_submission,
                "cancellation": p.cancellation,
                "approvalHandling": p.approval_handling,
                "streaming": p.streaming,
                "sessionResume": p.session_resume,
                "sessionList": p.session_list,
            }
        return {}

    async def read(self) -> _ReadResult:
        result = await self._read_queue.get()
        if result is None:
            return _ReadResult(data=None, closed=True, eof=False)
        if result == b"":
            return _ReadResult(data=None, closed=False, eof=True)
        return _ReadResult(data=result, closed=False, eof=False)

    def is_running(self) -> bool:
        return not self._closed

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        self._closed = True
        await self._read_queue.put(None)


class HookedAntigravityAdapter(AntigravityAdapter):
    """AntigravityAdapter real + hooks de contrato (gates, contadores, falhas).

    Delega as operações nativas ao AntigravityAdapter (exercitando o wire com o
    transporte scriptado) e injeta os hooks que o contrato de base espera:
    gates ``release_*``/``*_started``, contadores ``calls`` e falhas
    one-shot. O streaming usa eventos scriptados (o streaming real é
    coberto por testes unitários).
    """

    def __init__(
        self,
        transport: ScriptedAntigravityTransport,
        *,
        request_timeout: float = 5.0,
        controls: AdapterTestControls,
        failures: Mapping[str, FailureFactory] | None = None,
        capabilities: AgentCapabilities | None = None,
    ) -> None:
        super().__init__(transport, request_timeout=request_timeout)
        self.controls = controls
        self._failures = dict(failures or {})
        self._profile = capabilities or AgentCapabilities()

    def _fail(self, hook: str) -> None:
        factory = self._failures.pop(hook, None)
        if factory is not None:
            raise factory()

    async def _connect(self) -> None:
        self.controls.calls["connect"] += 1
        self.controls.connect_started.set()
        await self.controls.wait_for_release(
            self.controls.release_connect, "connect"
        )
        self._fail("connect")
        await super()._connect()

    async def _disconnect(self) -> None:
        self.controls.calls["disconnect"] += 1
        self.controls.disconnect_started.set()
        await self.controls.wait_for_release(
            self.controls.release_disconnect, "disconnect"
        )
        self._fail("disconnect")
        await super()._disconnect()

    async def _discover_capabilities(self) -> AgentCapabilities:
        self.controls.calls["discover_capabilities"] += 1
        self.controls.discovery_started.set()
        await self.controls.wait_for_release(
            self.controls.release_discovery, "discover_capabilities"
        )
        self._fail("discover_capabilities")
        return await super()._discover_capabilities()

    async def _send_message(self, message: AgentMessage) -> AgentMessage:
        self.controls.calls["send_message"] += 1
        self.controls.send_started.set()
        await self.controls.wait_for_release(self.controls.release_send, "send_message")
        self._fail("send_message")
        await super()._send_message(message)
        return message

    async def _cancel(self, session_id: Any) -> None:
        self.controls.calls["cancel"] += 1
        await super()._cancel(session_id)

    async def _respond_approval(self, response: ApprovalResponse) -> None:
        self.controls.calls["respond_approval"] += 1
        self.controls.approval_responses.append(response)
        future = self._approval_futures.get(str(response.request_id))
        if future is not None and not future.done():
            await super()._respond_approval(response)

    def _stream_events(self, session_id: Any):  # type: ignore[override]
        self.controls.calls["stream_create"] += 1
        self._fail("stream_create")

        native_session_id = self._lothyr_to_native_sessions.get(str(session_id)) or str(
            session_id
        )
        correlation_id = uuid4()

        def _event(
            category: AgentEventCategory,
            native_type: str,
            payload: dict[str, Any],
        ) -> AgentEvent:
            return AgentEvent(
                event_id=uuid4(),
                category=category,
                native_event_type=native_type,
                native_payload=payload,
                agent_id=AgentId.ANTIGRAVITY.value,
                session_id=session_id,
                native_session_id=native_session_id,
                correlation_id=correlation_id,
            )

        async def produce():
            self.controls.calls["stream_iteration"] += 1
            self.controls.stream_started.set()
            try:
                await self.controls.wait_for_release(
                    self.controls.release_stream, "stream_events"
                )
                self._fail("stream_iteration")
                yield _event(
                    AgentEventCategory.MESSAGE_RECEIVED,
                    "item/agentMessage/delta",
                    {"delta": "Hello", "itemId": "item-1"},
                )
                yield _event(
                    AgentEventCategory.MESSAGE_RECEIVED,
                    "item/agentMessage/delta",
                    {"delta": " world", "itemId": "item-1"},
                )
                yield _event(
                    AgentEventCategory.MESSAGE_RECEIVED,
                    "item/agentMessage/completed",
                    {
                        "text": "Hello world",
                        "item": {
                            "id": "item-1",
                            "type": "agentMessage",
                            "text": "Hello world",
                        },
                    },
                )
            finally:
                self.controls.stream_cleaned.set()

        return produce()


class TestAntigravityAdapterContract(AgentAdapterContract):
    """Suite de contrato efetivamente coletada e executada para o AntigravityAdapter."""

    capability_profile = AgentCapabilities(
        session_creation=True,
        message_submission=True,
        cancellation=True,
        approval_handling=True,
        streaming=True,
        session_resume=True,
        session_list=True,
    )
    expected_native_event_types: tuple[str, ...] | None = None
    preserves_session_metadata = False

    def adapter_factory(
        self,
        *,
        capabilities: AgentCapabilities,
        failures: Mapping[str, FailureFactory] | None = None,
    ) -> AgentAdapter:
        transport = ScriptedAntigravityTransport(capabilities)
        return HookedAntigravityAdapter(
            transport,
            request_timeout=5.0,
            controls=AdapterTestControls(),
            failures=failures,
            capabilities=capabilities,
        )

    def controls(self, adapter: AgentAdapter) -> AdapterTestControls:
        return adapter.controls  # type: ignore[attr-defined]


pytestmark = pytest.mark.asyncio
