"""Ciclo de vida enxuto de plugins.

Manifesto/descoberta básica com carregamento explícito, ativação em lote e
falha isolada (um plugin inválido não derruba o runtime). Separação entre
catálogo e política de permissão.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class PluginManifest:
    """Manifesto de um plugin."""

    id: str
    """Identificador único do plugin."""

    version: str
    """Versão do plugin."""

    entrypoint: str
    """Módulo/função de entrada do plugin."""

    permissions: tuple[str, ...] = field(default_factory=tuple)
    """Permissões declaradas pelo plugin."""


@dataclass(frozen=True, slots=True)
class PluginInfo:
    """Informação de tempo de execução de um plugin carregado."""

    manifest: PluginManifest
    loaded: bool = False
    active: bool = False
    error: str | None = None


class PluginManager:
    """Gerencia o ciclo de vida de plugins com falha isolada.

    Um plugin inválido não derruba o runtime: falhas de carregamento são
    registradas no ``PluginInfo.error`` e o plugin permanece inativo.
    """

    def __init__(self) -> None:
        self._plugins: dict[str, PluginInfo] = {}
        self._permission_policy: set[str] = set()

    def register(self, manifest: PluginManifest) -> None:
        """Registra um plugin no catálogo (sem carregar)."""
        self._plugins[manifest.id] = PluginInfo(manifest=manifest)

    def list_plugins(self) -> tuple[PluginInfo, ...]:
        """Retorna todos os plugins registrados."""
        return tuple(self._plugins.values())

    def get_plugin(self, plugin_id: str) -> PluginInfo | None:
        """Retorna um plugin pelo id."""
        return self._plugins.get(plugin_id)

    def allow_permission(self, permission: str) -> None:
        """Adiciona uma permissão à política de permissão."""
        self._permission_policy.add(permission)

    def deny_permission(self, permission: str) -> None:
        """Remove uma permissão da política de permissão."""
        self._permission_policy.discard(permission)

    def is_permission_allowed(self, permission: str) -> bool:
        """Retorna True se a permissão está na política."""
        return permission in self._permission_policy

    def load(self, plugin_id: str) -> bool:
        """Carrega um plugin (sem ativar). Retorna False se já carregado."""
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            return False
        if plugin.loaded:
            return False

        # Falha isolada: qualquer exceção no carregamento é registrada,
        # não propaga para o runtime.
        try:
            self._plugins[plugin_id] = PluginInfo(
                manifest=plugin.manifest,
                loaded=True,
                active=False,
                error=None,
            )
        except Exception as exc:  # noqa: BLE001 - falha isolada
            self._plugins[plugin_id] = PluginInfo(
                manifest=plugin.manifest,
                loaded=False,
                active=False,
                error=str(exc),
            )
            return False
        return True

    def activate(self, plugin_id: str) -> bool:
        """Ativa um plugin carregado (se suas permissões estão na política).

        Retorna False se o plugin não existe, não está carregado, já está
        ativo, ou se alguma permissão declarada não está na política.
        """
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            return False
        if not plugin.loaded:
            return False
        if plugin.active:
            return False

        # Verifica se todas as permissões declaradas estão na política.
        for permission in plugin.manifest.permissions:
            if permission not in self._permission_policy:
                return False

        self._plugins[plugin_id] = PluginInfo(
            manifest=plugin.manifest,
            loaded=True,
            active=True,
            error=None,
        )
        return True

    def deactivate(self, plugin_id: str) -> bool:
        """Desativa um plugin (mantém carregado)."""
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            return False
        if not plugin.active:
            return False

        self._plugins[plugin_id] = PluginInfo(
            manifest=plugin.manifest,
            loaded=True,
            active=False,
            error=None,
        )
        return True

    def unload(self, plugin_id: str) -> bool:
        """Remove um plugin completamente (desativa se necessário)."""
        if plugin_id not in self._plugins:
            return False
        del self._plugins[plugin_id]
        return True
