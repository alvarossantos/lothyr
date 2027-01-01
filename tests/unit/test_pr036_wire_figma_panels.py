"""Testes da PR 036: wiring dos painéis do Figma com vault isolation.

Cobre:
- ApprovalController: registro e recuperação de adapters por agent_id
- PermissionCard: fallback para callback direto sem controller
- MemoryGraphPanel: aceita vault_dir para isolamento em testes
- TerminalPanel: aceita cwd para execução isolada
- BrowserPanel: carrega URL na entrada de endereço
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from lothyr_ai.agents.manager import AgentManager
from lothyr_ai.core.agent import AgentId, ApprovalDecision
from lothyr_ai.orchestration.approval_controller import ApprovalController
from lothyr_ai.ui.desktop.browser_panel import BrowserPanel
from lothyr_ai.ui.desktop.memory_graph import MemoryGraphPanel
from lothyr_ai.ui.desktop.permission_card import PermissionCard
from lothyr_ai.ui.desktop.terminal_panel import TerminalPanel


class _FakeApprovalController:
    """ApprovalController fake para testes de PermissionCard."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ApprovalDecision]] = []

    async def respond_approval(
        self,
        *,
        request_id: Any,
        agent_id: Any,
        decision: ApprovalDecision,
        reason: str | None = None,
    ) -> None:
        self.calls.append((agent_id, decision))


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_approval_controller_register_adapter() -> None:
    """ApprovalController registra e recupera adapters por agent_id."""
    manager = AgentManager()
    controller = ApprovalController(manager)

    adapter = MagicMock()
    controller.register_adapter(AgentId.CODEX, adapter)
    assert controller.get_adapter(AgentId.CODEX) is adapter
    assert controller.get_adapter(AgentId.OPENCODE) is None


def test_approval_controller_available_agents() -> None:
    """available_agents retorna os agent_ids com adapter registrado."""
    manager = AgentManager()
    controller = ApprovalController(manager)

    controller.register_adapter(AgentId.CODEX, MagicMock())
    controller.register_adapter(AgentId.OPENCODE, MagicMock())

    agents = controller.available_agents()
    assert AgentId.CODEX in agents
    assert AgentId.OPENCODE in agents
    assert AgentId.ANTIGRAVITY not in agents


def test_permission_card_fallback_to_callback(app) -> None:
    """PermissionCard cai de volta para callback direto sem controller."""
    approved = []
    rejected = []
    card = PermissionCard(
        action_id="perm-test-3",
        action_description="Teste fallback",
        resource_type="command",
        on_approve=lambda aid: approved.append(aid),
        on_reject=lambda aid: rejected.append(aid),
    )
    card.approve_action()
    assert approved == ["perm-test-3"]
    assert rejected == []

    card.reject_action()
    assert rejected == ["perm-test-3"]


def test_memory_graph_panel_accepts_vault_dir(app, tmp_path: Path) -> None:
    """MemoryGraphPanel aceita vault_dir para isolamento em testes."""
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()

    panel = MemoryGraphPanel(vault_dir=vault_dir)
    panel.show()

    assert panel._graph._vault_dir == vault_dir


def test_terminal_panel_accepts_cwd(app, tmp_path: Path) -> None:
    """TerminalPanel aceita cwd para execução isolada."""
    panel = TerminalPanel(cwd=tmp_path)
    panel.show()

    assert panel._cwd == tmp_path
    assert panel._worker is None


def test_browser_panel_load_url(app) -> None:
    """BrowserPanel carrega URL na entrada de endereço."""
    panel = BrowserPanel()
    panel.show()
    panel.load_url("https://example.com")
    assert panel._url_input.text() == "https://example.com"


def test_memory_graph_panel_defaults_to_none_vault_dir(app) -> None:
    """MemoryGraphPanel funciona sem vault_dir (usa XDG default)."""
    panel = MemoryGraphPanel()
    panel.show()

    assert panel._graph._vault_dir is None


def test_terminal_panel_defaults_to_none_cwd(app) -> None:
    """TerminalPanel funciona sem cwd."""
    panel = TerminalPanel()
    panel.show()

    assert panel._cwd is None
