"""Configuração declarativa de provedores de modelo.

Mantém provedores desacoplados dos adapters de agente (Codex/OpenCode/
Antigravity). Cada provedor é identificado por `id` e `kind`, com
credenciais resolvidas por referência (variável de ambiente ou secret
store), nunca em argv nem em logs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from lothyr_ai.config import CREDENTIAL_KEYS


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    """Configuração declarativa de um provedor de modelo."""

    id: str
    """Identificador único do provedor."""

    kind: str
    """Tipo do provedor (ex.: ``openai``, ``openrouter``, ``litellm``)."""

    base_url: str | None = None
    """URL base da API do provedor (opcional)."""

    discovery_enabled: bool = False
    """Se verdadeiro, permite sondagem automática de rotas do provedor.

    Default ``False``: nenhuma rota é descoberta sem consentimento explícito.
    """

    env_var: str | None = None
    """Nome da variável de ambiente que carrega a credencial do provedor."""

    secret_ref: str | None = None
    """Referência ao segredo no secret store (opcional, alternativa a env_var)."""

    extra: dict[str, Any] = field(default_factory=dict)
    """Campos adicionais específicos do provedor (não credenciais sensíveis)."""

    def __post_init__(self) -> None:
        if not self.env_var and not self.secret_ref:
            raise ValueError(
                f"Provider {self.id!r} must define either env_var or secret_ref"
            )
        if self.env_var and self.secret_ref:
            raise ValueError(
                f"Provider {self.id!r} must define only one of env_var or "
                "secret_ref, not both"
            )
        self._reject_literal_credentials()

    def _reject_literal_credentials(self) -> None:
        """Rejeita chaves de credencial sensíveis em ``extra``.

        Credenciais nunca devem ser armazenadas literalmente na configuração
        declarativa; devem ser resolvidas por referência (env_var / secret_ref).
        """
        for key in self.extra:
            if key.lower() in CREDENTIAL_KEYS:
                raise ValueError(
                    f"Provider {self.id!r} has sensitive key {key!r} in 'extra'. "
                    "Use env_var or secret_ref instead of storing credentials "
                    "in plain configuration."
                )


def load_providers(configs: list[dict[str, Any]]) -> ProviderCatalog:
    """Carrega e valida uma lista de configurações de provedores.

    Cada entrada deve conter pelo menos ``id`` e ``kind``. Chaves de
    credencial sensíveis em ``extra`` são rejeitadas.
    """
    providers: list[ProviderConfig] = []
    for cfg in configs:
        providers.append(
            ProviderConfig(
                id=cfg["id"],
                kind=cfg["kind"],
                base_url=cfg.get("base_url"),
                discovery_enabled=cfg.get("discovery_enabled", False),
                env_var=cfg.get("env_var"),
                secret_ref=cfg.get("secret_ref"),
                extra=cfg.get("extra", {}),
            )
        )
    return ProviderCatalog(providers=tuple(providers))


@dataclass(frozen=True, slots=True)
class ProviderCatalog:
    """Catálogo imutável de provedores configurados."""

    providers: tuple[ProviderConfig, ...] = field(default_factory=tuple)

    def by_id(self, provider_id: str) -> ProviderConfig | None:
        """Retorna o provedor pelo id, ou None se não existir."""
        for p in self.providers:
            if p.id == provider_id:
                return p
        return None

    def by_kind(self, kind: str) -> tuple[ProviderConfig, ...]:
        """Retorna todos os provedores de um determinado kind."""
        return tuple(p for p in self.providers if p.kind == kind)

    def discovery_enabled_ids(self) -> tuple[str, ...]:
        """Retorna os ids dos provedores com descoberta habilitada."""
        return tuple(p.id for p in self.providers if p.discovery_enabled)
