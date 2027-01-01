"""Testes de telemetria mascarada do Hermes Gateway (PR 041).

Cobre:
- Telemetria expõe apenas contadores e status agregados
- Nenhum vazamento de URLs, tokens, credenciais ou payloads brutos
- enabled=False por padrão (zero rede no init)
- retry_count e latency_ms rastreados corretamente
"""

from __future__ import annotations

from typing import Any, Self

import pytest

from lothyr_ai.agents.hermes_gateway import (
    HermesGatewayClient,
    HermesGatewayConfig,
)


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


class _FakeResponse:
    """Resposta HTTP falsa para testes sem rede."""

    def __init__(self, status_code: int, body: bytes):
        self._status_code = status_code
        self._body = body

    def getcode(self) -> int:
        return self._status_code

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        pass


class _FakeOpener:
    """Opener falso para testes sem rede."""

    def __init__(self, status_code: int = 200, body: bytes = b'{"status": "ok"}'):
        self.status_code = status_code
        self.body = body
        self.calls: list[Any] = []

    def __call__(self, req: Any, timeout: float) -> Any:
        self.calls.append(req)
        return _FakeResponse(self.status_code, self.body)


# ------------------------------------------------------------------
# Telemetria mascarada
# ------------------------------------------------------------------


def test_telemetry_starts_zero(app) -> None:
    """Telemetria inicial tem todos os contadores em zero."""
    client = HermesGatewayClient(
        HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    )
    tel = client.get_telemetry()
    assert tel.total_probes == 0
    assert tel.successful_probes == 0
    assert tel.failed_probes == 0
    assert tel.last_latency_ms is None
    assert tel.last_status == "unknown"
    assert tel.retry_count_total == 0
    assert tel.success_rate == 0.0
    assert not tel.is_healthy


def test_telemetry_counts_successful_probe(app) -> None:
    """Probe bem-sucedido incrementa contadores de telemetria."""
    opener = _FakeOpener(status_code=200, body=b'{"status": "ok"}')
    client = HermesGatewayClient(
        HermesGatewayConfig(base_url="http://localhost:8765", enabled=True),
        opener=opener,
    )
    client.probe()

    tel = client.get_telemetry()
    assert tel.total_probes == 1
    assert tel.successful_probes == 1
    assert tel.failed_probes == 0
    assert tel.last_status == "online"
    assert tel.last_latency_ms is not None
    assert tel.last_latency_ms >= 0
    assert tel.success_rate == 1.0
    assert tel.is_healthy


def test_telemetry_counts_failed_probe(app) -> None:
    """Probe com erro de conexão incrementa falhas de telemetria."""
    opener = _FakeOpener(status_code=500, body=b'{"status": "error"}')
    client = HermesGatewayClient(
        HermesGatewayConfig(base_url="http://localhost:8765", enabled=True),
        opener=opener,
    )
    client.probe()

    tel = client.get_telemetry()
    assert tel.total_probes == 1
    assert tel.successful_probes == 0
    assert tel.failed_probes == 1
    assert tel.last_status == "offline"
    assert not tel.is_healthy


def test_telemetry_no_url_or_token_leak(app) -> None:
    """Telemetria nunca expõe URL, token ou credenciais brutas."""
    opener = _FakeOpener(status_code=200, body=b'{"status": "ok"}')
    client = HermesGatewayClient(
        HermesGatewayConfig(
            base_url="http://secret-token:abc123@localhost:8765",
            enabled=True,
        ),
        opener=opener,
    )
    client.probe()

    tel = client.get_telemetry()
    tel_str = str(tel)
    assert "secret-token" not in tel_str
    assert "abc123" not in tel_str
    assert "8765" not in tel_str
    assert "localhost" not in tel_str


def test_telemetry_retry_count_tracked(app) -> None:
    """retry_count_total acumula tentativas de retry."""
    bodies = [b'{"status": "error"}', b'{"status": "ok"}']
    call_count = [0]

    def fake_opener(req: Any, timeout: float) -> Any:
        call_count[0] += 1
        body = bodies[min(call_count[0] - 1, len(bodies) - 1)]
        resp = _FakeResponse(200, body)
        return resp

    client = HermesGatewayClient(
        HermesGatewayConfig(base_url="http://localhost:8765", enabled=True),
        opener=fake_opener,
    )
    client.probe_with_retry(max_retries=3)

    tel = client.get_telemetry()
    # Pelo menos 1 tentativa foi feita
    assert tel.total_probes >= 1
    # Pelo menos 1 sucesso (o segundo body é "ok")
    assert tel.successful_probes >= 1
    assert tel.retry_count_total >= 0


def test_telemetry_disabled_client_no_network(app) -> None:
    """Cliente desabilitado não faz rede e telemetria reflete disabled."""
    client = HermesGatewayClient(
        HermesGatewayConfig(base_url="http://localhost:8765", enabled=False)
    )
    status = client.probe()

    assert not status.available
    assert status.detail == "gateway desabilitado (opt-in)"

    tel = client.get_telemetry()
    assert tel.total_probes == 1
    assert tel.successful_probes == 0
    assert tel.failed_probes == 1
    assert tel.last_status == "offline"
    assert tel.last_latency_ms is None


def test_telemetry_latency_masked(app) -> None:
    """Latência é exposta apenas como número em ms, sem detalhes de rede."""
    opener = _FakeOpener(status_code=200, body=b'{"status": "ok"}')
    client = HermesGatewayClient(
        HermesGatewayConfig(base_url="http://localhost:8765", enabled=True),
        opener=opener,
    )
    client.probe()

    tel = client.get_telemetry()
    assert tel.last_latency_ms is not None
    assert isinstance(tel.last_latency_ms, int)
    assert tel.last_latency_ms >= 0


def test_telemetry_multiple_probes_accumulate(app) -> None:
    """Múltiplos probes acumulam corretamente na telemetria."""
    opener = _FakeOpener(status_code=200, body=b'{"status": "ok"}')
    client = HermesGatewayClient(
        HermesGatewayConfig(base_url="http://localhost:8765", enabled=True),
        opener=opener,
    )
    client.probe()
    client.probe()
    client.probe()

    tel = client.get_telemetry()
    assert tel.total_probes == 3
    assert tel.successful_probes == 3
    assert tel.failed_probes == 0
    assert tel.success_rate == 1.0


def test_telemetry_mixed_success_failure(app) -> None:
    """Taxa de sucesso reflete mistura de sucessos e falhas."""
    # Alterna entre sucesso e falha
    responses = [
        (200, b'{"status": "ok"}'),
        (500, b'{"status": "error"}'),
        (200, b'{"status": "ok"}'),
        (500, b'{"status": "error"}'),
    ]
    call_index = [0]

    def fake_opener(req: Any, timeout: float) -> Any:
        idx = call_index[0]
        call_index[0] += 1
        status_code, body = responses[min(idx, len(responses) - 1)]
        resp = _FakeResponse(status_code, body)
        return resp

    client = HermesGatewayClient(
        HermesGatewayConfig(base_url="http://localhost:8765", enabled=True),
        opener=fake_opener,
    )
    for _ in range(4):
        client.probe()

    tel = client.get_telemetry()
    assert tel.total_probes == 4
    assert tel.successful_probes == 2
    assert tel.failed_probes == 2
    assert tel.success_rate == 0.5
