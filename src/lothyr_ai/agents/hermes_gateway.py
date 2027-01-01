"""Bridge opcional para o Hermes Gateway (fora do AgentManager ACP).

O Hermes roda como serviço/gateway próprio (hermes-gateway.service), não como
subprocesso ACP gerenciado pelo AgentManager. Este módulo oferece um cliente
leve e opt-in para consultar saúde e fazer chamadas ao gateway local, sem
acoplar o Lifecycle do Hermes ao dos adapters de agente (Codex/OpenCode/
Antigravity).

Tudo aqui é opt-in (enabled=False por padrão) e nunca faz rede a menos que
explicitamente solicitado.
"""

from __future__ import annotations

import json
import time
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
    """Timeout curto para chamadas ao gateway."""

    enabled: bool = False
    """Se verdadeiro, permite chamar o gateway. Default desligado (modo seguro)."""


@dataclass(frozen=True, slots=True)
class HermesGatewayPayload:
    """Contrato tipado para payload de resposta do gateway."""

    status: str
    """Valor do campo ``status`` da resposta (ex.: ``ok``, ``error``, ``degraded``)."""

    data: dict[str, Any]
    """Payload decodificado do corpo da resposta (sem credenciais brutas)."""

    raw_size: int
    """Tamanho em bytes do corpo bruto recebido (útil para detecção de resposta
    truncada, sem expor o conteúdo)."""


@dataclass(frozen=True, slots=True)
class HermesGatewayStatus:
    """Resultado sanitizado de uma consulta ao gateway.

    Nunca vaza URLs completas, cabeçalhos, credenciais ou payloads brutos.
    """

    available: bool
    """True se o gateway respondeu com saúde (``status == ok``)."""

    detail: str | None = None
    """Detalhe sanitizado para diagnóstico (sem informações sensíveis)."""

    payload: HermesGatewayPayload | None = None
    """Payload decodificado, apenas quando ``available`` for True e o corpo
    estiver bem formado."""

    retry_count: int = 0
    """Número de tentativas de retry acumuladas. Zero quando não houve
    falha ou quando o cliente está desabilitado."""

    latency_ms: int | None = None
    """Latência da consulta em milissegundos (apenas quando disponível,
    sem expor URLs ou detalhes de rede)."""


@dataclass(frozen=True, slots=True)
class HermesGatewayTelemetry:
    """Snapshot de telemetria do Hermes Gateway.

    Expõe apenas contadores e status agregados, **sem** vazar URLs,
    tokens, credenciais ou payloads brutos. Todos os valores são
    seguros para exibição em logs e UI.
    """

    total_probes: int = 0
    """Número total de consultas (probes) realizadas."""

    successful_probes: int = 0
    """Número de consultas que retornaram disponível."""

    failed_probes: int = 0
    """Número de consultas que falharam."""

    last_latency_ms: int | None = None
    """Latência da última consulta em ms (None se nunca houve consulta
    bem-sucedida com medição de latência)."""

    last_status: str = "unknown"
    """Último status observado: 'unknown', 'online', 'offline',
    'disabled'."""

    retry_count_total: int = 0
    """Total de tentativas de retry acumuladas em todas as consultas."""

    @property
    def success_rate(self) -> float:
        """Taxa de sucesso entre 0.0 e 1.0 (0.0 se não houver consultas)."""
        if self.total_probes == 0:
            return 0.0
        return self.successful_probes / self.total_probes

    @property
    def is_healthy(self) -> bool:
        """True se a última consulta foi bem-sucedida."""
        return self.last_status == "online"


class HermesGatewayError(Exception):
    """Erro base do bridge Hermes Gateway."""


class GatewayUnavailableError(HermesGatewayError):
    """O gateway não está disponível (não responde, timeout ou erro de rede)."""


class GatewayProtocolError(HermesGatewayError):
    """O gateway respondeu, mas com corpo malformado ou inesperado."""

    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self.reason = reason
        super().__init__(f"Hermes gateway {name!r}: {reason}")


class HermesGatewayClient:
    """Cliente leve para o Hermes Gateway.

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
        self._telemetry = HermesGatewayTelemetry()

    def is_enabled(self) -> bool:
        """Retorna True se o cliente está habilitado para fazer requisições."""
        return bool(self.config.enabled)

    def get_telemetry(self) -> HermesGatewayTelemetry:
        """Retorna snapshot de telemetria do gateway.

        Os dados são seguros para exibição em logs e UI: nunca vazam
        URLs, tokens, credenciais ou payloads brutos.
        """
        return self._telemetry

    def _update_telemetry(
        self,
        *,
        available: bool,
        latency_ms: int | None = None,
        retry_count: int = 0,
    ) -> None:
        """Atualiza a telemetria interna após uma consulta."""
        self._telemetry = HermesGatewayTelemetry(
            total_probes=self._telemetry.total_probes + 1,
            successful_probes=self._telemetry.successful_probes + (1 if available else 0),
            failed_probes=self._telemetry.failed_probes + (0 if available else 1),
            last_latency_ms=latency_ms if available else self._telemetry.last_latency_ms,
            last_status="online" if available else "offline",
            retry_count_total=self._telemetry.retry_count_total + retry_count,
        )

    def probe(self) -> HermesGatewayStatus:
        """Consulta o healthcheck do gateway.

        Se ``enabled`` for False, retorna indisponível sem tentar rede.
        Qualquer falha (conexão, timeout, JSON inválido) retorna um status
        sanitizado sem vazar URLs, cabeçalhos ou payloads brutos.
        """
        if not self.config.enabled:
            self._update_telemetry(available=False, latency_ms=None)
            return HermesGatewayStatus(
                available=False,
                detail="gateway desabilitado (opt-in)",
            )

        start = time.monotonic()
        status = self.call_gateway("health")
        latency_ms = int((time.monotonic() - start) * 1000)
        self._update_telemetry(
            available=status.available,
            latency_ms=latency_ms if status.available else None,
            retry_count=status.retry_count,
        )
        return HermesGatewayStatus(
            available=status.available,
            detail=status.detail,
            payload=status.payload,
            retry_count=status.retry_count,
            latency_ms=latency_ms,
        )

    def probe_with_retry(
        self,
        max_retries: int = 3,
        base_delay_s: float = 0.5,
    ) -> HermesGatewayStatus:
        """Consulta o healthcheck com retry e backoff exponencial.

        Se ``enabled`` for False, retorna indisponível sem tentar rede.
        Em caso de falha, aguarda ``base_delay_s * 2^attempt`` segundos
        antes da próxima tentativa, até ``max_retries``.

        O campo ``retry_count`` do resultado indica quantas tentativas
        foram necessárias (0 se não houve falha).
        """
        if not self.config.enabled:
            self._update_telemetry(available=False, latency_ms=None)
            return HermesGatewayStatus(
                available=False,
                detail="gateway desabilitado (opt-in)",
                retry_count=0,
            )

        last_status: HermesGatewayStatus | None = None
        for attempt in range(max_retries + 1):
            start = time.monotonic()
            status = self.call_gateway("health")
            latency_ms = int((time.monotonic() - start) * 1000)
            last_status = status
            if status.available:
                self._update_telemetry(
                    available=True,
                    latency_ms=latency_ms,
                    retry_count=attempt,
                )
                return HermesGatewayStatus(
                    available=True,
                    detail=status.detail,
                    payload=status.payload,
                    retry_count=attempt,
                    latency_ms=latency_ms,
                )
            if attempt < max_retries:
                delay = base_delay_s * (2**attempt)
                time.sleep(delay)

        # Todas as tentativas falharam; retorna o último status com o
        # contador de retry completo.
        if last_status is not None:
            self._update_telemetry(
                available=False,
                latency_ms=None,
                retry_count=max_retries + 1,
            )
            return HermesGatewayStatus(
                available=False,
                detail=last_status.detail or "gateway indisponível",
                retry_count=max_retries + 1,
            )
        self._update_telemetry(
            available=False,
            latency_ms=None,
            retry_count=max_retries + 1,
        )
        return HermesGatewayStatus(
            available=False,
            detail="gateway indisponível",
            retry_count=max_retries + 1,
        )

    def call_gateway(
        self,
        endpoint: str,
        payload: dict[str, Any] | None = None,
    ) -> HermesGatewayStatus:
        """Faz uma chamada POST ao endpoint do gateway.

        Útil para operações além do healthcheck (ex.: ``/tools/list``,
        ``/models``). O corpo da requisição é enviado como JSON quando
        ``payload`` é fornecido.

        Regras de segurança:
        - Nunca grava o corpo da requisição nem da resposta em logs.
        - Retorna sempre um ``HermesGatewayStatus`` sanitizado; nunca levanta
          exceção não tratada para o caller.
        """
        if not self.config.enabled:
            return HermesGatewayStatus(
                available=False,
                detail="gateway desabilitado (opt-in)",
            )

        url = self.config.base_url.rstrip("/") + "/" + endpoint.lstrip("/")
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"} if data else {},
            method="POST" if data else "GET",
        )

        try:
            with self._opener(req, timeout=self.config.timeout_s) as resp:  # type: ignore[attr-defined]
                body = resp.read()
                status_code = resp.getcode()
        except (OSError, urllib.error.URLError):
            return HermesGatewayStatus(
                available=False,
                detail="gateway indisponível",
            )
        except (json.JSONDecodeError, ValueError):
            return HermesGatewayStatus(
                available=False,
                detail="resposta inesperada do gateway",
            )
        except Exception:  # noqa: BLE001 - sanitizar qualquer falha inesperada
            return HermesGatewayStatus(
                available=False,
                detail="gateway indisponível",
            )

        return self._parse_response(status_code, body)

    def _parse_response(
        self,
        status_code: int,
        body: bytes,
    ) -> HermesGatewayStatus:
        """Interpreta a resposta bruta do gateway de forma sanitizada."""
        # Status HTTP de erro de servidor (5xx) é tratado como indisponível.
        if 500 <= status_code < 600:
            return HermesGatewayStatus(
                available=False,
                detail="gateway indisponível",
            )

        # Tenta decodificar o corpo como JSON.
        try:
            data = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return HermesGatewayStatus(
                available=False,
                detail="resposta inesperada do gateway",
            )

        if not isinstance(data, dict):
            return HermesGatewayStatus(
                available=False,
                detail="resposta inesperada do gateway",
            )

        gateway_status = data.get("status")
        if gateway_status != "ok":
            return HermesGatewayStatus(
                available=False,
                detail="resposta inesperada do gateway",
            )

        # Extrai apenas campos conhecidos do payload, sem expor o brute.
        payload_data: dict[str, Any] = {}
        for key in ("version", "uptime", "capabilities"):
            if key in data and isinstance(data[key], (str, int, float, bool)):
                payload_data[key] = data[key]

        return HermesGatewayStatus(
            available=True,
            detail="ok",
            payload=HermesGatewayPayload(
                status=str(gateway_status),
                data=payload_data,
                raw_size=len(body),
            ),
        )
