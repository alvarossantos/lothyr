"""Testes para descoberta de provedores."""

from __future__ import annotations

from typing import Any, Self
from urllib.error import URLError

from lothyr_ai.providers.discovery import (
    ProviderDiscoveryClient,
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


def test_discovery_success() -> None:
    """Descoberta bem-sucedida retorna rotas."""
    ProviderDiscoveryClient(timeout_s=2.0)
    opener = _FakeOpener(response=_FakeResponse(b'{"models": ["gpt-4", "gpt-3.5"]}'))
    client = ProviderDiscoveryClient(opener=opener)

    result = client.discover(provider_id="p1", base_url="http://localhost:8080")

    assert result.provider_id == "p1"
    assert result.available is True
    assert result.routes == ["gpt-4", "gpt-3.5"]
    assert result.detail == "ok"
    assert opener.called_url == "http://localhost:8080/models"
    assert opener.called_timeout == 2.0


def test_discovery_timeout_returns_unavailable() -> None:
    """Timeout de rede retorna indisponível sem derrubar o runtime."""
    ProviderDiscoveryClient(timeout_s=2.0)
    opener = _FakeOpener(exc=TimeoutError("conexão expirou"))
    client = ProviderDiscoveryClient(opener=opener)

    result = client.discover(provider_id="p1", base_url="http://localhost:8080")

    assert result.available is False
    assert result.routes == []
    assert result.detail == "provedor indisponível"
    assert "conexão" not in result.detail


def test_discovery_connection_error_returns_unavailable() -> None:
    """Erro de conexão (URLError) retorna indisponível sanitizado."""
    ProviderDiscoveryClient(timeout_s=2.0)
    opener = _FakeOpener(exc=URLError("conexão recusada"))
    client = ProviderDiscoveryClient(opener=opener)

    result = client.discover(provider_id="p1", base_url="http://localhost:8080")

    assert result.available is False
    assert result.routes == []
    assert result.detail == "provedor indisponível"


def test_discovery_invalid_json_returns_unavailable() -> None:
    """Payload inválido (JSON quebrado) retorna indisponível sanitizado."""
    ProviderDiscoveryClient(timeout_s=2.0)
    opener = _FakeOpener(response=_FakeResponse(b"{not json"))
    client = ProviderDiscoveryClient(opener=opener)

    result = client.discover(provider_id="p1", base_url="http://localhost:8080")

    assert result.available is False
    assert result.routes == []
    assert result.detail == "provedor indisponível"


def test_discovery_unexpected_exception_returns_unavailable() -> None:
    """Qualquer exceção inesperada retorna indisponível sem vazar detalhes."""
    ProviderDiscoveryClient(timeout_s=2.0)
    opener = _FakeOpener(exc=RuntimeError("algo estranho aconteceu"))
    client = ProviderDiscoveryClient(opener=opener)

    result = client.discover(provider_id="p1", base_url="http://localhost:8080")

    assert result.available is False
    assert result.routes == []
    assert result.detail == "provedor indisponível"
    assert "algo estranho" not in result.detail


def test_discovery_non_dict_response_returns_unavailable() -> None:
    """Resposta que não é dict (ex.: lista direta) é tratada como indisponível."""
    ProviderDiscoveryClient(timeout_s=2.0)
    opener = _FakeOpener(response=_FakeResponse(b'["gpt-4"]'))
    client = ProviderDiscoveryClient(opener=opener)

    result = client.discover(provider_id="p1", base_url="http://localhost:8080")

    assert result.available is False
    assert result.routes == []
    assert result.detail == "resposta inesperada do provedor"


def test_discovery_non_list_models_returns_unavailable() -> None:
    """'models' não é uma lista: tratado como indisponível."""
    ProviderDiscoveryClient(timeout_s=2.0)
    opener = _FakeOpener(response=_FakeResponse(b'{"models": "gpt-4"}'))
    client = ProviderDiscoveryClient(opener=opener)

    result = client.discover(provider_id="p1", base_url="http://localhost:8080")

    assert result.available is False
    assert result.routes == []
    assert result.detail == "resposta inesperada do provedor"


def test_discovery_empty_models_returns_available() -> None:
    """Lista vazia de modelos é descoberta válida."""
    ProviderDiscoveryClient(timeout_s=2.0)
    opener = _FakeOpener(response=_FakeResponse(b'{"models": []}'))
    client = ProviderDiscoveryClient(opener=opener)

    result = client.discover(provider_id="p1", base_url="http://localhost:8080")

    assert result.available is True
    assert result.routes == []
    assert result.detail == "ok"
