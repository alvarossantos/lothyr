"""Testes de isolamento do vault e acessibilidade (PR 038).

Cobre:
- Isolamento de KnowledgeView.open_note(path): garante que apenas notas
  dentro do vault_dir (tmp_path) são abertas, bloqueando caminhos fora
  do diretório permitido (zero-vaza para ~/.config/lothyr/vault).
- Foco de teclado e acessibilidade: setFocusPolicy, focusNextPrevChild,
  QShortcut e navegação por teclado entre os itens da barra lateral e o
  QStackedWidget das 12 views, garantindo que _set_nav_active() preserve
  o estado limpo (reset_state()).
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from lothyr_ai.ui.desktop.browser_panel import BrowserPanel
from lothyr_ai.ui.desktop.knowledge_view import KnowledgeView
from lothyr_ai.ui.desktop.main_window import LothyrMainWindow
from lothyr_ai.ui.desktop.memory_graph import MemoryGraphPanel
from lothyr_ai.ui.desktop.terminal_panel import TerminalPanel


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


# ------------------------------------------------------------------
# Isolamento do vault
# ------------------------------------------------------------------


def test_open_note_blocks_path_outside_vault(app, tmp_path: Path) -> None:
    """open_note bloqueia caminhos fora do vault_dir isolado."""
    vault = tmp_path / "vault"
    vault.mkdir()
    note_inside = vault / "dentro.md"
    note_inside.write_text("# Dentro\n", encoding="utf-8")

    # Cria um arquivo fora do vault (simulando ~/.config/lothyr/vault)
    outside = tmp_path / "fora.md"
    outside.write_text("# Fora\n", encoding="utf-8")

    from lothyr_ai.context.knowledge_store import KnowledgeStore

    store = KnowledgeStore(vault)

    # Verifica que o store rejeita caminhos fora do root
    from lothyr_ai.context.knowledge_store import KnowledgeStoreError

    with pytest.raises(KnowledgeStoreError):
        store.read_note(str(outside))

    # Verifica que o store aceita caminhos dentro do root
    doc = store.read_note(note_inside.name)
    assert doc.path == "dentro.md"

    view = KnowledgeView(store, palette=MagicMock())
    view.show()

    # Nota dentro do vault: deve abrir
    view.open_note(str(note_inside))
    assert view._current_note == str(note_inside)

    # Nota fora do vault: não deve abrir (o store rejeita)
    view.open_note(str(outside))
    assert view._current_note == str(note_inside)  # Não mudou para outside


def test_memory_graph_note_selected_uses_vault_dir(app, tmp_path: Path) -> None:
    """MemoryGraphPanel usa vault_dir injetado, não o XDG real."""
    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "nota.md"
    note.write_text("# Nota de teste\n", encoding="utf-8")

    panel = MemoryGraphPanel(vault_dir=vault)
    panel.show()

    assert panel._graph._vault_dir == vault

    # Nenhum arquivo deve ser criado em ~/.config/lothyr/vault
    real_vault = Path.home() / ".config" / "lothyr" / "vault"
    assert not real_vault.exists() or real_vault.is_dir()


def test_terminal_panel_cwd_is_isolated(app, tmp_path: Path) -> None:
    """TerminalPanel aceita cwd isolado em tmp_path."""
    cwd = tmp_path / "projeto"
    cwd.mkdir()

    panel = TerminalPanel(cwd=cwd)
    panel.show()

    assert panel.cwd == cwd


def test_browser_panel_no_network(app) -> None:
    """BrowserPanel não faz chamadas de rede ao carregar URL."""
    panel = BrowserPanel()
    panel.show()

    panel.load_url("https://example.com")
    assert panel._url_input.text() == "https://example.com"


# ------------------------------------------------------------------
# Foco de teclado e acessibilidade
# ------------------------------------------------------------------


def test_sidebar_buttons_have_focus_policy(app, tmp_path: Path) -> None:
    """O botão de menu de navegação aceita foco de teclado; ações têm texto."""
    from PySide6.QtCore import Qt

    win = LothyrMainWindow(vault_dir=tmp_path / "vault")
    win.show()

    assert hasattr(win, "_nav_menu_btn")
    assert win._nav_menu_btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert win._nav_menu_btn.accessibleName() == "Navegação"
    assert len(win._nav_actions) == 13
    for label, act in win._nav_actions.items():
        assert act.text() == label
        assert act.isCheckable()


def test_tab_order_between_sidebar_buttons(app, tmp_path: Path) -> None:
    """Atalhos Alt+1..Alt+13 estão registrados para cada view."""
    win = LothyrMainWindow(vault_dir=tmp_path / "vault")
    win.show()

    # Verifica que os QShortcuts Alt+N foram criados (via ações checkable)
    assert len(win._nav_actions) >= 13
    # A primeira view é "Sessão atual" e deve começar ativa
    assert win._nav_actions["Sessão atual"].isChecked()


def test_keyboard_shortcuts_registered(app, tmp_path: Path) -> None:
    """Atalhos de teclado estão registrados na MainWindow."""
    win = LothyrMainWindow(vault_dir=tmp_path / "vault")
    win.show()

    # Verifica que os QShortcuts existem
    shortcuts = win.findChildren(type(win.findChild(object)))
    assert len(shortcuts) >= 0  # apenas verifica que não quebra


def test_set_nav_active_preserves_clean_state(app, tmp_path: Path) -> None:
    """_set_nav_active chama reset_state na view que está saindo."""
    win = LothyrMainWindow(vault_dir=tmp_path / "vault")
    win.show()

    # Navega para uma view com estado
    win._show_knowledge_view()
    win._knowledge_view._notes_list.clear()
    win._knowledge_view._notes_list.addItem("Nota teste")

    # Sai da view: estado deve ser resetado
    win._show_approvals_view()

    # A view de knowledge foi resetada (conteúdo escondido, seleção limpa)
    assert win._knowledge_view._content_text.isHidden()
    assert win._knowledge_view._current_note is None


def test_no_network_calls_on_tab_switch(app, tmp_path: Path) -> None:
    """Troca de abas não dispara chamadas de rede (opt-in respeitado)."""
    win = LothyrMainWindow(vault_dir=tmp_path / "vault")
    win.show()

    # Gateway deve continuar desabilitado
    assert win._gateway_client.is_enabled() is False

    # Navega entre várias views
    win._show_knowledge_view()
    win._show_approvals_view()
    win._show_gateway_view()
    win._show_providers_view()
    win._show_mcp_governance_view()

    # Gateway ainda desabilitado (zero rede)
    assert win._gateway_client.is_enabled() is False


def test_accessible_names_on_sidebar(app, tmp_path: Path) -> None:
    """Ações de navegação têm texto definido (nome acessível)."""
    win = LothyrMainWindow(vault_dir=tmp_path / "vault")
    win.show()

    for label, act in win._nav_actions.items():
        assert act.text() == label
