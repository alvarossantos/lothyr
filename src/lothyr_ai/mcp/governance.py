"""Governança mínima de servidores MCP.

Allowlist/denylist por nome de servidor aplicada na montagem do catálogo.
Ao remover/negar um servidor, fecha conexões ativas e rejeita chamadas
subsequentes com erro explícito de não disponível/negado.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class MCPServerConfig:
    """Configuração de um servidor MCP."""

    name: str
    """Nome único do servidor MCP."""

    command: str
    """Comando para iniciar o servidor."""

    args: tuple[str, ...] = field(default_factory=tuple)
    """Argumentos da linha de comando."""

    env: dict[str, str] = field(default_factory=dict)
    """Variáveis de ambiente (não credenciais sensíveis)."""


class MCPGovernance:
    """Gerencia allowlist/denylist de servidores MCP com governança mínima.

    Servidores na denylist são rejeitados na montagem do catálogo. Servidores
    removidos/negados têm conexões ativas fechadas e chamadas subsequentes
    rejeitadas com erro explícito.
    """

    def __init__(self) -> None:
        self._allowlist: set[str] = set()
        self._denylist: set[str] = set()
        self._servers: dict[str, MCPServerConfig] = {}
        self._active_connections: set[str] = set()

    def add_to_allowlist(self, name: str) -> None:
        """Adiciona um servidor à allowlist."""
        self._allowlist.add(name)
        self._denylist.discard(name)

    def add_to_denylist(self, name: str) -> None:
        """Adiciona um servidor à denylist (negar acesso)."""
        self._denylist.add(name)
        self._allowlist.discard(name)
        # Fecha conexões ativas do servidor negado.
        self._active_connections.discard(name)

    def is_allowed(self, name: str) -> bool:
        """Retorna True se o servidor está na allowlist e não na denylist."""
        return name in self._allowlist and name not in self._denylist

    def register_server(self, config: MCPServerConfig) -> bool:
        """Registra um servidor MCP (apenas se na allowlist e não na denylist).

        Retorna False se o servidor não está na allowlist ou está na denylist.
        """
        if not self.is_allowed(config.name):
            return False
        self._servers[config.name] = config
        return True

    def list_servers(self) -> tuple[MCPServerConfig, ...]:
        """Retorna todos os servidores registrados."""
        return tuple(self._servers.values())

    def get_server(self, name: str) -> MCPServerConfig | None:
        """Retorna um servidor pelo nome."""
        return self._servers.get(name)

    def mark_connection_active(self, name: str) -> None:
        """Marca uma conexão ativa para um servidor."""
        if self.is_allowed(name):
            self._active_connections.add(name)

    def close_connection(self, name: str) -> bool:
        """Fecha a conexão ativa de um servidor (remover/negar)."""
        if name in self._active_connections:
            self._active_connections.discard(name)
            return True
        return False

    def remove_server(self, name: str) -> bool:
        """Remove um servidor do catálogo e fecha sua conexão ativa.

        Retorna True se o servidor existia e foi removido.
        """
        if name not in self._servers:
            return False
        del self._servers[name]
        self.close_connection(name)
        return True

    def has_active_connection(self, name: str) -> bool:
        """Retorna True se há uma conexão ativa para o servidor."""
        return name in self._active_connections

    def is_denied(self, name: str) -> bool:
        """Retorna True se o servidor está na denylist."""
        return name in self._denylist
