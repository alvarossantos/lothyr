"""Unit tests for ContextOrchestrator."""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from lothyr_ai.context.fts_index import FTSIndex
from lothyr_ai.context.knowledge_store import KnowledgeStore
from lothyr_ai.core.agent import AgentMessage, AgentMessageRole
from lothyr_ai.orchestration.context_service import ContextOrchestrator


class _EchoAdapter:
    def __init__(self) -> None:
        self.received: list[AgentMessage] = []

    async def send_message(self, message: AgentMessage) -> AgentMessage:
        self.received.append(message)
        return AgentMessage(
            message_id=uuid4(),
            session_id=message.session_id,
            role=AgentMessageRole.ASSISTANT,
            content="resposta recebida",
        )


def test_build_context_uses_fts_and_respects_budget(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    with FTSIndex(tmp_path / "index.db") as index:
        store = KnowledgeStore(vault, fts_index=index)
        store.write_note("adrs/0001.md", "# ADR 1\nLOTHYR uses FTS5 for local search.\n")
        store.write_note("adrs/0002.md", "# ADR 2\nLOTHYR keeps state outside Markdown.\n")

        orch = ContextOrchestrator(store, max_sources=2, max_context_chars=80)
        enriched = orch.build_context("LOTHYR")

        assert enriched.sources
        assert len(enriched.sources) <= 2
        assert "[Contexto do Vault]" in enriched.prompt
        assert "[Pergunta]\nLOTHYR" in enriched.prompt


def test_build_context_falls_back_without_fts_index(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path / "vault")
    store.write_note("note.md", "# Fallback\nPlain text search works without FTS5.\n")

    orch = ContextOrchestrator(store)
    enriched = orch.build_context("Fallback")
    assert len(enriched.sources) == 1
    assert enriched.sources[0].path == "note.md"
    assert enriched.sources[0].score is None


def test_send_with_context_dispatches_enriched_agent_message(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    with FTSIndex(tmp_path / "index.db") as index:
        store = KnowledgeStore(vault, fts_index=index)
        store.write_note("arch.md", "# Architecture\nDecouple agents from filesystem.\n")

        orch = ContextOrchestrator(store)
        adapter = _EchoAdapter()
        session_id = uuid4()

        response, sources = asyncio.run(
            orch.send_with_context(adapter, "Architecture", session_id)  # type: ignore[arg-type]
        )

        assert response.content == "resposta recebida"
        assert len(sources) == 1
        assert len(adapter.received) == 1
        sent = adapter.received[0]
        assert sent.session_id == session_id
        assert sent.role == AgentMessageRole.USER
        assert sent.native_metadata == {"knowledge_sources": ("arch.md",)}
        assert "Decouple agents from filesystem." in str(sent.content)


def test_invalid_limits_raise(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    with pytest.raises(ValueError):
        ContextOrchestrator(store, max_sources=0)
    with pytest.raises(ValueError):
        ContextOrchestrator(store, max_context_chars=0)


def test_build_context_empty_vault_no_error(tmp_path: Path) -> None:
    """Vault vazio não deve gerar erro na inicialização nem na montagem."""
    store = KnowledgeStore(tmp_path / "vault")
    orch = ContextOrchestrator(store)
    enriched = orch.build_context("qualquer coisa")
    assert enriched.query == "qualquer coisa"
    assert enriched.prompt == "qualquer coisa"
    assert enriched.sources == ()


def test_build_context_nonexistent_vault(tmp_path: Path) -> None:
    """Caminho de vault que ainda não existe não deve falhar."""
    nonexistent = tmp_path / "nao_existe" / "vault"
    store = KnowledgeStore(nonexistent)
    orch = ContextOrchestrator(store)
    enriched = orch.build_context("qualquer coisa")
    assert enriched.sources == ()
    assert enriched.prompt == "qualquer coisa"


def test_build_context_outside_repo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Execução fora do diretório do repositório não deve quebrar o contexto."""
    monkeypatch.chdir(tmp_path)
    store = KnowledgeStore(tmp_path / "vault")
    store.write_note("note.md", "# Nota\nContexto local.\n")
    orch = ContextOrchestrator(store)
    enriched = orch.build_context("local")
    assert "local" in enriched.prompt.lower() or "Nota" in enriched.prompt
    assert enriched.sources
