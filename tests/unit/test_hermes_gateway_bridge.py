"""Testes para a bridge Hermes Gateway v2 (fora do AgentManager ACP)."""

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
        self.called_method: str | None = None
        self.called_data: bytes | None = None

    def __call__(self, req: Any, timeout: float) -> Any:
        self.called_url = req.full_url if hasattr(req, "full_url") else str(req)
        self.called_timeout = timeout
        self.called_method = req.method if hasattr(req, "method") else None
        self.called_data = req.data if hasattr(req, "data") else None
        if self._exc is not None:
            raise self._exc
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


class _FakeResponse:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self._body = body
        self._status = status

    def read(self) -> bytes:
        return self._body

    def getcode(self) -> int:
        return self._status

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_disabled_client_never_touches_transport() -> None:
    """enabled=False não chama o transporte nem faz rede."""
    calls: list[str] = []

    def opener(req: Any, timeout: float) -> Any:
        calls.append(req.full_url if hasattr(req, "full_url") else str(req))
        raise AssertionError("transporte não deve ser chamado quando disabled")

    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=False)
    client = HermesGatewayClient(config, opener=opener)

    assert client.is_enabled() is False

    status = client.probe()
    assert status.available is False
    assert status.detail == "gateway desabilitado (opt-in)"
    assert status.payload is None

    status2 = client.call_gateway("tools/list")
    assert status2.available is False
    assert calls == []


def test_healthy_gateway_returns_available() -> None:
    """Gateway saudável retorna available=True com payload."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b'{"status": "ok", "version": "1.0"}'))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert client.is_enabled() is True
    assert status.available is True
    assert status.detail == "ok"
    assert status.payload is not None
    assert status.payload.status == "ok"
    assert status.payload.data == {"version": "1.0"}
    assert status.payload.raw_size > 0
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
    assert status.payload is None
    assert "conexão" not in status.detail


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
    assert status.detail == "resposta inesperada do gateway"


def test_unexpected_exception_returns_sanitized_error() -> None:
    """Qualquer exceção inesperada retorna erro sanitizado sem vazar detalhes."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(exc=RuntimeError("algo estranho aconteceu"))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "gateway indisponível"
    assert "algo estranho" not in status.detail


def test_status_not_ok_returns_unavailable() -> None:
    """Gateway responde 200 mas status diferente de 'ok' é indisponível."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b'{"status": "degraded"}'))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "resposta inesperada do gateway"


def test_non_dict_response_returns_unavailable() -> None:
    """Resposta que não é dict (ex.: lista direta) é tratada como indisponível."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b'["gpt-4"]'))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "resposta inesperada do gateway"


def test_5xx_returns_unavailable() -> None:
    """Código HTTP 5xx retorna indisponível sanitizado."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b'{"status": "ok"}', status=500))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert status.detail == "gateway indisponível"


def test_empty_models_returns_available() -> None:
    """Lista vazia de modelos/rotas é descoberta válida."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b'{"status": "ok", "models": []}'))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is True
    assert status.payload is not None
    assert status.payload.data == {}


def test_call_gateway_posts_and_parses() -> None:
    """call_gateway envia POST com payload e parseia resposta."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(response=_FakeResponse(b'{"status": "ok", "tools": ["list"]}'))
    client = HermesGatewayClient(config, opener=opener)

    status = client.call_gateway("tools/list", {"cursor": None})

    assert status.available is True
    assert status.detail == "ok"
    assert status.payload is not None
    assert status.payload.data == {}
    assert opener.called_method == "POST"
    assert opener.called_data is not None
    assert b'"cursor": null' in opener.called_data


def test_call_gateway_disabled_returns_unavailable() -> None:
    """call_gateway com enabled=False não chama transporte."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=False)
    client = HermesGatewayClient(config)

    status = client.call_gateway("tools/list")

    assert status.available is False
    assert status.detail == "gateway desabilitado (opt-in)"


def test_gateway_error_is_sanitized() -> None:
    """GatewayUnavailableError não vaza detalhes internos."""
    config = HermesGatewayConfig(base_url="http://localhost:8765", enabled=True)
    opener = _FakeOpener(exc=TimeoutError("conexão expirou"))
    client = HermesGatewayClient(config, opener=opener)

    status = client.probe()

    assert status.available is False
    assert "conexão" not in status.detail
    assert "expirou" not in status.detail
    assert status.detail == "gateway indisponível"
