"""Registro e descoberta de provedores de modelo.

Desacoplado dos adapters de agente (Codex/OpenCode/Antigravity): provedores
são configurados declarativamente via :class:`ProviderCatalog` e credenciais
são resolvidas por referência (variável de ambiente ou secret store), nunca
em argv nem em logs.
"""

from __future__ import annotations

import os

from lothyr_ai.providers.config import ProviderCatalog, ProviderConfig


class ProviderRegistry:
    """Registro de provedores com resolução de credenciais por referência."""

    def __init__(self, catalog: ProviderCatalog) -> None:
        self._catalog = catalog

    @property
    def catalog(self) -> ProviderCatalog:
        return self._catalog

    def get_credential(self, provider_id: str) -> str | None:
        """Resolve a credencial do provedor por referência (env ou secret).

        Nunca retorna o valor bruto em logs nem argv; apenas a referência
        é exposta. O valor real deve ser consumido pelo caller de forma
        controlada.
        """
        provider = self._catalog.by_id(provider_id)
        if provider is None:
            return None
        if provider.env_var:
            return os.environ.get(provider.env_var)
        if provider.secret_ref:
            # Placeholder para integração futura com secret store.
            # Não implementa leitura direta de arquivo nem variável exposta.
            return None
        return None

    def has_credential(self, provider_id: str) -> bool:
        """Retorna True se há uma credencial configurada para o provedor."""
        return self.get_credential(provider_id) is not None

    def discovery_enabled(self) -> tuple[str, ...]:
        """Retorna os ids dos provedores com descoberta de rotas habilitada."""
        return self._catalog.discovery_enabled_ids()

    def list_providers(self) -> tuple[ProviderConfig, ...]:
        """Retorna todos os provedores registrados."""
        return self._catalog.providers
