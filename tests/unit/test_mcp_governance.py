"""Testes para governança de servidores MCP."""

from lothyr_ai.mcp.governance import MCPGovernance, MCPServerConfig


def test_mcp_allowlist_and_denylist() -> None:
    """Allowlist e denylist são mutuamente exclusivos."""
    gov = MCPGovernance()
    gov.add_to_allowlist("server-a")
    assert gov.is_allowed("server-a") is True
    assert gov.is_denied("server-a") is False

    gov.add_to_denylist("server-a")
    assert gov.is_allowed("server-a") is False
    assert gov.is_denied("server-a") is True


def test_mcp_register_server_requires_allowlist() -> None:
    """Servidor só pode ser registrado se na allowlist e não na denylist."""
    gov = MCPGovernance()
    config = MCPServerConfig(name="s1", command="mcp-server")

    # Não na allowlist: não registra
    assert gov.register_server(config) is False
    assert gov.get_server("s1") is None

    # Na allowlist: registra
    gov.add_to_allowlist("s1")
    assert gov.register_server(config) is True
    assert gov.get_server("s1") is not None

    # Na denylist: não registra (mesmo que já estivesse na allowlist)
    gov.add_to_denylist("s1")
    assert gov.is_allowed("s1") is False


def test_mcp_connection_lifecycle() -> None:
    """Marca e fecha conexão ativa."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))

    assert gov.has_active_connection("s1") is False
    gov.mark_connection_active("s1")
    assert gov.has_active_connection("s1") is True

    gov.close_connection("s1")
    assert gov.has_active_connection("s1") is False


def test_mcp_remove_server_closes_connection() -> None:
    """Remover servidor fecha conexão ativa."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    gov.mark_connection_active("s1")

    assert gov.has_active_connection("s1") is True
    assert gov.remove_server("s1") is True
    assert gov.has_active_connection("s1") is False
    assert gov.get_server("s1") is None


def test_mcp_remove_nonexistent_server() -> None:
    """Remover servidor inexistente retorna False."""
    gov = MCPGovernance()
    assert gov.remove_server("nonexistent") is False
