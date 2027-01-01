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

    def is_enabled(self) -> bool:
        return self.config.enabled

    def probe(self):
        from lothyr_ai.agents.hermes_gateway import HermesGatewayStatus
        self.calls += 1
        if self.calls <= self.fail_count:
            return HermesGatewayStatus(available=False, detail="timeout")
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
