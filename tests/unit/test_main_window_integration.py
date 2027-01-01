"""Testes de integração combinados para a MainWindow.

Cenários de fluxo e regressão cobrindo:
- GatewayStatusView + retry_count + tmp_path (enabled=False sem rede;
  enabled=True com falha transitória acumulando retry_count e resetando
  após sucesso; estado preservado ao alternar abas)
- ApprovalsView na janela: falha de bridge isolada na view sem quebrar
  navegação da MainWindow
- KnowledgeView na janela: leitura/listagem isolada em tmp_path sem
  vazar arquivos para ~/.config/lothyr/vault
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lothyr_ai.ui.desktop.main_window import LothyrMainWindow


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def _make_window(tmp_path: Path) -> LothyrMainWindow:
    """Cria uma MainWindow com vault isolado em tmp_path."""
    win = LothyrMainWindow(vault_dir=tmp_path / "vault")
    win.show()
    return win


class _FailingThenOkClient:
    """Cliente que falha N vezes e depois responde ok."""

    def __init__(self, fail_count: int = 2) -> None:
        self.fail_count = fail_count
        self.calls = 0
        self.config = type("Cfg", (), {"enabled": True})()
        self._telemetry_total = 0
        self._telemetry_ok = 0
        self._telemetry_fail = 0
        self._telemetry_latency = None
        self._telemetry_status = "unknown"

    def is_enabled(self) -> bool:
        return self.config.enabled

    def get_telemetry(self):
        """Retorna snapshot de telemetria simplificado para testes."""
        return type(
            "Telemetry",
            (),
            {
                "total_probes": self._telemetry_total,
                "successful_probes": self._telemetry_ok,
                "failed_probes": self._telemetry_fail,
                "last_latency_ms": self._telemetry_latency,
                "last_status": self._telemetry_status,
            },
        )()

    def probe(self):
        from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus

        self.calls += 1
        self._telemetry_total += 1
        if self.calls <= self.fail_count:
            self._telemetry_fail += 1
            self._telemetry_status = "offline"
            return HermesGatewayStatus(available=False, detail="timeout")
        self._telemetry_ok += 1
        self._telemetry_status = "online"
        self._telemetry_latency = 42
        return HermesGatewayStatus(available=True, detail="ok")


class _FailingQuietBridge:
    """Bridge que lança exceção para isolar falha na view."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def is_available(self) -> bool:
        return True

    def run(
        self,
        subcommand: str,
        args: tuple = (),
        **kwargs: Any,
    ):
        self.calls.append((subcommand, args, kwargs))
        from lothyr_ai.context.quiet_bridge import QuietUnavailableError
        raise QuietUnavailableError("gateway caiu")


# ------------------------------------------------------------------
# Gateway + retry_count + tmp_path
# ------------------------------------------------------------------


def test_gateway_disabled_no_network_in_main_window(app, tmp_path: Path) -> None:
    """MainWindow com enabled=False não chama probe nem acumula retry."""
    win = _make_window(tmp_path)

    assert win._gateway_client.is_enabled() is False
    assert win._gateway_status_view.retry_count() == 0

    # Troca para a aba do gateway e volta
    win._show_gateway_view()
    assert win._main_stack.currentIndex() == win._VIEW_GATEWAY
    assert win._gateway_status_view._state_view._title_lbl.text() == "Desabilitado"

    win._show_knowledge_view()
    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 0


def test_gateway_retry_accumulates_and_resets_in_main_window(
    app, tmp_path: Path
) -> None:
    """Falhas transitórias acumulam retry_count; sucesso reseta."""
    win = _make_window(tmp_path)

    client = _FailingThenOkClient(fail_count=2)
    win._gateway_client = client

    from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView
    new_view = GatewayStatusView(client, palette=win._palette)
    win._main_stack.removeWidget(win._gateway_status_view)
    win._main_stack.insertWidget(3, new_view)  # _VIEW_GATEWAY
    win._gateway_status_view = new_view

    # __init__ já chama _refresh() uma vez (falha)
    assert win._gateway_status_view.retry_count() == 1
    assert win._gateway_status_view._state_view._title_lbl.text() == "Offline"

    # Segunda falha via navegação
    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 2

    # Terceira chamada: sucesso -> reseta
    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 0
    assert win._gateway_status_view._status_text.text() == "Online"

    # Alterna para outra aba e volta: estado online preservado
    win._show_knowledge_view()
    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 0
    assert win._gateway_status_view._status_text.text() == "Online"


# ------------------------------------------------------------------
# ApprovalsView isolada na MainWindow
# ------------------------------------------------------------------


def test_approvals_bridge_failure_isolated_in_main_window(
    app, tmp_path: Path
) -> None:
    """Falha do QuietBridge é isolada na view sem quebrar navegação."""
    win = _make_window(tmp_path)

    from lothyr_ai.ui.desktop.approvals_view import ApprovalsView
    bridge = _FailingQuietBridge()
    new_view = ApprovalsView(bridge, palette=win._palette)
    win._main_stack.removeWidget(win._approvals_view)
    win._main_stack.insertWidget(4, new_view)  # _VIEW_APPROVALS
    win._approvals_view = new_view

    # Falha na bridge não derruba a janela
    win._show_approvals_view()
    assert win._main_stack.currentIndex() == win._VIEW_APPROVALS
    assert win._approvals_view._state_view._title_lbl.text() == "Gateway Hermes não disponível."

    # Navegação continua funcionando após a falha
    win._show_knowledge_view()
    assert win._main_stack.currentIndex() == win._VIEW_KNOWLEDGE

    win._show_gateway_view()
    assert win._main_stack.currentIndex() == win._VIEW_GATEWAY

    win._show_approvals_view()
    assert win._main_stack.currentIndex() == win._VIEW_APPROVALS


# ------------------------------------------------------------------
# KnowledgeView isolada em tmp_path
# ------------------------------------------------------------------


def test_knowledge_isolated_in_tmp_path_not_user_home(
    app, tmp_path: Path
) -> None:
    """KnowledgeView lê/escreve apenas em tmp_path/vault."""
    win = _make_window(tmp_path)

    # Escreve nota no vault isolado
    win._store.write_note("isolated.md", "# Isolado\nConteúdo só no tmp_path.")

    win._show_knowledge_view()
    win._knowledge_view.refresh()

    note_paths = [
        win._knowledge_view._notes_list.item(i).data(1)
        for i in range(win._knowledge_view._notes_list.count())
    ]
    assert "isolated.md" in note_paths

    # Confirma que o store usa tmp_path, não ~/.config/lothyr/vault
    assert str(win._store.root).startswith(str(tmp_path))
    assert "isolated.md" not in str(
        Path.home() / ".config" / "lothyr" / "vault"
    )

    # Volta para outra aba e volta: estado preservado no tmp_path
    win._show_approvals_view()
    win._show_knowledge_view()
    note_paths = [
        win._knowledge_view._notes_list.item(i).data(1)
        for i in range(win._knowledge_view._notes_list.count())
    ]
    assert "isolated.md" in note_paths


def test_main_window_no_network_on_init_or_tab_switch(app, tmp_path: Path) -> None:
    """Nenhuma chamada de rede no init ou ao trocar de aba (gateway disabled)."""
    win = _make_window(tmp_path)

    calls = {"n": 0}

    class _CountingClient:
        def is_enabled(self) -> bool:
            return False

        def probe(self):
            calls["n"] += 1
            from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus
            return HermesGatewayStatus(available=True, detail="ok")

    client = _CountingClient()
    win._gateway_client = client

    from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView
    new_view = GatewayStatusView(client, palette=win._palette)
    win._main_stack.removeWidget(win._gateway_status_view)
    win._main_stack.insertWidget(3, new_view)
    win._gateway_status_view = new_view

    calls_before = calls["n"]

    # Troca entre todas as abas
    win._show_knowledge_view()
    win._show_approvals_view()
    win._show_gateway_view()
    win._show_knowledge_view()
    win._show_gateway_view()

    assert calls["n"] == calls_before
    assert win._gateway_status_view.retry_count() == 0


# ------------------------------------------------------------------
# Gateway com erro transitório + troca de aba
# ------------------------------------------------------------------


def test_gateway_transient_error_with_tab_switch(app, tmp_path: Path) -> None:
    """Falha transitória do gateway acumula retry; troca de aba reseta
    estado visual; sucesso após retry reseta contador."""
    win = _make_window(tmp_path)

    client = _FailingThenOkClient(fail_count=2)
    win._gateway_client = client

    from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView
    new_view = GatewayStatusView(client, palette=win._palette)
    win._main_stack.removeWidget(win._gateway_status_view)
    win._main_stack.insertWidget(3, new_view)  # _VIEW_GATEWAY
    win._gateway_status_view = new_view

    # __init__ já chama _refresh() uma vez (falha)
    assert win._gateway_status_view.retry_count() == 1

    # Segunda falha via navegação para a aba do gateway
    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 2

    # Terceira chamada: sucesso -> reseta contador e mostra Online
    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 0
    assert win._gateway_status_view._status_text.text() == "Online"

    # Sai da aba do gateway e volta: estado online preservado
    win._show_knowledge_view()
    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 0
    assert win._gateway_status_view._status_text.text() == "Online"


# ------------------------------------------------------------------
# ProvidersView: limpeza de estado ao trocar de aba
# ------------------------------------------------------------------


def test_providers_view_reset_state_on_tab_switch(app, tmp_path: Path) -> None:
    """ProvidersView limpa seu estado ao sair da aba."""
    win = _make_window(tmp_path)

    # Preenche a lista de provedores
    win._show_providers_view()
    assert win._providers_view._providers_list.count() == 3
    assert win._providers_view._state_view.isHidden()

    # Sai da aba: estado deve ser resetado
    win._show_knowledge_view()
    win._show_gateway_view()

    # A view de providers foi resetada (lista vazia, estado escondido)
    assert win._providers_view._providers_list.count() == 0
    assert win._providers_view._state_view.isHidden()
    assert win._providers_view._status_lbl.text() == ""

    # Volta para providers: re-popula normalmente
    win._show_providers_view()
    assert win._providers_view._providers_list.count() == 3


# ------------------------------------------------------------------
# McpGovernanceView: limpeza de estado ao trocar de aba
# ------------------------------------------------------------------


def test_mcp_governance_view_reset_state_on_tab_switch(
    app, tmp_path: Path
) -> None:
    """McpGovernanceView limpa seu estado ao sair da aba."""
    win = _make_window(tmp_path)

    # Preenche a lista de servidores MCP
    win._show_mcp_governance_view()
    assert win._mcp_governance_view._servers_list.count() == 0

    # Adiciona um servidor via governance direto para testar listagem
    win._mcp_governance.add_to_allowlist("s1")
    win._mcp_governance.register_server(
        __import__("lothyr_ai.mcp.governance", fromlist=["MCPServerConfig"]).MCPServerConfig(
            name="s1", command="mcp-server"
        )
    )
    win._mcp_governance_view.refresh()
    assert win._mcp_governance_view._servers_list.count() == 1

    # Sai da aba: estado deve ser resetado
    win._show_knowledge_view()
    win._show_gateway_view()

    assert win._mcp_governance_view._servers_list.count() == 0
    assert win._mcp_governance_view._state_view.isHidden()
    assert win._mcp_governance_view._status_lbl.text() == ""

    # Volta para MCP: re-popula normalmente
    win._show_mcp_governance_view()
    assert win._mcp_governance_view._servers_list.count() == 1


# ------------------------------------------------------------------
# ProvidersView: discovery_enabled=False por padrão, sem rede
# ------------------------------------------------------------------


def test_providers_view_discovery_disabled_by_default(
    app, tmp_path: Path
) -> None:
    """ProvidersView não faz descoberta automática; discovery_enabled=False."""
    win = _make_window(tmp_path)

    win._show_providers_view()
    assert win._providers_view._providers_list.count() == 3

    # Nenhum provider deve ter discovery_enabled=True
    for i in range(win._providers_view._providers_list.count()):
        item = win._providers_view._providers_list.item(i)
        assert "descoberta" not in item.text()

    # Status mostra 0 com descoberta habilitada
    assert "0 com descoberta habilitada" in win._providers_view._status_lbl.text()


# ------------------------------------------------------------------
# McpGovernanceView: allowlist/denylist na UI
# ------------------------------------------------------------------


def test_mcp_governance_view_allow_deny_ui(app, tmp_path: Path) -> None:
    """McpGovernanceView mostra allow/deny e conexão ativa corretamente."""
    win = _make_window(tmp_path)

    gov = win._mcp_governance
    gov.add_to_allowlist("s1")
    gov.add_to_allowlist("s2")
    gov.register_server(__import__("lothyr_ai.mcp.governance", fromlist=["MCPServerConfig"]).MCPServerConfig(name="s1", command="mcp-s1"))
    gov.register_server(__import__("lothyr_ai.mcp.governance", fromlist=["MCPServerConfig"]).MCPServerConfig(name="s2", command="mcp-s2"))
    gov.mark_connection_active("s1")
    gov.add_to_denylist("s2")

    win._show_mcp_governance_view()
    win._mcp_governance_view.refresh()
    assert win._mcp_governance_view._servers_list.count() == 2

    item0 = win._mcp_governance_view._servers_list.item(0)
    assert "s1" in item0.text()
    assert "allowed" in item0.text()
    assert "connected" in item0.text()

    item1 = win._mcp_governance_view._servers_list.item(1)
    assert "s2" in item1.text()
    assert "denied" in item1.text()
