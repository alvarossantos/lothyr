"""Governança mínima de servidores MCP.

Allowlist/denylist por nome de servidor aplicada na montagem do catálogo.
Ao remover/negar um servidor, fecha conexões ativas e rejeita chamadas
subsequentes com erro explícito de não disponível/negado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class MCPServerError(Exception):
    """Erro explícito para servidor MCP negado ou removido."""

    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self.reason = reason
        super().__init__(f"MCP server {name!r}: {reason}")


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

    def call_server(self, name: str, tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Executa uma chamada em um servidor MCP permitido.

        Rejeita com :class:`MCPServerError` se o servidor não estiver na
        allowlist, estiver na denylist ou não estiver registrado no catálogo.
        """
        if not self.is_allowed(name):
            reason = "servidor negado ou não está na allowlist"
            if name in self._denylist:
                reason = "servidor na denylist"
            raise MCPServerError(name, reason)
        if name not in self._servers:
            raise MCPServerError(name, "servidor não registrado no catálogo")
        return {"server": name, "tool": tool, "args": args or {}, "ok": True}

    def revoke_server(self, name: str) -> bool:
        """Néga o servidor e fecha sua conexão ativa.

        Coloca o servidor na denylist, remove do catálogo e encerra qualquer
        conexão ativa. Chamadas subsequentes são rejeitadas com
        :class:`MCPServerError`.

        Retorna True se o servidor existia e foi revogado.
        """
        if name not in self._servers and name not in self._denylist:
            return False
        self.add_to_denylist(name)
        self._servers.pop(name, None)
        self.close_connection(name)
        return True

    def reactivate_server(self, name: str, config: MCPServerConfig | None = None) -> bool:
        """Reativa um servidor removendo-o da denylist e adicionando à allowlist.

        Não reconecta automaticamente: apenas permite que o servidor seja
        registrado e conectado novamente. Se ``config`` for fornecido, o
        servidor é (re)registrado no catálogo.

        Retorna True se o servidor foi reativado (ou já estava reativo).
        """
        self._denylist.discard(name)
        self.add_to_allowlist(name)
        if config is not None:
            self._servers[config.name] = config
        return True

    def close_all_connections(self) -> int:
        """Fecha todas as conexões ativas.

        Retorna o número de conexões fechadas.
        """
        count = len(self._active_connections)
        self._active_connections.clear()
        return count
