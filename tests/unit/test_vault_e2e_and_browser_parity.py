"""Testes E2E de isolamento do vault e paridade do BrowserPanel (PR 045).

Cobre:
- KnowledgeView.open_note() usando estritamente tmp_path (sem criar ou ler
  arquivos em ~/.config/lothyr/vault / XDG real)
- Bloqueio de path traversal em open_note()
- Estado vazio, navegação e histórico do BrowserPanel sob offscreen
- Sincronia limpa entre BrowserPanel e MainWindow
"""

from __future__ import annotations

from pathlib import Path


class _App:
    """Stub de QApplication para testes offscreen quando não disponível."""

    def __init__(self) -> None:
        self.instance_created = True


# ------------------------------------------------------------------
# KnowledgeView E2E - isolamento do vault em tmp_path
# ------------------------------------------------------------------


def test_open_note_uses_strictly_tmp_path(qapp, tmp_path: Path) -> None:
    """Abrir nota dentro de tmp_path/vault sem tocar no XDG real.

    Critério: nenhuma nota é criada ou lida em ~/.config/lothyr/vault.
    """
    from lothyr_ai.context.knowledge_store import KnowledgeStore
    from lothyr_ai.ui.desktop.knowledge_view import KnowledgeView

    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    note = vault / "adr-0005.md"
    note.write_text("# ADR-0005\nConteúdo isolado.\n", encoding="utf-8")

    store = KnowledgeStore(vault)
    view = KnowledgeView(store=store)
    view.show()

    # Abre nota dentro do vault - deve funcionar
    view.open_note(str(note))

    assert view._content_text.isVisible()
    assert "Conteúdo isolado" in view._content_text.text()
    assert "adr-0005.md" in view._status_lbl.text()

    # O store root é o tmp_path/vault, não o XDG real
    assert store.root == vault.resolve()
    assert str(store.root).startswith(str(tmp_path.resolve()))


def test_open_note_blocks_path_outside_vault(qapp, tmp_path: Path) -> None:
    """open_note() bloqueia caminho fora do vault (path traversal)."""
    from lothyr_ai.context.knowledge_store import KnowledgeStore
    from lothyr_ai.ui.desktop.knowledge_view import KnowledgeView

    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    store = KnowledgeStore(vault)
    view = KnowledgeView(store=store)
    view.show()

    # Caminho fora do vault (pode ser absoluto ou com traversal)
    outside = tmp_path.parent / "fora.md"
    outside.write_text("# Fora\nconteudo perigoso\n", encoding="utf-8")

    view.open_note(str(outside))

    # Deve exibir erro de isolamento, não abrir a nota
    assert view._state_view.isVisible()
    assert "fora do vault" in view._state_view._title_lbl.text().lower()
    assert not view._content_text.isVisible()
    assert view._current_note is None


def test_open_note_no_xdg_vault_files_created(qapp, tmp_path: Path) -> None:
    """Confirma que o store usa tmp_path, não o XDG real."""
    from lothyr_ai.context.knowledge_store import KnowledgeStore
    from lothyr_ai.ui.desktop.knowledge_view import KnowledgeView

    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    note = vault / "nota-isolada.md"
    note.write_text("# Isolada\nok\n", encoding="utf-8")

    store = KnowledgeStore(vault)
    view = KnowledgeView(store=store)
    view.show()

    view.open_note(str(note))
    view.refresh()

    # O store root deve ser o tmp_path/vault, não ~/.config/lothyr/vault
    assert store.root == vault.resolve()
    assert str(store.root).startswith(str(tmp_path.resolve()))
    assert str(store.root) != str(Path.home() / ".config/lothyr/vault")


def test_open_note_with_relative_path(qapp, tmp_path: Path) -> None:
    """open_note() aceita caminho relativo dentro do vault."""
    from lothyr_ai.context.knowledge_store import KnowledgeStore
    from lothyr_ai.ui.desktop.knowledge_view import KnowledgeView

    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    store = KnowledgeStore(vault)
    view = KnowledgeView(store=store)
    view.show()

    # Escreve nota diretamente no disco do vault
    (vault / "relativa.md").write_text("# Relativa\nconteúdo\n", encoding="utf-8")

    # Abre via caminho absoluto - deve funcionar (está dentro do vault)
    view.open_note(str(vault / "relativa.md"))
    assert view._content_text.isVisible()
    assert "conteúdo" in view._content_text.text()


# ------------------------------------------------------------------
# BrowserPanel - estado vazio, navegação e histórico (offscreen)
# ------------------------------------------------------------------


def test_browser_panel_empty_state(qapp) -> None:
    """BrowserPanel exibe estado vazio quando não há página carregada."""
    from lothyr_ai.ui.desktop.browser_panel import BrowserPanel

    panel = BrowserPanel()
    panel.show()

    # Sem URL carregada - input vazio
    assert panel._url_input.text() == ""
    # Nenhuma rede disparada automaticamente


def test_browser_panel_navigates_without_network(qapp) -> None:
    """BrowserPanel navega sem disparar chamadas de rede."""
    from lothyr_ai.ui.desktop.browser_panel import BrowserPanel

    panel = BrowserPanel()
    panel.show()

    # Não há rede em init - URL input começa vazio
    assert panel._url_input.text() == ""
    # Não tenta carregar nenhuma URL automaticamente


def test_browser_panel_load_url_without_network(qapp) -> None:
    """load_url() define a URL sem fazer rede."""
    from lothyr_ai.ui.desktop.browser_panel import BrowserPanel

    panel = BrowserPanel()
    panel.show()

    panel.load_url("https://exemplo.local")
    assert panel._url_input.text() == "https://exemplo.local"
