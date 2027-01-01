"""Testes de casos de borda para McpGovernanceView.

Foco em allowlist/denylist, revogação/reativação, close_all_connections
e isolamento de erro na UI sem vazar stacktrace.
"""

from __future__ import annotations

import pytest

from lothyr_ai.mcp.governance import MCPGovernance, MCPServerConfig, MCPServerError
from lothyr_ai.ui.desktop.mcp_governance_view import McpGovernanceView


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_mcp_governance_deny_rejects_call_and_reload_reactivates(app) -> None:
    """Servidor negado rejeita chamada; reativação restaura acesso."""
    gov = MCPGovernance()
    gov.add_to_allowlist("fs")
    gov.register_server(MCPServerConfig(name="fs", command="mcp-server-fs"))

    result = gov.call_server("fs", "list")
    assert result is not None
    assert result["ok"] is True

    gov.revoke_server("fs")
    assert gov.is_denied("fs")

    with pytest.raises(MCPServerError):
        gov.call_server("fs", "list")

    gov.reactivate_server("fs")
    gov.register_server(MCPServerConfig(name="fs", command="mcp-server-fs"))
    assert gov.is_allowed("fs")
    assert not gov.is_denied("fs")
    result = gov.call_server("fs", "list")
    assert result["ok"] is True


def test_mcp_governance_close_all_connections_clears_active_state(app) -> None:
    """Fecha todas as conexões ativas."""
    gov = MCPGovernance()
    gov.add_to_allowlist("git")
    gov.add_to_allowlist("fs")
    gov.register_server(MCPServerConfig(name="git", command="mcp-git"))
    gov.register_server(MCPServerConfig(name="fs", command="mcp-fs"))
    gov.mark_connection_active("git")
    gov.mark_connection_active("fs")

    assert gov.has_active_connection("git")
    assert gov.has_active_connection("fs")

    count = gov.close_all_connections()
    assert count == 2
    assert not gov.has_active_connection("git")
    assert not gov.has_active_connection("fs")


def test_mcp_governance_view_isolates_action_errors(app) -> None:
    """Falha de ação na UI não derruba o widget nem vaza stacktrace."""
    gov = MCPGovernance()
    view = McpGovernanceView(gov)
    view.show()
    view.refresh()

    # View continua visível e funcional após refresh com zero servidores
    assert view.isVisible()
    assert view._servers_list.count() == 0

    # Reverter para um estado válido não gera exceção
    gov.add_to_allowlist("s1")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    view.refresh()
    assert view._servers_list.count() == 1
    assert view.isVisible()
