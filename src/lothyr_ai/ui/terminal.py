"""Interactive terminal REPL for testing LOTHYR knowledge orchestration."""

from __future__ import annotations

import asyncio
import signal
from collections.abc import Callable
from uuid import UUID, uuid4

from lothyr_ai.agents.base import AgentAdapter
from lothyr_ai.context.knowledge_store import KnowledgeStoreError
from lothyr_ai.context.runtime import KnowledgeRuntime
from lothyr_ai.core.errors import AgentError
from lothyr_ai.orchestration.context_service import ContextOrchestrator

HELP_TEXT = """Comandos disponíveis:
  /help                  Mostra esta ajuda
  /status                Mostra vault, índice e disponibilidade do quiet-md
  /notes [subdir]        Lista notas Markdown
  /search <consulta>     Busca notas no índice FTS5 (ou fallback textual)
  /read <caminho.md>     Lê uma nota
  /save <caminho.md> | <conteúdo>  Grava nota e sincroniza o índice
  /sync [subdir]         Sincroniza o índice FTS5
  /quit                  Encerra a sessão

Qualquer outro texto busca contexto nas notas e envia ao agente
(ou exibe o prompt enriquecido em modo local se nenhum adapter estiver ativo)."""


class TerminalApp:
    """Line-oriented terminal interface backed by KnowledgeRuntime."""

    def __init__(
        self,
        runtime: KnowledgeRuntime,
        orchestrator: ContextOrchestrator,
        *,
        adapter: AgentAdapter | None = None,
        session_id: UUID | None = None,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
    ) -> None:
        self._runtime = runtime
        self._orchestrator = orchestrator
        self._adapter = adapter
        self._session_id = session_id or uuid4()
        self._input_fn = input_fn
        self._output_fn = output_fn

    @property
    def session_id(self) -> UUID:
        """Return the active terminal session UUID."""
        return self._session_id

    def handle_line(self, raw_line: str) -> bool:
        """Process one user input line. Return False when the session should exit."""
        line = raw_line.strip()
        if not line:
            return True

        if line.startswith("/"):
            return self._handle_command(line)

        self._handle_prompt(line)
        return True

    def _handle_command(self, line: str) -> bool:
        parts = line.split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in {"/quit", "/exit"}:
            self._output_fn("Sessão encerrada.")
            return False

        if cmd == "/help":
            self._output_fn(HELP_TEXT)
            return True

        if cmd == "/status":
            quiet_state = "available" if self._runtime.quiet_available else "unavailable"
            agent_state = "connected" if self._adapter is not None else "local-preview"
            self._output_fn(f"session: {self._session_id}")
            self._output_fn(f"vault: {self._runtime.store.root}")
            self._output_fn(f"index: {self._runtime.index.db_path}")
            self._output_fn(f"quiet: {quiet_state}")
            self._output_fn(f"agent: {agent_state}")
            return True

        try:
            if cmd == "/notes":
                summaries = self._runtime.store.list_notes(subdir=arg)
                if not summaries:
                    self._output_fn("(nenhuma nota encontrada)")
                for item in summaries:
                    self._output_fn(f"{item.path}\t{item.title}")
                return True

            if cmd == "/search":
                if not arg:
                    self._output_fn("Uso: /search <consulta>")
                    return True
                sources = self._orchestrator.retrieve(arg)
                if not sources:
                    self._output_fn("(nenhum resultado)")
                for item in sources:
                    self._output_fn(f"{item.path}\t{item.title}\t{item.snippet}")
                return True

            if cmd == "/read":
                if not arg:
                    self._output_fn("Uso: /read <caminho.md>")
                    return True
                doc = self._runtime.store.read_note(arg)
                self._output_fn(doc.content.rstrip("\n"))
                return True

            if cmd == "/save":
                if "|" not in arg:
                    self._output_fn("Uso: /save <caminho.md> | <conteúdo>")
                    return True
                path, content = arg.split("|", maxsplit=1)
                doc = self._runtime.store.write_note(path.strip(), content.lstrip() + "\n")
                self._runtime.store.sync_index()
                self._output_fn(f"Salvo: {doc.path}")
                return True

            if cmd == "/sync":
                stats = self._runtime.store.sync_index(subdir=arg)
                self._output_fn(
                    f"added={stats.added} updated={stats.updated} "
                    f"removed={stats.removed} unchanged={stats.unchanged}"
                )
                return True
        except KnowledgeStoreError as exc:
            self._output_fn(f"Erro: {exc}")
            return True

        self._output_fn(f"Comando desconhecido: {cmd} (use /help)")
        return True

    def _emit_preview(self, query: str) -> None:
        enriched = self._orchestrator.build_context(query)
        if enriched.sources:
            source_list = ", ".join(item.path for item in enriched.sources)
            self._output_fn(f"[fontes: {source_list}]")
        else:
            self._output_fn("[fontes: nenhuma nota correspondente]")
        self._output_fn(enriched.prompt)

    def _stream_write(self, chunk: str) -> None:
        if self._output_fn is print:
            print(chunk, end="", flush=True)
        else:
            self._output_fn(chunk)

    async def _cancel_active_turn(self) -> None:
        cancel_fn = getattr(self._adapter, "cancel", None)
        if not callable(cancel_fn) or self._session_id is None:
            return
        try:
            await cancel_fn(self._session_id)
        except (AgentError, OSError, RuntimeError) as exc:
            self._output_fn(f"[aviso: falha ao cancelar turno: {exc}]")

    async def _send_and_collect_async(
        self, query: str
    ) -> tuple[object, tuple[object, ...], bool]:
        """Send query and stream deltas live. Returns (content, sources, already_streamed)."""
        stream_fn = getattr(self._adapter, "stream_events", None)
        if not callable(stream_fn):
            response, sources = await self._orchestrator.send_with_context(
                self._adapter, query, self._session_id
            )
            return response, sources, False

        enriched = self._orchestrator.build_context(query)
        sources = enriched.sources
        if sources:
            source_list = ", ".join(getattr(item, "path", str(item)) for item in sources)
            self._output_fn(f"[fontes: {source_list}]")

        chunks: list[str] = []
        completed_text: list[str] = []
        done = asyncio.Event()
        streamed_any = False

        async def _consume() -> None:
            nonlocal streamed_any
            async for event in stream_fn(self._session_id):
                event_type = getattr(event, "native_event_type", "")
                payload = getattr(event, "native_payload", None) or {}
                if event_type == "item/agentMessage/delta":
                    delta = payload.get("delta")
                    if isinstance(delta, str) and delta:
                        chunks.append(delta)
                        streamed_any = True
                        self._stream_write(delta)
                elif event_type in ("item/agentMessage/completed", "item/completed"):
                    final_text = payload.get("text")
                    if isinstance(final_text, str) and final_text:
                        completed_text.append(final_text)
                elif event_type == "turn/completed":
                    done.set()
                    break

        stream_task = asyncio.create_task(_consume())
        loop = asyncio.get_running_loop()
        interrupted = False

        def _on_sigint() -> None:
            nonlocal interrupted
            interrupted = True
            done.set()

        installed_sigint = False
        try:
            loop.add_signal_handler(signal.SIGINT, _on_sigint)
            installed_sigint = True
        except (NotImplementedError, RuntimeError):
            pass

        try:
            response, _ = await self._orchestrator.send_with_context(
                self._adapter, query, self._session_id
            )
            if getattr(response, "content", ""):
                return response, sources, False

            try:
                await asyncio.wait_for(done.wait(), timeout=60.0)
            except TimeoutError:
                pass

            if interrupted:
                await self._cancel_active_turn()
                if streamed_any and self._output_fn is print:
                    print(flush=True)
                self._output_fn("[turno cancelado]")
                return "", sources, True

            if streamed_any:
                if self._output_fn is print:
                    print(flush=True)
                return "".join(chunks), sources, True

            text = completed_text[-1] if completed_text else ""
            return text or "(sem resposta do agente)", sources, False
        except (KeyboardInterrupt, asyncio.CancelledError):
            await self._cancel_active_turn()
            if streamed_any and self._output_fn is print:
                print(flush=True)
            self._output_fn("[turno cancelado]")
            return "", sources, True
        finally:
            if installed_sigint:
                try:
                    loop.remove_signal_handler(signal.SIGINT)
                except (NotImplementedError, RuntimeError):
                    pass
            if not stream_task.done():
                stream_task.cancel()
                try:
                    await stream_task
                except asyncio.CancelledError:
                    pass

    def _emit_response(self, response: object, sources: tuple[object, ...]) -> None:
        if sources:
            source_list = ", ".join(getattr(item, "path", str(item)) for item in sources)
            self._output_fn(f"[fontes: {source_list}]")
        content = getattr(response, "content", response)
        self._output_fn(str(content))

    def _handle_prompt(self, query: str) -> None:
        if self._adapter is None:
            self._emit_preview(query)
            return

        response, sources = asyncio.run(
            self._orchestrator.send_with_context(self._adapter, query, self._session_id)
        )
        self._emit_response(response, sources)

    async def handle_line_async(self, raw_line: str) -> bool:
        """Process one user input line on the active asyncio event loop."""
        line = raw_line.strip()
        if not line:
            return True

        if line.startswith("/"):
            return self._handle_command(line)

        if self._adapter is None:
            self._emit_preview(line)
            return True

        response, sources, already_streamed = await self._send_and_collect_async(line)
        if not already_streamed:
            self._emit_response(response, sources)
        return True

    def run(self) -> int:
        """Run the interactive loop until EOF or /quit."""
        self._output_fn("LOTHYR terminal iniciado. Digite /help para ver os comandos.")
        while True:
            try:
                raw_line = self._input_fn("lothyr> ")
            except (EOFError, KeyboardInterrupt):
                self._output_fn("")
                self._output_fn("Sessão encerrada.")
                return 0
            if not self.handle_line(raw_line):
                return 0

    async def run_async(self) -> int:
        """Run the interactive loop on an active asyncio event loop."""
        self._output_fn("LOTHYR terminal iniciado. Digite /help para ver os comandos.")
        while True:
            try:
                raw_line = await asyncio.to_thread(self._input_fn, "lothyr> ")
            except (EOFError, KeyboardInterrupt):
                self._output_fn("")
                self._output_fn("Sessão encerrada.")
                return 0
            if not await self.handle_line_async(raw_line):
                return 0


def run_terminal_chat(
    runtime: KnowledgeRuntime,
    *,
    max_sources: int = 5,
    max_context_chars: int = 2_400,
    adapter: AgentAdapter | None = None,
    session_id: UUID | None = None,
) -> int:
    """Create the orchestrator and run the terminal REPL."""
    orchestrator = ContextOrchestrator(
        runtime.store,
        max_sources=max_sources,
        max_context_chars=max_context_chars,
    )
    app = TerminalApp(runtime, orchestrator, adapter=adapter, session_id=session_id)
    return app.run()


async def run_terminal_chat_async(
    runtime: KnowledgeRuntime,
    *,
    max_sources: int = 5,
    max_context_chars: int = 2_400,
    adapter: AgentAdapter | None = None,
    session_id: UUID | None = None,
) -> int:
    """Create the orchestrator and run the terminal REPL on an active event loop."""
    orchestrator = ContextOrchestrator(
        runtime.store,
        max_sources=max_sources,
        max_context_chars=max_context_chars,
    )
    app = TerminalApp(runtime, orchestrator, adapter=adapter, session_id=session_id)
    return await app.run_async()
