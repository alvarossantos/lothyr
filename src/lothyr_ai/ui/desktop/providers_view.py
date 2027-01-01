"""Página de provedores de modelo para o desktop LOTHYR.

Exibe a listagem declarativa de provedores configurados via
:class:`lothyr_ai.providers.config.ProviderCatalog`, com credenciais
sempre mascaradas e estado de descoberta opt-in.

Nenhuma credencial bruta é exibida nem vazada para logs.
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

from lothyr_ai.providers.registry import ProviderRegistry
from lothyr_ai.ui.desktop.animations import fade_in_widget
from lothyr_ai.ui.desktop.state_view import StateView
from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class ProvidersView(QWidget):
    """Painel de listagem de provedores de modelo configurados."""

    def __init__(
        self,
        registry: ProviderRegistry,
        *,
        palette: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._registry = registry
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

        self._title_lbl = QLabel("Provedores de Modelo")
        self._title_lbl.setObjectName("pageTitle")
        header_layout.addWidget(self._title_lbl)

        self._refresh_btn = QPushButton("↻")
        self._refresh_btn.setObjectName("iconToggleBtn")
        self._refresh_btn.setToolTip("Atualizar lista de provedores")
        self._refresh_btn.clicked.connect(self._refresh)
        header_layout.addStretch(1)
        header_layout.addWidget(self._refresh_btn)

        layout.addWidget(header)

        # Lista de provedores
        self._providers_list = QListWidget()
        self._providers_list.setObjectName("providersList")
        layout.addWidget(self._providers_list, stretch=1)

        # Estado vazio (inicialmente oculto)
        self._state_view = StateView.empty(
            "Nenhum provedor configurado.",
            description="Adicione um provedor para começar a usar.",
            palette=self._palette,
        )
        self._state_view.hide()
        layout.addWidget(self._state_view)

        # Barra de status
        self._status_lbl = QLabel()
        self._status_lbl.setObjectName("muted")
        layout.addWidget(self._status_lbl)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Recarrega a lista de provedores do catálogo."""
        self._refresh()

    def reset_state(self) -> None:
        """Limpa o estado da view quando sai da aba.

        Remove todos os itens da lista, esconde mensagens de estado e
        limpa o status, evitando vazamento de informações entre abas.
        """
        self._providers_list.clear()
        self._state_view.hide()
        self._status_lbl.setText("")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        """Atualiza a lista de provedores."""
        self._providers_list.clear()
        self._state_view.hide()
        self._status_lbl.setText("")

        try:
            providers = self._registry.list_providers()
        except Exception as exc:  # noqa: BLE001 - sanitizar falha do catálogo
            self._providers_list.hide()
            self._state_view.set_state(
                "error",
                "Erro ao carregar provedores.",
                str(exc),
            )
            self._state_view.show()
            self._status_lbl.setText("Erro ao carregar provedores.")
            return

        if not providers:
            self._providers_list.hide()
            self._state_view.set_state(
                "empty",
                "Nenhum provedor configurado.",
                "Adicione um provedor para começar a usar.",
            )
            self._state_view.show()
            self._status_lbl.setText("Nenhum provedor configurado.")
            return

        self._providers_list.show()

        for provider in providers:
            item_text = (
                f"{provider.id}  [{provider.kind}]"
                f"{'  ·  descoberta' if provider.discovery_enabled else ''}"
            )
            item = QListWidgetItem(item_text)
            item.setData(Qt.ItemDataRole.UserRole, provider.id)
            item.setToolTip(
                f"base_url: {provider.base_url or '—'}\n"
                f"env_var: {provider.env_var or '—'}\n"
                f"secret_ref: {provider.secret_ref or '—'}\n"
                f"credencial: {self._registry.get_masked_credential(provider.id) or '—'}"
            )
            self._providers_list.addItem(item)

        discovery_ids = self._registry.discovery_enabled()
        enabled_count = len(discovery_ids)
        total_count = len(providers)
        self._status_lbl.setText(
            f"{total_count} provedor(es) configurado(s), "
            f"{enabled_count} com descoberta habilitada."
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def showEvent(self, event: Any) -> None:  # type: ignore[override]
        super().showEvent(event)
        fade_in_widget(self, duration=200, parent=self)
