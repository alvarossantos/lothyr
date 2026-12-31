"""Testes para governança de servidores MCP."""

from lothyr_ai.mcp.governance import MCPGovernance, MCPServerConfig, MCPServerError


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


def test_mcp_call_server_rejects_denied() -> None:
    """Chamada em servidor negado lança MCPServerError."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    gov.mark_connection_active("s1")

    gov.add_to_denylist("s1")

    try:
        gov.call_server("s1", "tools/list", {})
    except MCPServerError as exc:
        assert exc.name == "s1"
        assert "denylist" in exc.reason
    else:
        raise AssertionError("esperava MCPServerError")


def test_mcp_call_server_rejects_not_allowed() -> None:
    """Chamada em servidor não na allowlist lança MCPServerError."""
    gov = MCPGovernance()
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))

    try:
        gov.call_server("s1", "tools/list", {})
    except MCPServerError as exc:
        assert exc.name == "s1"
    else:
        raise AssertionError("esperava MCPServerError")


def test_mcp_call_server_rejects_unregistered() -> None:
    """Chamada em servidor não registrado lança MCPServerError."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")

    try:
        gov.call_server("s1", "tools/list", {})
    except MCPServerError as exc:
        assert exc.name == "s1"
        assert "não registrado" in exc.reason
    else:
        raise AssertionError("esperava MCPServerError")


def test_mcp_call_server_allowed_succeeds() -> None:
    """Chamada em servidor permitido retorna resultado."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    gov.mark_connection_active("s1")

    result = gov.call_server("s1", "tools/list", {"cursor": None})

    assert result["server"] == "s1"
    assert result["tool"] == "tools/list"
    assert result["ok"] is True


def test_mcp_revoke_server_closes_connection() -> None:
    """Revogar servidor fecha conexão ativa e coloca na denylist."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    gov.mark_connection_active("s1")

    assert gov.has_active_connection("s1") is True

    assert gov.revoke_server("s1") is True
    assert gov.is_denied("s1") is True
    assert gov.get_server("s1") is None
    assert gov.has_active_connection("s1") is False


def test_mcp_revoke_nonexistent_server_returns_false() -> None:
    """Revogar servidor inexistente retorna False."""
    gov = MCPGovernance()
    assert gov.revoke_server("nonexistent") is False


def test_mcp_reactivation_cycle() -> None:
    """Ciclo deny → reject → allow → reload → reconnect."""
    gov = MCPGovernance()
    config = MCPServerConfig(name="s1", command="mcp-server")

    # Registra e conecta
    gov.add_to_allowlist("s1")
    gov.register_server(config)
    gov.mark_connection_active("s1")
    assert gov.has_active_connection("s1") is True

    # Revoga (deny)
    assert gov.revoke_server("s1") is True
    assert gov.is_denied("s1") is True
    assert gov.get_server("s1") is None
    assert gov.has_active_connection("s1") is False

    # Tentativa de chamada após revogação lança erro
    try:
        gov.call_server("s1", "tools/list", {})
    except MCPServerError:
        pass
    else:
        raise AssertionError("esperava MCPServerError após revogação")

    # Reativa (allow) com nova config
    new_config = MCPServerConfig(name="s1", command="mcp-server", args=["--stdio"])
    assert gov.reactivate_server("s1", new_config) is True
    assert gov.is_allowed("s1") is True
    assert not gov.is_denied("s1")
    assert gov.get_server("s1") is not None
    assert gov.get_server("s1").command == "mcp-server"

    # Reconecta
    gov.mark_connection_active("s1")
    assert gov.has_active_connection("s1") is True

    # Chamada funciona novamente
    result = gov.call_server("s1", "tools/list", {})
    assert result["ok"] is True


def test_mcp_close_all_connections() -> None:
    """Fecha todas as conexões ativas de uma vez."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.add_to_allowlist("s2")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    gov.register_server(MCPServerConfig(name="s2", command="mcp-server"))
    gov.mark_connection_active("s1")
    gov.mark_connection_active("s2")

    assert gov.has_active_connection("s1") is True
    assert gov.has_active_connection("s2") is True

    count = gov.close_all_connections()
    assert count == 2
    assert gov.has_active_connection("s1") is False
    assert gov.has_active_connection("s2") is False


def test_mcp_close_all_connections_empty() -> None:
    """Fechar conexões quando não há nenhuma retorna 0."""
    gov = MCPGovernance()
    assert gov.close_all_connections() == 0
