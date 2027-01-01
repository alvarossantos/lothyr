"""Background asyncio worker bridging LOTHYR services with Qt signals."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QThread, Signal

from lothyr_ai.context.knowledge_store import KnowledgeStoreError
from lothyr_ai.context.runtime import open_knowledge_runtime
from lothyr_ai.core.agent import AgentId
from lothyr_ai.core.errors import AgentError
from lothyr_ai.orchestration.agent_session import open_agent_session
from lothyr_ai.orchestration.context_service import ContextOrchestrator

if TYPE_CHECKING:
    from uuid import UUID

    from lothyr_ai.agents.base import AgentAdapter
    from lothyr_ai.orchestration.agent_session import ConnectedAgentSession


class TurnWorker(QThread):
    """Execute a chat turn outside the Qt UI thread.

    The worker can reuse an existing :class:`ConnectedAgentSession` across
    turns so that conversation state is preserved.  Pass a previously
    created :class:`ConnectedAgentSession` via the ``connected`` parameter
    to keep the same adapter session alive between messages.
    """

    sources_ready = Signal(list, int)
    delta_received = Signal(str)
    turn_finished = Signal(str)
    turn_cancelled = Signal()
    turn_failed = Signal(str)
    activity_updated = Signal(str, str)

    def __init__(
        self,
        query: str,
        *,
        agent_name: str | None = None,
        max_sources: int = 5,
        max_chars: int = 8000,
        cwd: str | Path | None = None,
        connected: ConnectedAgentSession | None = None,
        reasoning: str | None = None,
    ) -> None:
        super().__init__()
        self._query = query
        self._agent_name = agent_name
        self._max_sources = max_sources
        self._max_chars = max_chars
        self._cwd = cwd
        self._connected = connected
        self._reasoning = reasoning
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None

    def cancel_turn(self) -> None:
        """Request cancellation of the active asyncio task."""
        loop = self._loop
        task = self._task
        if loop is not None and task is not None and not task.done():
            loop.call_soon_threadsafe(task.cancel)

    def run(self) -> None:
        self.activity_updated.emit("thinking", "Analisando pedido...")
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            self._task = loop.create_task(self._execute())
            loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            self.turn_cancelled.emit()
        except (KnowledgeStoreError, AgentError, ValueError, RuntimeError, OSError) as exc:
            self.turn_failed.emit(str(exc))
        finally:
            self._task = None
            self._loop = None
            loop.close()

    async def _execute(self) -> None:
        with open_knowledge_runtime() as runtime:
            orch = ContextOrchestrator(
                runtime.store,
                max_sources=self._max_sources,
                max_context_chars=self._max_chars,
            )
            enriched = orch.build_context(self._query)
            sources = [src.path for src in enriched.sources]
            ctx_pct = self._estimate_ctx_pct(enriched.prompt) if sources else 0
            self.sources_ready.emit(sources, ctx_pct)

            if not self._agent_name or self._agent_name == "local-preview":
                note_info = ", ".join(sources) if sources else "nenhuma nota encontrada"
                self.turn_finished.emit(
                    f"(preview sem agente conectado — fontes do vault: {note_info})"
                )
                return

            agent_id = AgentId(self._agent_name)

            # Reutiliza a sessão existente ou cria uma nova na primeira execução.
            if self._connected is None:
                self._connected = await open_agent_session(
                    agent_id,
                    cwd=self._cwd,
                ).__aenter__()

            connected = self._connected

            await self._stream_with_adapter(
                connected.adapter, connected.session_id, orch
            )

    async def _stream_with_adapter(
        self,
        adapter: AgentAdapter,
        session_id: UUID,
        orch: ContextOrchestrator,
    ) -> None:
        chunks: list[str] = []
        done = asyncio.Event()
        stream_fn = getattr(adapter, "stream_events", None)

        async def _consume() -> None:
            if not callable(stream_fn):
                return
            async for ev in stream_fn(session_id):
                ev_type = getattr(ev, "native_event_type", "")
                payload = getattr(ev, "native_payload", None) or {}
                if ev_type == "item/agentMessage/delta":
                    delta = payload.get("delta")
                    if isinstance(delta, str) and delta:
                        chunks.append(delta)
                        self.delta_received.emit(delta)
                elif ev_type == "turn/completed":
                    done.set()
                    break

        stream_task = asyncio.create_task(_consume()) if callable(stream_fn) else None
        try:
            response, _ = await orch.send_with_context(adapter, self._query, session_id)
            content = getattr(response, "content", "")
            if content:
                self.turn_finished.emit(content)
                return
            if stream_task is not None:
                try:
                    await asyncio.wait_for(done.wait(), timeout=60.0)
                except TimeoutError:
                    pass
            self.turn_finished.emit("".join(chunks))
        except asyncio.CancelledError:
            cancel_fn = getattr(adapter, "cancel", None)
            if callable(cancel_fn):
                try:
                    await cancel_fn(session_id)
                except (AgentError, OSError, RuntimeError):
                    pass
            raise
        finally:
            if stream_task is not None and not stream_task.done():
                stream_task.cancel()
                try:
                    await stream_task
                except asyncio.CancelledError:
                    pass

    @staticmethod
    def _estimate_ctx_pct(text: str) -> int:
        """Estima o percentual de contexto usado com base em tokens aproximados.

        Usa uma heurística baseada em contagem de palavras e caracteres,
        que é mais próxima da realidade de um tokenizer do que len/160.
        Aproximadamente 1 token ≈ 4 caracteres em inglês, mas textos em
        português tendem a ser ligeiramente mais densos.
        """
        if not text:
            return 0
        # Estimativa: ~4 caracteres por token em média (heurística comum)
        estimated_tokens = len(text) / 4.0
        # Contexto máximo típico de um modelo: ~32k tokens
        max_tokens = 32768
        pct = min(99, max(2, round((estimated_tokens / max_tokens) * 100)))
        return pct


class ShellWorker(QThread):
    """Executa comandos de shell em thread de background sem bloquear a UI."""

    output_ready = Signal(str, int)  # saída, código de saída
    error_occurred = Signal(str)

    def __init__(
        self,
        command: str,
        *,
        cwd: str | Path | None = None,
        timeout: float = 30.0,
    ) -> None:
        super().__init__()
        self._command = command
        self._cwd = cwd
        self._timeout = timeout

    def run(self) -> None:
        try:
            proc = subprocess.run(
                self._command,
                shell=True,
                cwd=self._cwd,
                capture_output=True,
                text=True,
                timeout=self._timeout,
                check=False,
            )
            output = (proc.stdout or "") + (proc.stderr or "")
            exit_code = proc.returncode
        except subprocess.TimeoutExpired:
            output = "Tempo limite excedido."
            exit_code = -1
        except OSError as exc:
            output = str(exc)
            exit_code = -1

        self.output_ready.emit(output, exit_code)
