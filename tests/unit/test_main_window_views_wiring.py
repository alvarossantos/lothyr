"""Teste mínimo de fumaça para wiring das 3 views na MainWindow.

Valida:
- Troca de páginas pelo QStackedWidget
- Preservação de estado ao voltar para uma view
- Ausência de chamadas de rede no init (opt-in respeitado)
- Isolamento do vault em tmp_path (sem estado persistido entre execuções)
"""

from __future__ import annotations

from pathlib import Path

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


def test_views_wired_in_stack(app, tmp_path: Path) -> None:
    """As views estão no stack nos índices esperados (inclui Configuração)."""
    win = _make_window(tmp_path)

    assert win._main_stack.count() == 13
    assert win._main_stack.widget(win._VIEW_KNOWLEDGE) is win._knowledge_view
    assert win._main_stack.widget(win._VIEW_APPROVALS) is win._approvals_view
    assert win._main_stack.widget(win._VIEW_GATEWAY) is win._gateway_status_view
    assert win._main_stack.widget(win._VIEW_PROVIDERS) is win._providers_view
    assert win._main_stack.widget(win._VIEW_MCP_GOVERNANCE) is win._mcp_governance_view
    assert win._main_stack.widget(win._VIEW_PERMISSION) is win._permission_card
    assert win._main_stack.widget(win._VIEW_MEMORY_GRAPH) is win._memory_graph
    assert win._main_stack.widget(win._VIEW_BROWSER) is win._browser_panel
    assert win._main_stack.widget(win._VIEW_TERMINAL) is win._terminal_panel
    assert win._main_stack.widget(win._VIEW_CONFIG) is win._config_page


def test_navigate_to_views(app, tmp_path: Path) -> None:
    """Troca de página muda o índice corrente do stack."""
    win = _make_window(tmp_path)

    win._show_knowledge_view()
    assert win._main_stack.currentIndex() == win._VIEW_KNOWLEDGE

    win._show_approvals_view()
    assert win._main_stack.currentIndex() == win._VIEW_APPROVALS

    win._show_gateway_view()
    assert win._main_stack.currentIndex() == win._VIEW_GATEWAY

    win._show_knowledge_view()
    assert win._main_stack.currentIndex() == win._VIEW_KNOWLEDGE


def test_no_network_on_init(app, tmp_path: Path) -> None:
    """O cliente do gateway inicia desabilitado (sem rede no init)."""
    win = _make_window(tmp_path)

    assert win._gateway_client.is_enabled() is False


def test_knowledge_view_state_preserved(app, tmp_path: Path) -> None:
    """O estado da KnowledgeView é preservado ao navegar para fora e voltar."""
    win = _make_window(tmp_path)

    # Escreve uma nota diretamente no store
    win._store.write_note("smoke.md", "# Smoke\nConteúdo de fumaça.")

    win._show_knowledge_view()
    win._knowledge_view.refresh()

    note_paths = [
        win._knowledge_view._notes_list.item(i).data(1)
        for i in range(win._knowledge_view._notes_list.count())
    ]
    assert "smoke.md" in note_paths

    # Sai da view e volta
    win._show_approvals_view()
    win._show_knowledge_view()

    note_paths = [
        win._knowledge_view._notes_list.item(i).data(1)
        for i in range(win._knowledge_view._notes_list.count())
    ]
    assert "smoke.md" in note_paths


def test_approvals_view_no_crash_when_disabled(app, tmp_path: Path) -> None:
    """ApprovalsView não derruba a janela quando o bridge não está disponível."""
    win = _make_window(tmp_path)

    win._show_approvals_view()
    assert win._main_stack.currentIndex() == win._VIEW_APPROVALS


def test_gateway_view_disabled_by_default(app, tmp_path: Path) -> None:
    """GatewayStatusView exibe 'Desabilitado' por padrão (sem rede)."""
    win = _make_window(tmp_path)

    win._show_gateway_view()
    assert win._gateway_status_view._state_view._title_lbl.text() == "Desabilitado"
    assert win._gateway_status_view._enable_hint.isVisible()


def test_gateway_retry_count_enabled_false(app, tmp_path: Path) -> None:
    """enabled=False mantém retry_count == 0 e não chama probe."""
    win = _make_window(tmp_path)

    calls = {"n": 0}

    class _CountingClient:
        def is_enabled(self) -> bool:
            return False

        def probe(self):
            calls["n"] += 1
            from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus
            return HermesGatewayStatus(available=True, detail="ok")

        def get_telemetry(self):
            return type(
                "Telemetry",
                (),
                {
                    "total_probes": 0,
                    "successful_probes": 0,
                    "failed_probes": 0,
                    "last_latency_ms": None,
                    "last_status": "unknown",
                },
            )()

    client = _CountingClient()
    win._gateway_client = client
    win._gateway_status_view = win._main_stack.widget(win._VIEW_GATEWAY)
    from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView
    new_view = GatewayStatusView(client, palette=win._palette)
    win._main_stack.removeWidget(win._gateway_status_view)
    win._main_stack.insertWidget(win._VIEW_GATEWAY, new_view)
    win._gateway_status_view = new_view

    calls_before = calls["n"]
    win._show_gateway_view()
    win._gateway_status_view.refresh()

    assert calls["n"] == calls_before
    assert win._gateway_status_view.retry_count() == 0


def test_gateway_retry_count_accumulates_on_failures(app, tmp_path: Path) -> None:
    """Falhas consecutivas incrementam retry_count."""
    win = _make_window(tmp_path)

    class _FailingClient:
        def __init__(self) -> None:
            self.calls = 0
            self._telemetry_total = 0
            self._telemetry_ok = 0
            self._telemetry_fail = 0
            self._telemetry_latency = None
            self._telemetry_status = "unknown"

        def is_enabled(self) -> bool:
            return True

        def get_telemetry(self):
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
            self.calls += 1
            self._telemetry_total += 1
            from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus
            return HermesGatewayStatus(available=False, detail="timeout")

    client = _FailingClient()
    win._gateway_client = client
    win._gateway_status_view = win._main_stack.widget(win._VIEW_GATEWAY)
    from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView
    new_view = GatewayStatusView(client, palette=win._palette)
    win._main_stack.removeWidget(win._gateway_status_view)
    win._main_stack.insertWidget(win._VIEW_GATEWAY, new_view)
    win._gateway_status_view = new_view

    # __init__ já chamou _refresh() uma vez
    assert win._gateway_status_view.retry_count() == 1

    # _show_gateway_view() chama refresh() internamente
    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 2

    win._show_gateway_view()
    assert win._gateway_status_view.retry_count() == 3


def test_gateway_retry_count_resets_on_success(app, tmp_path: Path) -> None:
    """Refresh bem-sucedido após falha reseta retry_count para 0."""
    win = _make_window(tmp_path)

    class _RecoveringClient:
        def __init__(self) -> None:
            self.calls = 0
            self._fail = True
            self._telemetry_total = 0
            self._telemetry_ok = 0
            self._telemetry_fail = 0
            self._telemetry_latency = None
            self._telemetry_status = "unknown"

        def is_enabled(self) -> bool:
            return True

        def get_telemetry(self):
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
            self.calls += 1
            self._telemetry_total += 1
            from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus
            if self._fail:
                self._telemetry_fail += 1
                self._telemetry_status = "offline"
                return HermesGatewayStatus(available=False, detail="timeout")
            self._telemetry_ok += 1
            self._telemetry_status = "online"
            self._telemetry_latency = 42
            return HermesGatewayStatus(available=True, detail="ok")

    client = _RecoveringClient()
    win._gateway_client = client
    win._gateway_status_view = win._main_stack.widget(win._VIEW_GATEWAY)
    from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView
    new_view = GatewayStatusView(client, palette=win._palette)
    win._main_stack.removeWidget(win._gateway_status_view)
    win._main_stack.insertWidget(win._VIEW_GATEWAY, new_view)
    win._gateway_status_view = new_view

    # __init__ já chama _refresh() com falha
    assert win._gateway_status_view.retry_count() == 1
    assert win._gateway_status_view._state_view._title_lbl.text() == "Offline"

    # Recupera: cliente começa a retornar ok
    client._fail = False
    win._show_gateway_view()
    win._gateway_status_view.refresh()

    assert win._gateway_status_view.retry_count() == 0
    assert win._gateway_status_view._status_text.text() == "Online"


def test_e2e_navigate_three_views_preserves_state(app, tmp_path: Path) -> None:
    """Navegação end-to-end entre as 3 views preserva estado de cada uma."""
    win = _make_window(tmp_path)

    # KnowledgeView: escreve nota e verifica presença
    win._store.write_note("e2e.md", "# E2E\nConteúdo end-to-end.")
    win._show_knowledge_view()
    win._knowledge_view.refresh()

    note_paths = [
        win._knowledge_view._notes_list.item(i).data(1)
        for i in range(win._knowledge_view._notes_list.count())
    ]
    assert "e2e.md" in note_paths

    # ApprovalsView: não derruba quando desabilitado
    win._show_approvals_view()
    assert win._main_stack.currentIndex() == win._VIEW_APPROVALS

    # GatewayView: exibe desabilitado sem rede
    win._show_gateway_view()
    assert win._main_stack.currentIndex() == win._VIEW_GATEWAY
    assert win._gateway_status_view._state_view._title_lbl.text() == "Desabilitado"

    # Volta para KnowledgeView: estado preservado
    win._show_knowledge_view()
    note_paths = [
        win._knowledge_view._notes_list.item(i).data(1)
        for i in range(win._knowledge_view._notes_list.count())
    ]
    assert "e2e.md" in note_paths

    # Volta para workspace
    win._show_workspace_view()
    assert win._main_stack.currentIndex() == win._VIEW_WORKSPACE


def test_vault_dir_isolated_from_user_home(app, tmp_path: Path) -> None:
    """O KnowledgeStore escreve no vault injetado (tmp_path), não no HOME."""
    win = _make_window(tmp_path)

    # Caminho real usado pelo store
    store_path = win._store.root
    expected_vault = tmp_path / "vault"
    assert str(store_path) == str(expected_vault)

    # Escreve uma nota e confirma que o arquivo aparece no tmp_path, não no HOME
    win._store.write_note("isolation.md", "# Isolamento\nVerifica caminho do vault.")

    expected_file = expected_vault / "isolation.md"
    assert expected_file.is_file(), f"Esperava arquivo em {expected_file}"

    # Confirma que não criou nada no HOME do usuário
    home_vault = Path.home() / ".config" / "lothyr" / "vault"
    if home_vault.exists():
        assert "isolation.md" not in [f.name for f in home_vault.rglob("*.md")]


def test_no_vault_files_outside_tmp_path(app, tmp_path: Path) -> None:
    """Nenhum arquivo de nota é criado fora do tmp_path durante os testes."""
    win = _make_window(tmp_path)
    win._store.write_note("leak_check.md", "# Leak check\nDeve ficar dentro de tmp_path.")

    # Lista todos os .md criados pelo store
    created_md = list((tmp_path / "vault").rglob("*.md"))
    names = [f.name for f in created_md if f.name.endswith(".md")]
    assert "leak_check.md" in names

    # Confirma que o caminho absoluto do store começa com tmp_path
    assert str(win._store.root).startswith(str(tmp_path))
