"""Bridge opcional para o Hermes Gateway (fora do AgentManager ACP).

O Hermes roda como serviço/gateway próprio (hermes-gateway.service), não como
subprocesso ACP gerenciado pelo AgentManager. Este módulo oferece um cliente
leve e opt-in para consultar saúde/status do gateway local, sem acoplar o
Lifecycle do Hermes ao dos adapters de agente (Codex/OpenCode/Antigravity).

Tudo aqui é opt-in (enabled=False por padrão) e nunca faz rede a menos que
explicitamente solicitado.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class HermesGatewayConfig:
    """Configuração do cliente do Hermes Gateway.

    enabled=False por padrão: o cliente nunca toca na rede a menos que seja
    explicitamente ativado.
    """

    base_url: str
    """URL base do Hermes Gateway (ex.: http://localhost:8765)."""

    timeout_s: float = 2.0
    """Timeout curto para chamadas de healthcheck."""

    enabled: bool = False
    """Se verdadeiro, permite chamar o gateway. Default desligado (modo seguro)."""


@dataclass(frozen=True, slots=True)
class HermesGatewayStatus:
    """Resultado sanitizado de uma consulta ao gateway."""

    available: bool
    """True se o gateway respondeu com saúde."""

    detail: str | None = None
    """Detalhe sanitizado (sem URLs completas, credenciais ou payloads brutos)."""


class HermesGatewayError(Exception):
    """Erro base do bridge Hermes Gateway."""


class GatewayUnavailableError(HermesGatewayError):
    """O gateway não está disponível (não responde, timeout ou erro de rede)."""


class HermesGatewayClient:
    """Cliente leve para o Hermes App Server Gateway.

    Todas as chamadas são opt-in (precisam de ``config.enabled=True``) e usam
    transporte injetável para testes sem rede.
    """

    def __init__(
        self,
        config: HermesGatewayConfig,
        *,
        opener: Any | None = None,
    ) -> None:
        self.config = config
        self._opener = opener or urllib.request.urlopen

    def is_enabled(self) -> bool:
        """Retorna True se o cliente está habilitado para fazer requisições."""
        return bool(self.config.enabled)

    def probe(self) -> HermesGatewayStatus:
        """Consulta o healthcheck do gateway.

        Se ``enabled`` for False, retorna indisponível sem tentar rede.
        Qualquer falha (conexão, timeout, JSON inválido) retorna um status
        sanitizado sem vazar URLs, cabeçalhos ou payloads brutos.
        """
        if not self.config.enabled:
            return HermesGatewayStatus(
                available=False,
                detail="gateway desabilitado (opt-in)",
            )

        url = self.config.base_url.rstrip("/") + "/health"
        try:
            with self._opener(url, timeout=self.config.timeout_s) as resp:  # type: ignore[attr-defined]
                body = resp.read()
                data = json.loads(body)
        except (OSError, urllib.error.URLError, json.JSONDecodeError):
            return HermesGatewayStatus(
                available=False,
                detail="gateway indisponível",
            )
        except Exception:  # noqa: BLE001 - sanitizar qualquer falha inesperada
            return HermesGatewayStatus(
                available=False,
                detail="gateway indisponível",
            )

        if isinstance(data, dict) and data.get("status") == "ok":
            return HermesGatewayStatus(available=True, detail="ok")
        return HermesGatewayStatus(
            available=False,
            detail="resposta inesperada do gateway",
        )
