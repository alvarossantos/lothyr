"""Testes para GatewayStatusView (status do Hermes Gateway)."""

from __future__ import annotations

import pytest

from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus
from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView


class _FakeClient:
    """Cliente falso para testes (não herda de HermesGatewayClient)."""

    def __init__(self, available: bool = True, detail: str = "ok") -> None:
        self._available = available
        self._detail = detail
        self.calls: int = 0
        # Simula a config do cliente real
        self.config = type("Cfg", (), {"enabled": True})()

    def is_enabled(self) -> bool:
        return self.config.enabled

    def probe(self):
        self.calls += 1
        return HermesGatewayStatus(
            available=self._available,
            detail=self._detail,
        )


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_gateway_status_disabled(app) -> None:
    """Bridge desabilitado exibe 'Desabilitado'."""
    client = _FakeClient(available=True, detail="ok")
    client.config.enabled = False
    view = GatewayStatusView(client=client)
    view.show()

    assert view._status_text.text() == "Desabilitado"
    assert view._enable_hint.isVisible()


def test_gateway_status_online(app) -> None:
    """Gateway online exibe 'Online'."""
    client = _FakeClient(available=True, detail="ok")
    view = GatewayStatusView(client=client)
    view.show()
    view.refresh()

    assert view._status_text.text() == "Online"
    assert view._detail_lbl.text() == "ok"
    assert not view._enable_hint.isVisible()


def test_gateway_status_offline(app) -> None:
    """Gateway offline exibe 'Offline'."""
    client = _FakeClient(available=False, detail="timeout")
    view = GatewayStatusView(client=client)
    view.show()
    view.refresh()

    assert view._status_text.text() == "Offline"
    assert "timeout" in view._detail_lbl.text().lower() or "indisponível" in view._detail_lbl.text()


def test_gateway_status_refresh_updates(app) -> None:
    """Refresh atualiza o status."""
    client = _FakeClient(available=False, detail="erro")
    view = GatewayStatusView(client=client)
    view.show()

    # Estado inicial: offline
    assert view._status_text.text() == "Offline"

    # Muda para online e atualiza
    client._available = True
    view.refresh()

    assert view._status_text.text() == "Online"
