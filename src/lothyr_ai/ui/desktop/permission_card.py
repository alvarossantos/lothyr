"""Cartão de permissão para aprovações de ações de agente.

Exibe uma solicitação de permissão com:
- Descrição da ação
- Tipo de recurso (comando, arquivo, rede, etc.)
- Botões Aprovar/Rejeitar
- Timeout automático
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class PermissionCard(QFrame):
    """Cartão de permissão para solicitações de aprovação de ação."""

    def __init__(
        self,
        *,
        action_id: str,
        action_description: str,
        resource_type: str = "command",
        on_approve: Callable[[str], None] | None = None,
        on_reject: Callable[[str], None] | None = None,
        timeout_seconds: float = 30.0,
        palette: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._action_id = action_id
        self._on_approve = on_approve
        self._on_reject = on_reject
        self._palette = palette or resolve_desktop_palette()
        self._timeout_seconds = timeout_seconds
        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_timeout)

        self.setObjectName("permissionCard")
        self.setFrameStyle(QFrame.Shape.StyledPanel)
        self.setMinimumWidth(420)
        self._build_ui(action_description, resource_type)
        self._start_timeout()

    def _build_ui(self, action_description: str, resource_type: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Cabeçalho com tipo de recurso
        header = QHBoxLayout()
        type_lbl = QLabel(resource_type.upper(), objectName="permType")
        type_lbl.setStyleSheet(
            f"color: {self._palette.info}; font-size: 11px; font-weight: 700; "
            f"text-transform: uppercase;"
        )
        header.addWidget(type_lbl)
        header.addStretch(1)
        close_btn = QPushButton("×", objectName="permCloseBtn")
        close_btn.setFixedSize(24, 24)
        close_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; "
            f"color: {self._palette.muted}; font-size: 16px; }}"
            f"QPushButton:hover {{ color: {self._palette.fg}; }}"
        )
        close_btn.clicked.connect(self.reject_action)
        header.addWidget(close_btn)
        layout.addLayout(header)

        # Descrição da ação
        desc_lbl = QLabel(action_description)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet(
            f"color: {self._palette.fg}; font-size: 14px; "
            f"margin-bottom: 4px;"
        )
        layout.addWidget(desc_lbl)

        # ID da ação (muted)
        id_lbl = QLabel(f"Ação: {self._action_id[:8]}...")
        id_lbl.setStyleSheet(
            f"color: {self._palette.muted}; font-size: 11px; font-family: monospace;"
        )
        layout.addWidget(id_lbl)

        # Botões de ação
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        reject_btn = QPushButton("Rejeitar", objectName="permRejectBtn")
        reject_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background: {self._palette.surface_alt};"
            f"  border: 1px solid {self._palette.border};"
            f"  border-radius: 6px;"
            f"  color: {self._palette.fg};"
            f"  padding: 6px 16px;"
            f"  font-size: 13px;"
            f"}}"
            f"QPushButton:hover {{ border-color: {self._palette.error}; }}"
        )
        reject_btn.clicked.connect(self.reject_action)
        btn_row.addWidget(reject_btn)

        approve_btn = QPushButton("Aprovar", objectName="permApproveBtn")
        approve_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background: {self._palette.success};"
            f"  border: none;"
            f"  border-radius: 6px;"
            f"  color: {self._palette.fg};"
            f"  padding: 6px 16px;"
            f"  font-size: 13px;"
            f"}}"
            f"QPushButton:hover {{ background: {self._palette.success}; opacity: 0.9; }}"
        )
        approve_btn.clicked.connect(self.approve_action)
        btn_row.addWidget(approve_btn)

        layout.addLayout(btn_row)

        # Barra de progresso do timeout
        self._timeout_bar = QProgressBar()
        self._timeout_bar.setRange(0, 100)
        self._timeout_bar.setValue(100)
        self._timeout_bar.setTextVisible(False)
        self._timeout_bar.setFixedHeight(4)
        layout.addWidget(self._timeout_bar)

        # Iniciar animação de regresso do timeout
        self._timeout_elapsed = 0.0
        self._timeout_tick = QTimer(self)
        self._timeout_tick.setInterval(100)
        self._timeout_tick.timeout.connect(self._update_timeout_bar)
        self._timeout_tick.start()

    def _start_timeout(self) -> None:
        self._timeout_timer.start(int(self._timeout_seconds * 1000))

    def _update_timeout_bar(self) -> None:
        self._timeout_elapsed += 0.1
        progress = max(0, 100 - int((self._timeout_elapsed / self._timeout_seconds) * 100))
        self._timeout_bar.setValue(progress)

    def _on_timeout(self) -> None:
        self._timeout_tick.stop()
        self.reject_action()

    def approve_action(self) -> None:
        self._timeout_tick.stop()
        self._timeout_timer.stop()
        if self._on_approve:
            self._on_approve(self._action_id)
        self.deleteLater()

    def reject_action(self) -> None:
        self._timeout_tick.stop()
        self._timeout_timer.stop()
        if self._on_reject:
            self._on_reject(self._action_id)
        self.deleteLater()
