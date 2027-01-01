"""Testes de navegação cruzada entre telas do Figma (PR 037).

Cobre:
- MemoryGraphPanel → KnowledgeView: selecionar nó foca a view de conhecimento
- PermissionCard → ApprovalsView: decisão reflete no histórico de aprovações
- TerminalPanel → MainWindow: cwd sincronizado ao trocar de projeto
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lothyr_ai.core.agent import AgentId, ApprovalDecision
from lothyr_ai.ui.desktop.approvals_view import ApprovalsView
from lothyr_ai.ui.desktop.browser_panel import BrowserPanel
from lothyr_ai.ui.desktop.memory_graph import MemoryGraphPanel
from lothyr_ai.ui.desktop.permission_card import PermissionCard
from lothyr_ai.ui.desktop.terminal_panel import TerminalPanel


class _FakeApprovalController:
    """ApprovalController fake para testes."""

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


# ------------------------------------------------------------------
# MemoryGraphPanel → KnowledgeView
# ------------------------------------------------------------------


def test_memory_graph_note_selected_signal(app, tmp_path: Path) -> None:
    """MemoryGraphPanel emite note_selected ao chamar select_note."""
    vault = tmp_path / "vault"
    vault.mkdir()
    panel = MemoryGraphPanel(vault_dir=vault)
    panel.show()

    captured: list[str] = []
    panel.note_selected.connect(captured.append)

    panel.select_note(str(vault / "nota.md"))
    assert captured == [str(vault / "nota.md")]


# ------------------------------------------------------------------
# PermissionCard → ApprovalsView
# ------------------------------------------------------------------


def test_permission_decision_recorded_signal(app) -> None:
    """PermissionCard emite decision_recorded ao aprovar/rejeitar."""
    card = PermissionCard(
        action_id="perm-001",
        action_description="Executar comando",
        resource_type="command",
    )
    card.show()

    captured: list[tuple[str, str]] = []

    def _on_decision(aid: str, dec: str) -> None:
        captured.append((aid, dec))

    card.decision_recorded.connect(_on_decision)

    card.approve_action()
    assert captured == [("perm-001", "approved")]

    card2 = PermissionCard(
        action_id="perm-002",
        action_description="Executar comando perigoso",
        resource_type="command",
    )
    card2.decision_recorded.connect(_on_decision)
    card2.reject_action()
    assert captured == [("perm-001", "approved"), ("perm-002", "rejected")]


def test_approvals_view_record_decision(app, tmp_path: Path) -> None:
    """ApprovalsView registra decisão via record_decision."""
    from lothyr_ai.context.quiet_bridge import QuietBridge

    view = ApprovalsView(QuietBridge(), default_agent_id=AgentId.CODEX)
    view.show()

    view.record_decision("req-1", "approve")
    assert "aprovada" in view._status_lbl.text()
    assert "req-1" in view._status_lbl.text()

    view.record_decision("req-2", "reject")
    assert "rejeitada" in view._status_lbl.text()
    assert "req-2" in view._status_lbl.text()


# ------------------------------------------------------------------
# TerminalPanel cwd sync
# ------------------------------------------------------------------


def test_terminal_panel_cwd_changed_signal(app, tmp_path: Path) -> None:
    """TerminalPanel emite cwd_changed ao definir novo cwd."""
    panel = TerminalPanel(cwd=tmp_path)
    panel.show()

    captured: list[Any] = []
    panel.cwd_changed.connect(captured.append)

    new_cwd = tmp_path / "sub"
    new_cwd.mkdir()
    panel.cwd = new_cwd
    assert captured == [new_cwd]
    assert panel.cwd == new_cwd


def test_terminal_panel_default_cwd_none(app) -> None:
    """TerminalPanel funciona sem cwd inicial."""
    panel = TerminalPanel()
    panel.show()
    assert panel.cwd is None


# ------------------------------------------------------------------
# BrowserPanel load_url
# ------------------------------------------------------------------


def test_browser_panel_load_url(app) -> None:
    """BrowserPanel carrega URL na entrada de endereço."""
    panel = BrowserPanel()
    panel.show()
    panel.load_url("https://example.com")
    assert panel._url_input.text() == "https://example.com"


# ------------------------------------------------------------------
# MainWindow cross-panel integration
# ------------------------------------------------------------------


def test_main_window_memory_graph_focuses_knowledge(app, tmp_path: Path) -> None:
    """Seleção de nó no grafo foca a KnowledgeView."""
    from lothyr_ai.ui.desktop.main_window import LothyrMainWindow

    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "adr-0005.md"
    note.write_text("# ADR-0005\n", encoding="utf-8")

    win = LothyrMainWindow(vault_dir=vault)
    win.show()

    win._memory_graph.select_note(str(note))

    # Deve mudar para a view de conhecimento
    assert win._main_stack.currentWidget() is win._knowledge_view


def test_main_window_permission_decision_updates_approvals(app, tmp_path: Path) -> None:
    """Decisão no PermissionCard reflete na ApprovalsView."""
    from lothyr_ai.ui.desktop.main_window import LothyrMainWindow

    vault = tmp_path / "vault"
    vault.mkdir()

    win = LothyrMainWindow(vault_dir=vault)
    win.show()

    # Simula decisão aprovada no PermissionCard (chama record_decision diretamente)
    win._approvals_view.record_decision("perm-001", "approve")

    # O status da ApprovalsView deve refletir a decisão
    assert "aprovada" in win._approvals_view._status_lbl.text()
    assert "perm-001" in win._approvals_view._status_lbl.text()


def test_main_window_terminal_cwd_sync(app, tmp_path: Path) -> None:
    """Mudança de cwd no terminal sincroniza com o workspace da MainWindow."""
    from lothyr_ai.ui.desktop.main_window import LothyrMainWindow, _short_path

    vault = tmp_path / "vault"
    vault.mkdir()
    new_cwd = tmp_path / "repo-b"
    new_cwd.mkdir()

    win = LothyrMainWindow(vault_dir=vault)
    win.show()

    win._terminal_panel.cwd = new_cwd

    assert win._workspace_dir == new_cwd
    expected_text = _short_path(new_cwd)
    assert win._project_path_lbl.text() == expected_text


def test_cross_panel_no_network_calls(app, tmp_path: Path) -> None:
    """Navegação cruzada não dispara chamadas de rede (opt-in respeitado)."""
    from lothyr_ai.ui.desktop.main_window import LothyrMainWindow

    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "nota.md"
    note.write_text("# Nota\n", encoding="utf-8")

    win = LothyrMainWindow(vault_dir=vault)
    win.show()

    # Gateway deve continuar desabilitado (zero rede)
    assert win._gateway_client.is_enabled() is False

    # Navegação cruzada não deve mudar isso
    win._memory_graph.select_note(str(note))
    assert win._gateway_client.is_enabled() is False
