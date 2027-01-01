"""Testes para KnowledgeView (página de notas do vault)."""

from __future__ import annotations

from pathlib import Path

import pytest

from lothyr_ai.context.knowledge_store import KnowledgeStore, KnowledgeStoreError
from lothyr_ai.ui.desktop.knowledge_view import KnowledgeView


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_knowledge_view_empty_state(tmp_path: Path, app) -> None:
    """Vault vazio exibe estado vazio."""
    store = KnowledgeStore(tmp_path / "vault")
    view = KnowledgeView(store)
    view.show()

    assert view._notes_list.count() == 0
    assert "Nenhuma nota encontrada" in view._state_view._title_lbl.text()


def test_knowledge_view_write_and_read(tmp_path: Path, app) -> None:
    """Escreve e lê uma nota."""
    store = KnowledgeStore(tmp_path / "vault")
    view = KnowledgeView(store)
    view.show()

    # Escreve uma nota
    store.write_note("note1.md", "# Título\nConteúdo da nota.")

    # Atualiza a view
    view.refresh()

    assert view._notes_list.count() == 1
    item = view._notes_list.item(0)
    assert item.text() == "Título"
    assert item.data(1) == "note1.md"


def test_knowledge_view_read_note_content(tmp_path: Path, app) -> None:
    """Lê o conteúdo de uma nota."""
    store = KnowledgeStore(tmp_path / "vault")
    store.write_note("note1.md", "# Título\nConteúdo da nota.")

    view = KnowledgeView(store)
    view.show()
    view.refresh()

    # Clica na nota
    item = view._notes_list.item(0)
    view._notes_list.setCurrentItem(item)
    view._on_note_clicked(item)

    assert view._content_text.isVisible()
    assert "Conteúdo da nota" in view._content_text.text()
    assert view._state_view.isHidden()


def test_knowledge_view_invalid_path_raises(tmp_path: Path, app) -> None:
    """Caminho inválido lança exceção."""
    store = KnowledgeStore(tmp_path / "vault")
    view = KnowledgeView(store)
    view.show()

    # Caminho que escapa da raiz lança erro
    with pytest.raises(KnowledgeStoreError):
        store.read_note("../escape.md")

    # Caminho absoluto lança erro
    with pytest.raises(KnowledgeStoreError):
        store.read_note("/etc/passwd.md")

    # Caminho vazio lança erro
    with pytest.raises(KnowledgeStoreError):
        store.read_note("")


def test_knowledge_view_store_error(monkeypatch, tmp_path: Path, app) -> None:
    """Erro no store exibe mensagem sanitizada."""
    store = KnowledgeStore(tmp_path / "vault")

    # Faz list_notes lançar erro

    def failing_list():
        raise KnowledgeStoreError("Erro de leitura do disco")

    store.list_notes = failing_list

    view = KnowledgeView(store)
    view.show()
    view.refresh()

    assert "Não foi possível listar notas" in view._state_view._title_lbl.text()
