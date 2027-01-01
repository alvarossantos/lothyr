"""Testes para ApprovalsView (aprovações pendentes)."""

from __future__ import annotations

from typing import Any

import pytest

from lothyr_ai.context.quiet_bridge import (
    QuietBridge,
    QuietCommandResult,
)
from lothyr_ai.ui.desktop.approvals_view import ApprovalsView


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


class _FakeQuietBridge:
    """Bridge falso simples para testes (não herda de QuietBridge)."""

    def __init__(self, available: bool = True, stdout: str = "") -> None:
        self._available = available
        self._stdout = stdout
        self.calls: list[tuple[str, tuple, dict]] = []

    def is_available(self) -> bool:
        return self._available

    def run(
        self,
        subcommand: str,
        args: tuple = (),
        **kwargs: Any,
    ):
        self.calls.append((subcommand, args, kwargs))
        return QuietCommandResult(
            subcommand=subcommand,
            returncode=0,
            stdout=self._stdout,
            stderr="",
        )


def test_approvals_view_disabled(app) -> None:
    """Bridge desabilitado exibe mensagem e desabilita botões."""
    bridge = QuietBridge()  # Sem executável disponível
    view = ApprovalsView(bridge=bridge)
    view.show()

    assert view._state_view._title_lbl.text() == "QuietBridge não está disponível."
    assert view._state_view.isVisible()
    assert view._approve_btn.isEnabled() is False
    assert view._deny_btn.isEnabled() is False


def test_approvals_view_no_pending(app) -> None:
    """Nenhuma aprovação pendente exibe mensagem vazia."""
    bridge = _FakeQuietBridge(available=True, stdout="")
    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    assert "Nenhuma aprovação pendente" in view._status_lbl.text()
    assert view._approvals_list.count() == 0


def test_approvals_view_with_pending(app) -> None:
    """Aprovações pendentes são listadas."""
    bridge = _FakeQuietBridge(available=True, stdout="req-001\nreq-002")
    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    assert view._approvals_list.count() == 2
    assert "2 aprovação(ões) pendente(s)" in view._status_lbl.text()


def test_approvals_view_approve(app) -> None:
    """Aprovar envia decisão via bridge."""
    bridge = _FakeQuietBridge(available=True, stdout="req-001")
    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    # Chama _send_decision diretamente com request_id conhecido
    view._send_decision("req-001", "approve")

    # Verifica que a chamada de respond foi feita (não necessariamente a última,
    # pois _refresh é chamado no final de _send_decision)
    assert ("approvals/respond", {"requestId": "req-001", "decision": "approve"}, {"check": True}) in bridge.calls


def test_approvals_view_deny(app) -> None:
    """Rejeitar envia decisão via bridge."""
    bridge = _FakeQuietBridge(available=True, stdout="req-001")
    view = ApprovalsView(bridge=bridge)
    view.show()
    view.refresh()

    view._send_decision("req-001", "deny")

    assert ("approvals/respond", {"requestId": "req-001", "decision": "deny"}, {"check": True}) in bridge.calls
