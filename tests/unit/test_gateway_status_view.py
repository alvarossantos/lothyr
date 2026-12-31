"""Testes para GatewayStatusView (status do Hermes Gateway)."""

from __future__ import annotations

import pytest

from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus
from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView


class _FakeClient:
    """Cliente falso para testes (não herda de HermesGatewayClient)."""

    def __init__(
        self,
        available: bool = True,
        detail: str = "ok",
        raise_on_probe: bool = False,
    ) -> None:
        self._available = available
        self._detail = detail
        self._raise_on_probe = raise_on_probe
        self.calls: int = 0
        # Simula a config do cliente real
        self.config = type("Cfg", (), {"enabled": True})()

    def is_enabled(self) -> bool:
        return self.config.enabled

    def probe(self):
        self.calls += 1
        if self._raise_on_probe:
            raise TimeoutError("conexão expirou")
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

    # __init__ já chamou _refresh() uma vez
    assert view._status_text.text() == "Online"
    assert view._detail_lbl.text() == "ok"
    assert not view._enable_hint.isVisible()
    assert view.retry_count() == 0
    assert client.calls == 1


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


def test_gateway_status_disabled_no_probe_calls(app) -> None:
    """Bridge desabilitado não chama probe (zero rede)."""
    client = _FakeClient(available=True, detail="ok")
    client.config.enabled = False
    view = GatewayStatusView(client=client)
    view.show()

    # __init__ não chama probe quando disabled
    assert client.calls == 0
    assert view.retry_count() == 0

    view.refresh()
    assert client.calls == 0, "probe() não deve ser chamado quando disabled"
    assert view.retry_count() == 0


def test_gateway_status_offline_timeout_increments_retry(app) -> None:
    """Gateway offline por timeout exibe 'Offline' e incrementa retry."""
    client = _FakeClient(available=False, detail="timeout")
    view = GatewayStatusView(client=client)
    view.show()

    # __init__ já chamou _refresh() uma vez
    assert view.retry_count() == 1
    assert view._status_text.text() == "Offline"
    assert "timeout" in view._detail_lbl.text().lower()

    # Chamada explícita de refresh incrementa
    view.refresh()
    assert view.retry_count() == 2


def test_gateway_status_offline_connection_error_increments_retry(app) -> None:
    """Gateway offline por erro de conexão exibe 'Offline' e incrementa retry."""
    client = _FakeClient(available=False, detail="conexão recusada")
    view = GatewayStatusView(client=client)
    view.show()

    assert view.retry_count() == 1
    assert view._status_text.text() == "Offline"

    view.refresh()
    assert view.retry_count() == 2


def test_gateway_status_offline_invalid_json_increments_retry(app) -> None:
    """Gateway offline por resposta inesperada exibe 'Offline' e incrementa retry."""
    client = _FakeClient(available=False, detail="resposta inesperada do gateway")
    view = GatewayStatusView(client=client)
    view.show()

    assert view.retry_count() == 1
    assert view._status_text.text() == "Offline"

    view.refresh()
    assert view.retry_count() == 2


def test_gateway_status_probe_exception_increments_retry(app) -> None:
    """Exceção inesperada no probe exibe 'Offline' e incrementa retry."""
    client = _FakeClient(available=True, detail="ok", raise_on_probe=True)
    view = GatewayStatusView(client=client)
    view.show()

    assert view.retry_count() == 1
    assert view._status_text.text() == "Offline"
    assert "Erro inesperado" in view._detail_lbl.text()

    view.refresh()
    assert view.retry_count() == 2


def test_gateway_status_retry_resets_online(app) -> None:
    """Após erro, voltar para online reseta o contador de retry."""
    client = _FakeClient(available=False, detail="timeout")
    view = GatewayStatusView(client=client)
    view.show()

    assert view._status_text.text() == "Offline"
    assert view.retry_count() == 1

    # Volta para online
    client._available = True
    view.refresh()

    assert view._status_text.text() == "Online"
    assert view.retry_count() == 0
    assert not view._retry_lbl.isVisible()


def test_gateway_status_retry_accumulates(app) -> None:
    """Tentativas consecutivas de erro acumulam no contador."""
    client = _FakeClient(available=False, detail="timeout")
    view = GatewayStatusView(client=client)
    view.show()

    # __init__ já conta 1
    assert view.retry_count() == 1

    view.refresh()
    assert view.retry_count() == 2

    view.refresh()
    assert view.retry_count() == 3
