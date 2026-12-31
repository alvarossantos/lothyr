"""Descoberta opt-in de rotas de provedores de modelo.

Oferece um cliente leve para consultar endpoints de descoberta de um
provedor (ex.: listagem de modelos, capacidades), com transporte
injetável para testes sem rede. A descoberta é desabilitada por
padrão (``discovery_enabled=False``) e só é executada quando o provedor
tem ``discovery_enabled=True``.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    """Resultado de uma descoberta de rotas de provedor."""

    provider_id: str
    """Identificador do provedor consultado."""

    available: bool
    """Se a descoberta foi bem-sucedida."""

    routes: list[str]
    """Lista de rotas descobertas (ex.: ["/models", "/capabilities"])."""

    detail: str | None = None
    """Detalhe sanitizado (sem URLs completas, credenciais ou payloads brutos)."""


class ProviderDiscoveryClient:
    """Cliente de descoberta de rotas de provedores com transporte injetável.

    Todas as chamadas fazem requisições HTTP GET para endpoints de
    descoberta. O transporte é injetável para permitir testes sem rede.
    """

    def __init__(
        self,
        *,
        opener: Any | None = None,
        timeout_s: float = 2.0,
    ) -> None:
        self._opener = opener or urllib.request.urlopen
        self._timeout_s = timeout_s

    def discover(
        self,
        provider_id: str,
        base_url: str,
    ) -> DiscoveryResult:
        """Executa a descoberta de rotas para um provedor.

        Faz uma requisição GET para ``{base_url}/models`` e interpreta a
        resposta. Qualquer falha (conexão, timeout, 401, JSON inválido)
        retorna um resultado sanitizado sem vazar URLs, credenciais ou
        payloads brutos.
        """
        url = base_url.rstrip("/") + "/models"
        req = urllib.request.Request(url)
        try:
            with self._opener(req, timeout=self._timeout_s) as resp:  # type: ignore[attr-defined]
                body = resp.read()
                status_code = resp.getcode()
                data = json.loads(body)
        except (OSError, urllib.error.URLError):
            return DiscoveryResult(
                provider_id=provider_id,
                available=False,
                routes=[],
                detail="provedor indisponível",
            )
        except (json.JSONDecodeError, ValueError):
            return DiscoveryResult(
                provider_id=provider_id,
                available=False,
                routes=[],
                detail="provedor indisponível",
            )
        except Exception:  # noqa: BLE001 - sanitizar qualquer falha inesperada
            return DiscoveryResult(
                provider_id=provider_id,
                available=False,
                routes=[],
                detail="provedor indisponível",
            )

        # Status HTTP de erro (4xx/5xx) é tratado como indisponível.
        if status_code >= 400:
            return DiscoveryResult(
                provider_id=provider_id,
                available=False,
                routes=[],
                detail="provedor indisponível",
            )

        if not isinstance(data, dict):
            return DiscoveryResult(
                provider_id=provider_id,
                available=False,
                routes=[],
                detail="resposta inesperada do provedor",
            )

        routes = data.get("models", [])
        if not isinstance(routes, list):
            return DiscoveryResult(
                provider_id=provider_id,
                available=False,
                routes=[],
                detail="resposta inesperada do provedor",
            )

        return DiscoveryResult(
            provider_id=provider_id,
            available=True,
            routes=[str(r) for r in routes],
            detail="ok",
        )
