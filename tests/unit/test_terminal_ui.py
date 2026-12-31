"""Unit tests for the interactive terminal UI."""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

from lothyr_ai.context.runtime import open_knowledge_runtime
from lothyr_ai.core.agent import AgentMessage, AgentMessageRole
from lothyr_ai.orchestration.context_service import ContextOrchestrator
from lothyr_ai.ui.terminal import TerminalApp


class _FakeAdapter:
    async def send_message(self, message: AgentMessage) -> AgentMessage:
        return AgentMessage(
            message_id=uuid4(),
            session_id=message.session_id,
            role=AgentMessageRole.ASSISTANT,
            content=f"ECHO:{message.content}",
        )


class _InterruptingAdapter:
    """Adapter que levanta KeyboardInterrupt ao iniciar um turno."""

    async def send_message(self, message: AgentMessage) -> AgentMessage:
        raise KeyboardInterrupt()

    async def stream_events(self, session_id):  # type: ignore[no-untyped-def]
        if False:  # pragma: no cover - nunca alcançado
            yield None  # type: ignore[misc]


def test_terminal_commands_and_local_preview(tmp_path: Path) -> None:
    outputs: list[str] = []
    inputs = iter(
        [
            "/save adrs/0001.md | # ADR 1" + chr(10) + "Use terminal UI first.",
            "/notes",
            "/search terminal",
            "/read adrs/0001.md",
            "/sync",
            "/status",
            "terminal",
            "/quit",
        ]
    )

    with open_knowledge_runtime(
        vault_path=tmp_path / "vault",
        index_path=tmp_path / "cache" / "index.db",
    ) as runtime:
        orch = ContextOrchestrator(runtime.store)
        app = TerminalApp(
            runtime,
            orch,
            input_fn=lambda _: next(inputs),
            output_fn=outputs.append,
        )
        assert app.run() == 0

    joined = chr(10).join(outputs)
    assert "Salvo: adrs/0001.md" in joined
    assert "adrs/0001.md\tADR 1" in joined
    assert "agent: local-preview" in joined
    assert "[fontes: adrs/0001.md]" in joined
    assert "[Contexto do Vault]" in joined
    assert "Sessão encerrada." in joined


def test_terminal_dispatches_to_adapter_when_connected(tmp_path: Path) -> None:
    outputs: list[str] = []
    with open_knowledge_runtime(
        vault_path=tmp_path / "vault",
        index_path=tmp_path / "cache" / "index.db",
    ) as runtime:
        runtime.store.write_note("info.md", "# Info\nAdapter test note.\n")
        orch = ContextOrchestrator(runtime.store)
        app = TerminalApp(
            runtime,
            orch,
            adapter=_FakeAdapter(),  # type: ignore[arg-type]
            output_fn=outputs.append,
        )
        assert app.handle_line("Adapter") is True

    joined = chr(10).join(outputs)
    assert "[fontes: info.md]" in joined
    assert "ECHO:" in joined


def test_terminal_keyboard_interrupt_outside_turn_closes_cleanly(
    tmp_path: Path,
) -> None:
    """KeyboardInterrupt no input (fora de turno) encerra limpo sem traceback."""
    outputs: list[str] = []

    def input_fn(_prompt: str) -> str:
        raise KeyboardInterrupt()

    with open_knowledge_runtime(
        vault_path=tmp_path / "vault",
        index_path=tmp_path / "cache" / "index.db",
    ) as runtime:
        orch = ContextOrchestrator(runtime.store)
        app = TerminalApp(
            runtime,
            orch,
            input_fn=input_fn,
            output_fn=outputs.append,
        )
        # KeyboardInterrupt no input deve encerrar com código 0.
        assert app.run() == 0

    joined = chr(10).join(outputs)
    assert "Sessão encerrada." in joined


def test_terminal_keyboard_interrupt_during_turn_cancels_and_returns(
    tmp_path: Path,
) -> None:
    """KeyboardInterrupt durante um turno cancela ativamente e retorna vazio."""
    outputs: list[str] = []
    with open_knowledge_runtime(
        vault_path=tmp_path / "vault",
        index_path=tmp_path / "cache" / "index.db",
    ) as runtime:
        runtime.store.write_note("info.md", "# Info\nAdapter test note.\n")
        orch = ContextOrchestrator(runtime.store)
        app = TerminalApp(
            runtime,
            orch,
            adapter=_InterruptingAdapter(),  # type: ignore[arg-type]
            output_fn=outputs.append,
        )
        response, sources, already_streamed = asyncio.run(
            app._send_and_collect_async("qualquer coisa")
        )

    assert already_streamed is True
    assert response == ""
    assert sources == ()
    joined = chr(10).join(outputs)
    assert "[turno cancelado]" in joined
