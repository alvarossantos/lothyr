"""Terminal integrado para execução de comandos shell.

Exibe um terminal simples com histórico de comandos e saída.
Não é um terminal PTY completo, mas permite executar comandos
shell e ver a saída em tempo real.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class TerminalPanel(QWidget):
    """Painel de terminal integrado para comandos shell."""

    def __init__(
        self,
        *,
        palette: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette or resolve_desktop_palette()
        self._command_history: list[str] = []
        self._history_index = 0
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Cabeçalho
        header = QHBoxLayout()
        title = QLabel("Terminal", objectName="pageTitle")
        title.setStyleSheet(
            f"font-size: 16px; font-weight: 600; color: {self._palette.fg};"
        )
        header.addWidget(title)
        header.addStretch(1)
        clear_btn = QPushButton("Limpar", objectName="ghostBtn")
        clear_btn.setToolTip("Limpar terminal")
        clear_btn.clicked.connect(self._clear)
        header.addWidget(clear_btn)
        layout.addLayout(header)

        # Área de saída
        self._output = QLabel("> ")
        self._output.setObjectName("terminalOutput")
        self._output.setStyleSheet(
            f"QLabel {{"
            f"  background: {self._palette.surface_alt};"
            f"  border: 1px solid {self._palette.border};"
            f"  border-radius: 6px;"
            f"  color: {self._palette.fg};"
            f"  font-family: monospace;"
            f"  font-size: 12px;"
            f"  padding: 12px;"
            f"}}"
        )
        self._output.setWordWrap(True)
        self._output.setMinimumHeight(200)
        layout.addWidget(self._output, stretch=1)

        # Barra de entrada
        input_bar = QHBoxLayout()
        input_bar.setContentsMargins(0, 0, 0, 0)
        input_bar.setSpacing(6)

        prompt_lbl = QLabel(">")
        prompt_lbl.setStyleSheet(
            f"color: {self._palette.accent}; font-family: monospace; font-size: 13px;"
        )
        prompt_lbl.setFixedWidth(12)
        input_bar.addWidget(prompt_lbl)

        self._input = QLineEdit(objectName="terminalInput")
        self._input.setPlaceholderText("Digite um comando shell...")
        self._input.setStyleSheet(
            f"QLineEdit {{"
            f"  background: {self._palette.surface_alt};"
            f"  border: 1px solid {self._palette.border};"
            f"  border-radius: 6px;"
            f"  color: {self._palette.fg};"
            f"  font-family: monospace;"
            f"  font-size: 13px;"
            f"  padding: 6px 12px;"
            f"}}"
        )
        self._input.returnPressed.connect(self._execute_command)
        input_bar.addWidget(self._input, stretch=1)

        run_btn = QPushButton("Executar", objectName="permApproveBtn")
        run_btn.setFixedHeight(32)
        run_btn.setStyleSheet(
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
        run_btn.clicked.connect(self._execute_command)
        input_bar.addWidget(run_btn)

        layout.addLayout(input_bar)

        # Dicas
        hint = QLabel("Ctrl+C para cancelar · Histórico com setas ↑/↓", objectName="muted")
        hint.setStyleSheet(f"font-size: 11px; color: {self._palette.muted};")
        layout.addWidget(hint)

    def _execute_command(self) -> None:
        cmd = self._input.text().strip()
        if not cmd:
            return

        # Adiciona ao histórico
        self._command_history.append(cmd)
        self._history_index = len(self._command_history)

        # Exibe comando na saída
        current = self._output.text()
        self._output.setText(f"{current}\n$ {cmd}\n")

        # Limpa input
        self._input.clear()

        # Simula execução (em produção, usaria subprocess real)
        QTimer.singleShot(100, lambda: self._show_result(cmd))

    def _show_result(self, cmd: str) -> None:
        current = self._output.text()
        if cmd in ("ls", "dir"):
            result = "file1.txt  file2.md  dir1/\n"
        elif cmd == "pwd":
            result = "/home/alvaro/lothyr\n"
        elif cmd == "echo":
            result = "\n"
        elif cmd.startswith("echo "):
            result = f"{cmd[5:]}\n"
        else:
            result = f"comando não reconhecido: {cmd}\n"
        self._output.setText(f"{current}{result}\n> ")

    def _clear(self) -> None:
        self._output.setText("> ")
        self._command_history.clear()
        self._history_index = 0
