"""Testes para ProvidersView e McpGovernanceView."""

from __future__ import annotations

from pathlib import Path

import pytest

from lothyr_ai.context.knowledge_store import KnowledgeStore
from lothyr_ai.mcp.governance import MCPGovernance, MCPServerConfig
from lothyr_ai.providers.config import ProviderCatalog, ProviderConfig
from lothyr_ai.providers.registry import ProviderRegistry
from lothyr_ai.ui.desktop.mcp_governance_view import McpGovernanceView
from lothyr_ai.ui.desktop.providers_view import ProvidersView


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


# ------------------------------------------------------------------
# ProvidersView
# ------------------------------------------------------------------


def test_providers_view_empty(tmp_path: Path, app) -> None:
    """Catálogo vazio exibe estado vazio."""
    catalog = ProviderCatalog(providers=())
    registry = ProviderRegistry(catalog)
    view = ProvidersView(registry)
    view.show()

    assert view._providers_list.count() == 0
    assert view._state_view.isVisible()
    assert "Nenhum provedor configurado" in view._state_view._title_lbl.text()

def test_providers_view_with_providers(monkeypatch, tmp_path: Path, app) -> None:
    """Lista provedores com credenciais mascaradas."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test-456")
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(
                id="openai",
                kind="openai",
                base_url="https://api.openai.com/v1",
                discovery_enabled=False,
                env_var="OPENAI_API_KEY",
            ),
            ProviderConfig(
                id="litellm",
                kind="litellm",
                base_url="http://localhost:4000",
                discovery_enabled=True,
                env_var="LITELLM_API_KEY",
            ),
        )
    )
    registry = ProviderRegistry(catalog)
    view = ProvidersView(registry)
    view.show()
    view.refresh()

    assert view._providers_list.count() == 2
    assert view._state_view.isHidden()

    # Verifica que credenciais são mascaradas (não expostas brutas)
    item0 = view._providers_list.item(0)
    assert item0.text() == "openai  [openai]"
    assert "OPENAI_API_KEY" in item0.toolTip()
    assert "***" in item0.toolTip()

    item1 = view._providers_list.item(1)
    assert item1.text() == "litellm  [litellm]  ·  descoberta"
    assert "***" in item1.toolTip()


def test_providers_view_discovery_count(tmp_path: Path, app) -> None:
    """Contador de descoberta mostra apenas os habilitados."""
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(id="p1", kind="openai", discovery_enabled=True, env_var="K1"),
            ProviderConfig(id="p2", kind="openrouter", discovery_enabled=False, env_var="K2"),
        )
    )
    registry = ProviderRegistry(catalog)
    view = ProvidersView(registry)
    view.show()
    view.refresh()

    assert "1 com descoberta habilitada" in view._status_lbl.text()
    assert "2 provedor(es) configurado(s)" in view._status_lbl.text()


# ------------------------------------------------------------------
# McpGovernanceView
# ------------------------------------------------------------------


def test_mcp_governance_view_empty(app) -> None:
    """Sem servidores exibe estado vazio."""
    gov = MCPGovernance()
    view = McpGovernanceView(gov)
    view.show()

    assert view._servers_list.count() == 0
    assert view._state_view.isVisible()
    assert "Nenhum servidor MCP configurado" in view._state_view._title_lbl.text()

def test_mcp_governance_view_with_servers(app) -> None:
    """Lista servidores com allowlist/denylist e conexão ativa."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.add_to_allowlist("s2")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    gov.register_server(MCPServerConfig(name="s2", command="mcp-server-2"))
    gov.mark_connection_active("s1")
    gov.add_to_denylist("s2")

    view = McpGovernanceView(gov)
    view.show()
    view.refresh()

    assert view._servers_list.count() == 2
    assert view._state_view.isHidden()

    item0 = view._servers_list.item(0)
    assert item0.text() == "s1  [mcp-server]  [allowed, connected]"

    item1 = view._servers_list.item(1)
    assert item1.text() == "s2  [mcp-server-2]  [denied]"


def test_mcp_governance_revoke_and_reactivate(app) -> None:
    """Revogar e reativar servidor atualiza a view."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    gov.mark_connection_active("s1")

    view = McpGovernanceView(gov)
    view.show()
    view.refresh()

    assert view._servers_list.count() == 1
    # Seleciona o item para habilitar os botões de ação
    view._servers_list.setCurrentItem(view._servers_list.item(0))
    assert view._revoke_btn.isEnabled()
    assert not view._reactivate_btn.isEnabled()

    # Revoga
    view._on_revoke()
    assert gov.is_denied("s1")
    assert not gov.has_active_connection("s1")
    assert view._servers_list.count() == 0
    assert view._state_view.isVisible()

    # Reativa (chama diretamente no gov, pois após revogar o servidor sai do catálogo
    # e não há item para selecionar na view)
    gov.reactivate_server("s1")
    assert gov.is_allowed("s1")
    assert not gov.is_denied("s1")
    # Após reativar, é necessário registrar novamente para aparecer no catálogo
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    view.refresh()
    assert view._servers_list.count() == 1


def test_mcp_governance_close_all_connections(app) -> None:
    """Fecha todas as conexões ativas."""
    gov = MCPGovernance()
    gov.add_to_allowlist("s1")
    gov.add_to_allowlist("s2")
    gov.register_server(MCPServerConfig(name="s1", command="mcp-server"))
    gov.register_server(MCPServerConfig(name="s2", command="mcp-server-2"))
    gov.mark_connection_active("s1")
    gov.mark_connection_active("s2")

    view = McpGovernanceView(gov)
    view.show()
    view.refresh()

    assert gov.has_active_connection("s1")
    assert gov.has_active_connection("s2")

    view._on_close_all()
    assert not gov.has_active_connection("s1")
    assert not gov.has_active_connection("s2")


# ------------------------------------------------------------------
# Integration: both views on tmp_path (no user home pollution)
# ------------------------------------------------------------------


def test_providers_and_mcp_isolated_in_tmp_path(tmp_path: Path, app) -> None:
    """ProvidersView e McpGovernanceView não tocam no HOME do usuário."""
    store = KnowledgeStore(tmp_path / "vault")
    store.write_note("note.md", "# Nota\nConteúdo isolado.")

    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(id="p1", kind="openai", env_var="K1"),
        )
    )
    registry = ProviderRegistry(catalog)
    gov = MCPGovernance()

    providers_view = ProvidersView(registry)
    mcp_view = McpGovernanceView(gov)

    providers_view.show()
    mcp_view.show()

    providers_view.refresh()
    mcp_view.refresh()

    assert providers_view._providers_list.count() == 1
    assert mcp_view._servers_list.count() == 0

    # Confirma que o KnowledgeStore usa tmp_path
    assert str(store.root).startswith(str(tmp_path))
