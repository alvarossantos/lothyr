"""Terminal integrado para execução de comandos shell.

Exibe um terminal simples com histórico de comandos e saída.
Executa comandos via ``ShellWorker`` em thread de background, sem
bloquear a UI.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.ui.desktop.theme import resolve_desktop_palette
from lothyr_ai.ui.desktop.worker import ShellWorker


class TerminalPanel(QWidget):
    """Painel de terminal integrado para comandos shell.

    Sinais:
        cwd_changed(Path): emitido quando o diretório de trabalho muda.
    """

    cwd_changed = Signal(object)

    def __init__(
        self,
        *,
        palette: Any = None,
        cwd: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette or resolve_desktop_palette()
        self._cwd = Path(cwd) if cwd is not None else None
        self._command_history: list[str] = []
        self._history_index = 0
        self._worker: ShellWorker | None = None
        self._build_ui()

    @property
    def cwd(self) -> Path | None:
        """Retorna o diretório de trabalho atual do terminal."""
        return self._cwd

    @cwd.setter
    def cwd(self, value: Path | None) -> None:
        self._cwd = Path(value) if value is not None else None
        self.cwd_changed.emit(self._cwd)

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

        # Executa via ShellWorker em background
        self._worker = ShellWorker(cmd, cwd=self._cwd)
        self._worker.output_ready.connect(self._on_shell_output_ready)
        self._worker.start()

    def _on_shell_output_ready(self, output: str, exit_code: int) -> None:
        current = self._output.text()
        color_tag = (
            f"color: {self._palette.success};"
            if exit_code == 0
            else f"color: {self._palette.error};"
        )
        result = f'<span style="{color_tag}">{output.rstrip() or "(sem saída)"}</span>'
        self._output.setText(f"{current}{result}\n> ")

    def _clear(self) -> None:
        self._output.setText("> ")
        self._command_history.clear()
        self._history_index = 0
