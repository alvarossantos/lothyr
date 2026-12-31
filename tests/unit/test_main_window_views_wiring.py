"""Teste mínimo de fumaça para wiring das 3 views na MainWindow.

Valida:
- Troca de páginas pelo QStackedWidget
- Preservação de estado ao voltar para uma view
- Ausência de chamadas de rede no init (opt-in respeitado)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from lothyr_ai.ui.desktop.main_window import LothyrMainWindow


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_views_wired_in_stack(app) -> None:
    """As 3 views estão no stack nos índices esperados."""
    win = LothyrMainWindow()
    win.show()

    assert win._main_stack.count() == 6
    assert win._main_stack.widget(win._VIEW_KNOWLEDGE) is win._knowledge_view
    assert win._main_stack.widget(win._VIEW_APPROVALS) is win._approvals_view
    assert win._main_stack.widget(win._VIEW_GATEWAY) is win._gateway_status_view


def test_navigate_to_views(app) -> None:
    """Troca de página muda o índice corrente do stack."""
    win = LothyrMainWindow()
    win.show()

    win._show_knowledge_view()
    assert win._main_stack.currentIndex() == win._VIEW_KNOWLEDGE

    win._show_approvals_view()
    assert win._main_stack.currentIndex() == win._VIEW_APPROVALS

    win._show_gateway_view()
    assert win._main_stack.currentIndex() == win._VIEW_GATEWAY

    win._show_knowledge_view()
    assert win._main_stack.currentIndex() == win._VIEW_KNOWLEDGE


def test_no_network_on_init(app) -> None:
    """O cliente do gateway inicia desabilitado (sem rede no init)."""
    win = LothyrMainWindow()
    win.show()

    assert win._gateway_client.is_enabled() is False


def test_knowledge_view_state_preserved(app, tmp_path: Path) -> None:
    """O estado da KnowledgeView é preservado ao navegar para fora e voltar."""
    win = LothyrMainWindow()
    win.show()

    # Escreve uma nota diretamente no store
    win._store.write_note("smoke.md", "# Smoke\nConteúdo de fumaça.")

    win._show_knowledge_view()
    win._knowledge_view.refresh()

    assert win._knowledge_view._notes_list.count() == 1

    # Sai da view e volta
    win._show_approvals_view()
    win._show_knowledge_view()

    assert win._knowledge_view._notes_list.count() == 1


def test_approvals_view_no_crash_when_disabled(app) -> None:
    """ApprovalsView não derruba a janela quando o bridge não está disponível."""
    win = LothyrMainWindow()
    win.show()

    win._show_approvals_view()
    assert win._main_stack.currentIndex() == win._VIEW_APPROVALS


def test_gateway_view_disabled_by_default(app) -> None:
    """GatewayStatusView exibe 'Desabilitado' por padrão (sem rede)."""
    win = LothyrMainWindow()
    win.show()

    win._show_gateway_view()
    assert win._gateway_status_view._status_text.text() == "Desabilitado"
    assert win._gateway_status_view._enable_hint.isVisible()
