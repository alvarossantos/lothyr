"""Registro e descoberta de provedores de modelo.

Desacoplado dos adapters de agente (Codex/OpenCode/Antigravity): provedores
são configurados declarativamente via :class:`ProviderCatalog` e credenciais
são resolvidas por referência (variável de ambiente ou secret store), nunca
em argv nem em logs.
"""

from __future__ import annotations

import os
import time

from lothyr_ai.providers.config import ProviderCatalog, ProviderConfig


class ProviderRegistry:
    """Registro de provedores com resolução de credenciais por referência."""

    def __init__(self, catalog: ProviderCatalog) -> None:
        self._catalog = catalog
        self._credential_cache: dict[str, tuple[float, str | None]] = {}
        self._cache_ttl_s: float = 300.0  # 5 minutos

    @property
    def catalog(self) -> ProviderCatalog:
        return self._catalog

    def get_credential(self, provider_id: str) -> str | None:
        """Resolve o valor bruto da credencial do provedor por referência.

        O valor bruto nunca deve ser gravado em logs nem passado como
        argumento de comando de linha. Use :meth:`get_masked_credential`
        para obter uma representação segura para diagnóstico.
        """
        provider = self._catalog.by_id(provider_id)
        if provider is None:
            return None

        # Verifica cache interno (com TTL)
        cached = self._credential_cache.get(provider_id)
        now = time.monotonic()
        if cached is not None and (now - cached[0]) < self._cache_ttl_s:
            return cached[1]

        # Resolve do ambiente / secret store
        if provider.env_var:
            value = os.environ.get(provider.env_var)
        elif provider.secret_ref:
            # Placeholder para integração futura com secret store.
            # Não implementa leitura direta de arquivo nem variável exposta.
            value = None
        else:
            value = None

        # Armazena no cache
        self._credential_cache[provider_id] = (now, value)
        return value

    def get_masked_credential(self, provider_id: str) -> str | None:
        """Retorna a credencial mascarada para uso em logs e diagnóstico.

        Nunca expõe o valor bruto: retorna apenas um marcador quando a
        credencial está presente, ou ``None`` quando não há credencial
        configurada.
        """
        if self.get_credential(provider_id) is None:
            return None
        return "***"

    def has_credential(self, provider_id: str) -> bool:
        """Retorna True se há uma credencial configurada para o provedor."""
        return self.get_credential(provider_id) is not None

    def discovery_enabled(self) -> tuple[str, ...]:
        """Retorna os ids dos provedores com descoberta de rotas habilitada."""
        return self._catalog.discovery_enabled_ids()

    def list_providers(self) -> tuple[ProviderConfig, ...]:
        """Retorna todos os provedores registrados."""
        return self._catalog.providers

    def invalidate_credential(self, provider_id: str) -> bool:
        """Invalida a entrada de cache de credencial do provedor.

        Útil após rotação de segredo ou alteração de variável de ambiente.
        Retorna True se o provedor existia e teve o cache invalidado.
        """
        if provider_id in self._credential_cache:
            del self._credential_cache[provider_id]
            return True
        return False

    def clear_all_credential_cache(self) -> int:
        """Limpa todo o cache de credenciais.

        Retorna o número de entradas removidas.
        """
        count = len(self._credential_cache)
        self._credential_cache.clear()
        return count
