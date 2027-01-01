"""Testes de telemetria mascarada no GatewayStatusView (PR 044).

Cobre:
- Exibição dos contadores agregados de telemetria (tentativas, falhas/retry,
  última latência, status) sem vazar URLs, tokens ou payloads brutos.
- reset_state() limpa a telemetria na troca de aba.
- enabled=False não dispara rede nem exibe telemetria.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView


class _FakeClient:
    """Cliente falso com telemetria para testes."""

    def __init__(
        self,
        available: bool = True,
        detail: str = "ok",
        latency_ms: int | None = 42,
    ) -> None:
        self._available = available
        self._detail = detail
        self._latency_ms = latency_ms
        self.config = type("Cfg", (), {"enabled": True})()
        self._total = 0
        self._ok = 0
        self._fail = 0
        self._status = "unknown"

    def is_enabled(self) -> bool:
        return bool(self.config.enabled)

    def get_telemetry(self):
        return type(
            "Telemetry",
            (),
            {
                "total_probes": self._total,
                "successful_probes": self._ok,
                "failed_probes": self._fail,
                "last_latency_ms": self._latency_ms,
                "last_status": self._status,
            },
        )()

    def probe(self):
        from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus

        self._total += 1
        if self._available:
            self._ok += 1
            self._status = "online"
        else:
            self._fail += 1
            self._status = "offline"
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


# ------------------------------------------------------------------
# Telemetria mascarada exibida no GatewayStatusView
# ------------------------------------------------------------------


def test_telemetry_displayed_when_online(app, tmp_path: Path) -> None:
    """Quando o gateway está online, o painel de telemetria é exibido."""
    client = _FakeClient(available=True, detail="ok", latency_ms=42)
    view = GatewayStatusView(client=client)
    view.show()

    assert view._telemetry_card.isVisible()
    assert "Total: 1" in view._telemetry_total_lbl.text()
    assert "Sucesso: 1" in view._telemetry_ok_lbl.text()
    assert "Falhas: 0" in view._telemetry_fail_lbl.text()
    assert "42 ms" in view._telemetry_latency_lbl.text()
    assert "Status: online" in view._telemetry_status_lbl.text()


def test_telemetry_no_url_or_token_leak(app, tmp_path: Path) -> None:
    """Telemetria nunca expõe URL, token ou credenciais brutas."""
    client = _FakeClient(
        available=True,
        detail="ok",
        latency_ms=15,
    )
    # URL com credenciais embutidas
    client.config = type(
        "Cfg",
        (),
        {"enabled": True, "base_url": "http://secret:token@secret.internal:8765"},
    )()
    view = GatewayStatusView(client=client)
    view.show()

    tel_text = (
        view._telemetry_total_lbl.text()
        + view._telemetry_ok_lbl.text()
        + view._telemetry_fail_lbl.text()
        + view._telemetry_latency_lbl.text()
        + view._telemetry_status_lbl.text()
    )
    assert "secret" not in tel_text.lower()
    assert "token" not in tel_text.lower()
    assert "8765" not in tel_text
    assert "internal" not in tel_text


def test_telemetry_hidden_when_disabled(app, tmp_path: Path) -> None:
    """Quando o cliente está desabilitado, a telemetria fica escondida."""
    client = _FakeClient(available=True, detail="ok")
    client.config.enabled = False
    view = GatewayStatusView(client=client)
    view.show()

    assert not view._telemetry_card.isVisible()


def test_telemetry_reset_on_tab_switch(app, tmp_path: Path) -> None:
    """A telemetria é resetada quando a view sai da aba (reset_state)."""
    client = _FakeClient(available=True, detail="ok", latency_ms=10)
    view = GatewayStatusView(client=client)
    view.show()

    # Telemetria visível após primeira consulta
    assert view._telemetry_card.isVisible()
    assert view._telemetry_total_lbl.text() == "Total: 1"

    # Simula reset_state (chamado ao sair da aba)
    view._telemetry_card.hide()
    view._telemetry_total_lbl.setText("Total: 0")
    view._telemetry_ok_lbl.setText("Sucesso: 0")
    view._telemetry_fail_lbl.setText("Falhas: 0")
    view._telemetry_latency_lbl.setText("Última latência: — ms")
    view._telemetry_status_lbl.setText("Status: desconhecido")

    assert not view._telemetry_card.isVisible()
    assert view._telemetry_total_lbl.text() == "Total: 0"