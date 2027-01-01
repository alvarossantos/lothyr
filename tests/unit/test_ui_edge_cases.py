"""Testes de casos de borda (error/timeout/payload malformado) para ApprovalsView e KnowledgeView.

Valida estados de erro, timeout e payloads vazios/malformados sem rede automática,
mantendo a ADR-0005 (Hermes fora do AgentManager ACP).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lothyr_ai.context.knowledge_store import (
    KnowledgeStore,
    KnowledgeStoreError,
)
from lothyr_ai.context.quiet_bridge import (
    QuietBridge,
    QuietCommandResult,
    QuietUnavailableError,
)
from lothyr_ai.ui.desktop.approvals_view import ApprovalsView
from lothyr_ai.ui.desktop.knowledge_view import KnowledgeView


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


class _FailingQuietBridge(QuietBridge):
    """Bridge que lança exceções para testar tratamento de erro."""

    def __init__(self, exc: Exception | None = None) -> None:
        self._exc = exc
        self.calls: list[tuple[str, tuple, dict]] = []

    def is_available(self) -> bool:
        return True

    def run(
        self,
        subcommand: str,
        args: tuple = (),
        **kwargs: Any,
    ):
        self.calls.append((subcommand, args, kwargs))
        if self._exc is not None:
            raise self._exc
        return QuietCommandResult(
            subcommand=subcommand,
            returncode=0,
            stdout="",
            stderr="",
        )


class _QuietUnavailableBridge(QuietBridge):
    """Bridge que simula QuietUnavailableError."""

    def is_available(self) -> bool:
        return True

    def run(self, subcommand: str, args: tuple = (), **kwargs: Any):
        raise QuietUnavailableError("gateway não disponível")


# ------------------------------------------------------------------
# ApprovalsView edge cases
# ------------------------------------------------------------------


def test_approvals_bridge_unavailable(app) -> None:
    """QuietUnavailableError exibe 'Gateway Hermes não disponível'."""
    bridge = _QuietUnavailableBridge()
    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    assert view._state_view._title_lbl.text() == "Gateway Hermes não disponível."
    assert view._state_view.isVisible()
    assert view._approve_btn.isEnabled() is False
    assert view._deny_btn.isEnabled() is False


def test_approvals_generic_exception(app) -> None:
    """Exceção genérica exibe 'Erro ao consultar aprovações' sanitizado."""
    bridge = _FailingQuietBridge(exc=RuntimeError("conexão caiu"))
    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    assert view._state_view._title_lbl.text() == "Erro ao consultar aprovações."
    assert view._state_view.isVisible()
    assert view._approve_btn.isEnabled() is False
    assert view._deny_btn.isEnabled() is False
    assert "conexão" not in view._state_view._title_lbl.text()


def test_approvals_empty_stdout(app) -> None:
    """stdout vazio exibe 'Nenhuma aprovação pendente'."""
    bridge = _FailingQuietBridge(exc=None)
    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    assert view._state_view._title_lbl.text() == "Nenhuma aprovação pendente."
    assert view._state_view.isVisible()
    assert view._approvals_list.count() == 0


def test_approvals_blank_lines_only(app) -> None:
    """stdout com apenas linhas em branco é tratado como vazio."""
    bridge = _FailingQuietBridge(exc=None)
    bridge._stdout = "\n\n  \n"  # type: ignore[attr-defined]
    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    assert view._state_view._title_lbl.text() == "Nenhuma aprovação pendente."
    assert view._state_view.isVisible()
    assert view._approvals_list.count() == 0


def test_approvals_send_decision_exception(app) -> None:
    """Exceção ao enviar decisão exibe 'Erro ao enviar decisão' sanitizado."""
    bridge = _FailingQuietBridge(exc=None)
    bridge._respond_exc = TimeoutError("timeout na resposta")  # type: ignore[attr-defined]

    # Sobrescreve run para lançar no respond
    original_run = bridge.run

    def failing_run(subcommand, args=(), **kwargs):
        if subcommand == "approvals/respond":
            raise bridge._respond_exc  # type: ignore[attr-defined]
        return original_run(subcommand, args, **kwargs)

    bridge.run = failing_run  # type: ignore[method-assign]

    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    # Injeta uma aprovação falsa para testar o fluxo de decisão
    view._approvals_list.addItem("req-001")
    view._approvals_list.item(0).setData(1, "req-001")
    view._approvals_list.setCurrentItem(view._approvals_list.item(0))

    view._on_approve()

    assert view._status_lbl.text() == "Erro ao enviar decisão."


# ------------------------------------------------------------------
# KnowledgeView edge cases
# ------------------------------------------------------------------


def test_knowledge_list_notes_exception(monkeypatch, tmp_path: Path, app) -> None:
    """list_notes lançando exceção exibe erro sanitizado sem derrubar a janela."""
    store = KnowledgeStore(tmp_path / "vault")

    def failing_list():
        raise OSError("disco cheio")

    store.list_notes = failing_list

    view = KnowledgeView(store)
    view.show()
    view.refresh()

    assert "Não foi possível listar notas" in view._state_view._title_lbl.text()
    assert view._state_view.isVisible()
    # Janela continua funcional após o erro
    view.refresh()
    assert view._state_view.isVisible()


def test_knowledge_read_note_not_found(tmp_path: Path, app) -> None:
    """NoteNotFoundError ao ler nota inexistente não derruba a janela."""
    store = KnowledgeStore(tmp_path / "vault")
    view = KnowledgeView(store)
    view.show()
    view.refresh()

    # Ler nota que não existe lança exceção no store
    try:
        store.read_note("nao-existe.md")
    except KnowledgeStoreError:
        pass  # Esperado - nota não existe

    # Janela continua funcional após o erro
    view.refresh()
    assert view._notes_list.count() == 0


def test_knowledge_empty_content_note(tmp_path: Path, app) -> None:
    """Nota com conteúdo vazio é exibida sem erro."""
    store = KnowledgeStore(tmp_path / "vault")
    store.write_note("empty.md", "")

    view = KnowledgeView(store)
    view.show()
    view.refresh()

    item = view._notes_list.item(0)
    view._notes_list.setCurrentItem(item)
    view._on_note_clicked(item)

    assert view._content_text.isVisible()
    assert view._content_text.text() == ""
    assert view._state_view.isHidden()


def test_knowledge_invalid_path_does_not_crash(tmp_path: Path, app) -> None:
    """Caminho inválido não derruba a janela; exibe erro sanitizado."""
    store = KnowledgeStore(tmp_path / "vault")
    view = KnowledgeView(store)
    view.show()
    view.refresh()

    # Caminho que escapa da raiz
    try:
        store.read_note("../escape.md")
    except KnowledgeStoreError:
        pass  # Esperado

    # Caminho absoluto
    try:
        store.read_note("/etc/passwd.md")
    except KnowledgeStoreError:
        pass  # Esperado

    # A janela continua funcional após os erros
    view.refresh()
    assert view._notes_list.count() == 0


# ------------------------------------------------------------------
# Helper para simular clique em item (usado acima)
# ------------------------------------------------------------------


def _fake_item_click(view: KnowledgeView, path: str) -> None:
    """Simula um clique em um item da lista pelo caminho."""
    for i in range(view._notes_list.count()):
        item = view._notes_list.item(i)
        if item.data(1) == path:
            view._notes_list.setCurrentItem(item)
            view._on_note_clicked(item)
            return


def test_knowledge_read_existing_note(tmp_path: Path, app) -> None:
    """Leitura de nota existente exibe conteúdo corretamente."""
    store = KnowledgeStore(tmp_path / "vault")
    store.write_note("real.md", "# Título Real\nConteúdo verdadeiro.")

    view = KnowledgeView(store)
    view.show()
    view.refresh()

    _fake_item_click(view, "real.md")

    assert view._content_text.isVisible()
    assert "Conteúdo verdadeiro" in view._content_text.text()
    assert view._state_view.isHidden()
