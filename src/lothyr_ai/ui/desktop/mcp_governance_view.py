"""Página de governança MCP para o desktop LOTHYR.

Exibe allowlist/denylist de servidores MCP, permite revogar/reativar
servidores e fecha conexões ativas com feedback de erro isolado.

Nenhuma credencial bruta é exibida.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.mcp.governance import MCPGovernance
from lothyr_ai.ui.desktop.animations import fade_in_widget
from lothyr_ai.ui.desktop.state_view import StateView
from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class McpGovernanceView(QWidget):
    """Painel de governança de servidores MCP."""

    def __init__(
        self,
        governance: MCPGovernance,
        *,
        palette: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._governance = governance
        self._palette = palette or resolve_desktop_palette()

        self._build_ui()
        self._refresh()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Header
        header = QFrame()
        header.setObjectName("card")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 12, 12, 12)

        self._title_lbl = QLabel("Governança MCP")
        self._title_lbl.setObjectName("pageTitle")
        header_layout.addWidget(self._title_lbl)

        self._refresh_btn = QPushButton("↻")
        self._refresh_btn.setObjectName("iconToggleBtn")
        self._refresh_btn.setToolTip("Atualizar lista de servidores")
        self._refresh_btn.clicked.connect(self._refresh)
        header_layout.addStretch(1)
        header_layout.addWidget(self._refresh_btn)

        layout.addWidget(header)

        # Lista de servidores
        self._servers_list = QListWidget()
        self._servers_list.setObjectName("serversList")
        layout.addWidget(self._servers_list, stretch=1)

        # Estado vazio (inicialmente oculto)
        self._state_view = StateView.empty(
            "Nenhum servidor MCP configurado.",
            description="Adicione um servidor para começar a usar.",
            palette=self._palette,
        )
        self._state_view.hide()
        layout.addWidget(self._state_view)

        # Ações
        actions = QFrame()
        actions.setObjectName("card")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(12, 12, 12, 12)

        self._revoke_btn = QPushButton("Revogar Selecionado")
        self._revoke_btn.setObjectName("ghostBtn")
        self._revoke_btn.setEnabled(False)
        self._revoke_btn.clicked.connect(self._on_revoke)
        actions_layout.addWidget(self._revoke_btn)

        self._reactivate_btn = QPushButton("Reativar Selecionado")
        self._reactivate_btn.setObjectName("ghostBtn")
        self._reactivate_btn.setEnabled(False)
        self._reactivate_btn.clicked.connect(self._on_reactivate)
        actions_layout.addWidget(self._reactivate_btn)

        self._close_all_btn = QPushButton("Fechar Todas as Conexões")
        self._close_all_btn.setObjectName("ghostBtn")
        self._close_all_btn.clicked.connect(self._on_close_all)
        actions_layout.addWidget(self._close_all_btn)

        actions_layout.addStretch(1)
        layout.addWidget(actions)

        # Barra de status
        self._status_lbl = QLabel()
        self._status_lbl.setObjectName("muted")
        layout.addWidget(self._status_lbl)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Recarrega a lista de servidores MCP."""
        self._refresh()

    def reset_state(self) -> None:
        """Limpa o estado da view quando sai da aba.

        Remove todos os itens da lista, esconde mensagens de estado e
        limpa o status, evitando vazamento de informações entre abas.
        """
        self._servers_list.clear()
        self._state_view.hide()
        self._status_lbl.setText("")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        """Atualiza a lista de servidores."""
        self._servers_list.clear()
        self._state_view.hide()
        self._status_lbl.setText("")

        try:
            servers = self._governance.list_servers()
        except Exception as exc:  # noqa: BLE001 - sanitizar falha de governança
            self._servers_list.hide()
            self._state_view.set_state(
                "error",
                "Erro ao carregar servidores.",
                str(exc),
            )
            self._state_view.show()
            self._status_lbl.setText("Erro ao carregar servidores.")
            return

        if not servers:
            self._servers_list.hide()
            self._state_view.set_state(
                "empty",
                "Nenhum servidor MCP configurado.",
                "Adicione um servidor para começar a usar.",
            )
            self._state_view.show()
            self._status_lbl.setText("Nenhum servidor MCP configurado.")
            return

        self._servers_list.show()

        for server in servers:
            name = server.name
            allowed = self._governance.is_allowed(name)
            denied = self._governance.is_denied(name)
            active = self._governance.has_active_connection(name)

            status_parts = []
            if denied:
                status_parts.append("denied")
            elif allowed:
                status_parts.append("allowed")
            else:
                status_parts.append("pending")
            if active:
                status_parts.append("connected")

            item_text = f"{name}  [{server.command}]  [{', '.join(status_parts)}]"
            item = QListWidgetItem(item_text)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setToolTip(
                f"comando: {server.command}\n"
                f"argumentos: {' '.join(server.args) or '—'}\n"
                f"permitido: {'sim' if allowed else 'não'}\n"
                f"negado: {'sim' if denied else 'não'}\n"
                f"conexão ativa: {'sim' if active else 'não'}"
            )
            self._servers_list.addItem(item)

        self._servers_list.itemSelectionChanged.connect(
            self._on_selection_changed
        )

        denied_count = sum(1 for s in servers if self._governance.is_denied(s.name))
        active_count = sum(
            1 for s in servers if self._governance.has_active_connection(s.name)
        )
        self._status_lbl.setText(
            f"{len(servers)} servidor(es), "
            f"{denied_count} negado(s), "
            f"{active_count} conexão(ões) ativa(s)."
        )

    def _on_selection_changed(self) -> None:
        """Habilita/desabilita botões de ação conforme seleção."""
        item = self._servers_list.currentItem()
        if item is None:
            self._revoke_btn.setEnabled(False)
            self._reactivate_btn.setEnabled(False)
            return

        name = item.data(Qt.ItemDataRole.UserRole)
        denied = self._governance.is_denied(name)
        allowed = self._governance.is_allowed(name)

        self._revoke_btn.setEnabled(allowed)
        self._reactivate_btn.setEnabled(denied)

    def _on_revoke(self) -> None:
        """Revoga o servidor selecionado."""
        item = self._servers_list.currentItem()
        if item is None:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        try:
            ok = self._governance.revoke_server(name)
        except Exception as exc:  # noqa: BLE001 - sanitizar falha
            self._status_lbl.setText(f"Erro ao revogar {name}: {exc}")
            return
        if ok:
            self._status_lbl.setText(f"Servidor {name} revogado e conexão fechada.")
        self._refresh()

    def _on_reactivate(self) -> None:
        """Reativa o servidor selecionado."""
        item = self._servers_list.currentItem()
        if item is None:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        try:
            ok = self._governance.reactivate_server(name)
        except Exception as exc:  # noqa: BLE001 - sanitizar falha
            self._status_lbl.setText(f"Erro ao reativar {name}: {exc}")
            return
        if ok:
            self._status_lbl.setText(f"Servidor {name} reativado.")
        self._refresh()

    def _on_close_all(self) -> None:
        """Fecha todas as conexões ativas."""
        count = self._governance.close_all_connections()
        self._status_lbl.setText(f"{count} conexão(ões) fechada(s).")
        self._refresh()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def showEvent(self, event: Any) -> None:  # type: ignore[override]
        super().showEvent(event)
        fade_in_widget(self, duration=200, parent=self)
