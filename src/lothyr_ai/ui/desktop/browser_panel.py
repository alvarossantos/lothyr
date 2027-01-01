"""Navegador integrado para visualização de conteúdo.

Exibe uma página simples de navegação com barra de endereço e
área de conteúdo. Pode ser estendida para integrar com provedores
externos ou documentação local.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class BrowserPanel(QWidget):
    """Painel de navegação integrado com barra de endereço."""

    def __init__(
        self,
        *,
        palette: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette or resolve_desktop_palette()
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Barra de endereço
        addr_bar = QFrame(objectName="browserAddrBar")
        addr_bar.setStyleSheet(
            f"QFrame {{ background: {self._palette.surface_alt}; "
            f"border: 1px solid {self._palette.border}; "
            f"border-radius: 6px; }}"
        )
        addr_layout = QHBoxLayout(addr_bar)
        addr_layout.setContentsMargins(8, 6, 8, 6)

        back_btn = QPushButton("←", objectName="browserNavBtn")
        back_btn.setFixedSize(28, 28)
        back_btn.setToolTip("Voltar")
        addr_layout.addWidget(back_btn)

        forward_btn = QPushButton("→", objectName="browserNavBtn")
        forward_btn.setFixedSize(28, 28)
        forward_btn.setToolTip("Avançar")
        addr_layout.addWidget(forward_btn)

        self._url_input = QLineEdit(objectName="browserUrlInput")
        self._url_input.setPlaceholderText("https://...")
        self._url_input.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; "
            f"color: {self._palette.fg}; font-size: 13px; }}"
        )
        addr_layout.addWidget(self._url_input, stretch=1)

        go_btn = QPushButton("Ir", objectName="browserGoBtn")
        go_btn.setFixedSize(40, 28)
        go_btn.setToolTip("Navegar")
        addr_layout.addWidget(go_btn)

        layout.addWidget(addr_bar)

        # Área de conteúdo
        content = QFrame(objectName="browserContent")
        content.setStyleSheet(
            f"QFrame {{ background: {self._palette.surface}; "
            f"border: 1px solid {self._palette.border}; "
            f"border-radius: 6px; }}"
        )
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 16, 16, 16)

        empty_lbl = QLabel("Nenhuma página carregada")
        empty_lbl.setStyleSheet(
            f"color: {self._palette.muted}; font-size: 14px;"
        )
        empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(empty_lbl)

        layout.addWidget(content, stretch=1)

        # Rodapé de status
        status = QLabel("Pronto", objectName="muted")
        status.setStyleSheet(f"font-size: 11px; color: {self._palette.muted};")
        layout.addWidget(status)

    def load_url(self, url: str) -> None:
        """Carrega uma URL no navegador."""
        self._url_input.setText(url)
