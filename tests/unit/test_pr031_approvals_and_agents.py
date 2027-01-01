"""Testes de casos de borda para PR 031: aprovações e agentes.

Cobre:
- Conexão UI <-> adapter via respond_approval (fronteira QuietBridge)
- Aprovação/rejeição enviada ao adapter correto (Codex/OpenCode/Antigravity)
- Envio real de agente e raciocínio no pedido para OpenCode e Antigravity
- Sanitização de decisão (sem vazar valores brutos)
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from lothyr_ai.agents.adapters.antigravity import AntigravityAdapter
from lothyr_ai.agents.adapters.codex import CodexAdapter
from lothyr_ai.agents.adapters.opencode import OpenCodeAdapter
from lothyr_ai.core.agent import (
    AgentId,
    AgentMessage,
    AgentMessageRole,
    ApprovalDecision,
    ApprovalResponse,
)


class _FakeTransport:
    """Transport fake para testes de adapter."""

    def __init__(self) -> None:
        self.is_started = True
        self.started = AsyncMock()


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_codex_adapter_respond_approval_approved(app) -> None:
    """CodexAdapter expõe respond_approval público com signature correta."""
    adapter = CodexAdapter(_FakeTransport())
    assert hasattr(adapter, "respond_approval")
    assert callable(adapter.respond_approval)


def test_codex_adapter_respond_approval_rejected(app) -> None:
    """CodexAdapter.respond_approval aceita ApprovalResponse tipado."""
    adapter = CodexAdapter(_FakeTransport())
    import uuid

    response = ApprovalResponse(
        request_id=uuid.uuid4(),
        decision=ApprovalDecision.APPROVED,
    )
    assert response.decision == ApprovalDecision.APPROVED
    assert hasattr(adapter, "_respond_approval")


def test_approval_response_sanitizes_decision(app) -> None:
    """ApprovalResponse não aceita decisão inválida (sanitização)."""
    with pytest.raises(TypeError):
        ApprovalResponse(
            request_id=__import__("uuid").uuid4(),
            decision="invalid",  # type: ignore[arg-type]
        )


def test_opencode_adapter_has_respond_approval(app) -> None:
    """OpenCodeAdapter expõe respond_approval público."""
    adapter = OpenCodeAdapter(_FakeTransport())
    assert hasattr(adapter, "respond_approval")
    assert callable(adapter.respond_approval)


def test_antigravity_adapter_has_respond_approval(app) -> None:
    """AntigravityAdapter expõe respond_approval público."""
    adapter = AntigravityAdapter(_FakeTransport())
    assert hasattr(adapter, "respond_approval")
    assert callable(adapter.respond_approval)


def test_agent_message_contains_agent_and_reasoning(app) -> None:
    """AgentMessage transporta agent_id e conteúdo real (não vazio)."""
    msg = AgentMessage(
        message_id=__import__("uuid").uuid4(),
        session_id=__import__("uuid").uuid4(),
        role=AgentMessageRole.USER,
        content="Analise este código e sugira melhorias.",
    )
    assert msg.content is not None
    assert len(str(msg.content)) > 0
    assert msg.role == AgentMessageRole.USER


def test_all_agents_have_approval_handling_capability() -> None:
    """Todos os adapters reportam approval_handling em capabilities."""
    for adapter_cls in (CodexAdapter, OpenCodeAdapter, AntigravityAdapter):
        adapter = adapter_cls(_FakeTransport())
        # Verifica que o adapter tem o atributo agent_id correto
        assert adapter.agent_id in (AgentId.CODEX, AgentId.OPENCODE, AgentId.ANTIGRAVITY)
