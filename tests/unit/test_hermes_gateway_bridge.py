"""Testes para a bridge Hermes Gateway (fora do AgentManager ACP)."""

from __future__ import annotations

from typing import Any, Self
from urllib.error import URLError

from lothyr_ai.agents.hermes_gateway import (
    HermesGatewayClient,
    HermesGatewayConfig,
)


class _FakeOpener:
    """Transportador injetável para testes sem rede."""

    def __init__(self, response: Any = None, exc: Exception | None = None) -> None:
        self._response = response
        self._exc = exc
        self.called_url: str | None = None
        self.called_timeout: float | None = None

    def __call__(self, url: str, timeout: float) -> Any:
        self.called_url = url
        self.called_timeout = timeout
        if self._exc is not None:
            raise self._exc
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_disabled_client_never_touches_transport() -> None:
    """enabled=False não chama o transporte nem faz rede."""
    calls: list[str] = []

    def opener(url: str, timeout: float) -> Any:
        calls.append(url)
        raise AssertionError("transporte não deve ser chamado quando disabled")

    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=False)
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert client.is_enabled() is False
    assert status.available is False
    assert status.detail == "gateway desabilitado (opt-in)"
    assert calls == []


def test_healthy_gateway_returns_available() -> None:
    """Gateway saudável retorna available=True e detail='ok'."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b'{"status": "ok"}'))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert client.is_enabled() is True
    assert status.available is True
    assert status.detail == "ok"
    assert opener.called_url == "http://localhost:8765/health"
    assert opener.called_timeout == 2.0


def test_timeout_returns_sanitized_error() -> None:
    """Timeout de rede retorna erro sanitizado sem derrubar o runtime."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True, timeout_s=2.0)
    opener = _FakeOpener(exc=TimeoutError("conexão expirou"))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "gateway indisponível"
    assert "conexão" not in status.detail  # payload bruto não vaza


def test_connection_error_returns_sanitized_error() -> None:
    """Erro de conexão (URLError) retorna erro sanitizado."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(exc=URLError("conexão recusada"))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "gateway indisponível"


def test_invalid_json_returns_sanitized_error() -> None:
    """Payload inválido (JSON quebrado) retorna erro sanitizado."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b"{not json"))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "gateway indisponível"


def test_unexpected_exception_returns_sanitized_error() -> None:
    """Qualquer exceção inesperada retorna erro sanitizado, não vaza detalhes."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(exc=RuntimeError("algo estranho aconteceu"))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "gateway indisponível"
    assert "algo estranho" not in status.detail


def test_status_ok_but_bad_shape_returns_unavailable() -> None:
    """Gateway responde 200 mas sem status=ok é tratado como indisponível."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b'{"status": "degraded"}'))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "resposta inesperada do gateway"
