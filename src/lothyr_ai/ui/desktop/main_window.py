"""Main PySide6 window mirroring the LOTHYR Figma desktop design."""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.context.knowledge_store import KnowledgeStoreError
from lothyr_ai.context.runtime import open_knowledge_runtime
from lothyr_ai.ui.desktop.theme import (
    DESKTOP_PALETTES,
    build_stylesheet,
    resolve_desktop_palette,
)
from lothyr_ai.ui.desktop.worker import TurnWorker
from lothyr_ai.ui.tui import save_theme


class LothyrMainWindow(QMainWindow):
    """Three-column desktop interface for LOTHYR."""

    def __init__(self, *, theme_name: str | None = None) -> None:
        super().__init__()
        self._palette = resolve_desktop_palette(theme_name)
        self._worker: TurnWorker | None = None
        self._current_reply = ""
        self._turn_prefix_inserted = False

        self.setWindowTitle("LOTHYR")
        self.resize(1360, 820)
        self._build_ui()
        self._apply_theme(self._palette.name, persist=False)
        self._append_system(
            "LOTHYR Desktop iniciado. Selecione um agente ou envie uma pergunta sobre o vault."
        )

    def _build_ui(self) -> None:
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(12)

        outer.addWidget(self._build_sidebar())
        outer.addWidget(self._build_chat_area(), stretch=1)
        outer.addWidget(self._build_right_panel())

        QShortcut(QKeySequence("Escape"), self, activated=self._cancel_turn)

    def _build_sidebar(self) -> QFrame:
        panel = QFrame(objectName="sidebar")
        panel.setFixedWidth(250)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        layout.addWidget(QLabel("LOTHYR", objectName="brandTitle"))

        new_btn = QPushButton("+ Nova sessão", objectName="primaryBtn")
        new_btn.clicked.connect(self._new_session)
        layout.addWidget(new_btn)

        mem_btn = QPushButton("◈ Memória (Vault XDG)", objectName="navBtn")
        mem_btn.clicked.connect(self._show_vault_notes)
        layout.addWidget(mem_btn)

        layout.addWidget(QLabel("SESSÕES", objectName="sectionTitle"))
        self._sessions_list = QListWidget()
        self._sessions_list.addItems(["Sessão Principal", "Pesquisa de libs", "Revisar PR"])
        self._sessions_list.setCurrentRow(0)
        self._sessions_list.setMaximumHeight(110)
        layout.addWidget(self._sessions_list)

        layout.addWidget(QLabel("AGENTES", objectName="sectionTitle"))
        agents = QListWidget()
        agents.addItems(["● Arquiteto  (coordena)", "● Programador  (código)", "● Revisor  (testes)"])
        agents.setMaximumHeight(105)
        layout.addWidget(agents)

        layout.addWidget(QLabel("PROVIDERS", objectName="sectionTitle"))
        providers = QListWidget()
        providers.addItems(["● Codex  (stdio)", "● Vault XDG  (FTS5)", "○ Ollama  (local)"])
        providers.setMaximumHeight(105)
        layout.addWidget(providers)

        layout.addStretch(1)

        layout.addWidget(QLabel("APARÊNCIA", objectName="sectionTitle"))
        self._theme_combo = QComboBox()
        self._theme_combo.addItems(list(DESKTOP_PALETTES.keys()))
        self._theme_combo.setCurrentText(self._palette.name)
        self._theme_combo.currentTextChanged.connect(
            lambda name: self._apply_theme(name, persist=True)
        )
        layout.addWidget(self._theme_combo)
        return panel

    def _build_chat_area(self) -> QFrame:
        area = QFrame(objectName="chatArea")
        layout = QVBoxLayout(area)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.addWidget(QLabel("Sessão Principal", objectName="chatTitle"))
        title_box.addWidget(QLabel("Agente principal: Arquiteto", objectName="muted"))
        header.addLayout(title_box)
        header.addStretch(1)

        cwd = str(Path.cwd()).replace(str(Path.home()), "~")
        cwd_lbl = QLabel(f"  {cwd}  ", objectName="muted")
        cwd_frame = QFrame(objectName="chip")
        cwd_l = QHBoxLayout(cwd_frame)
        cwd_l.setContentsMargins(6, 3, 6, 3)
        cwd_l.addWidget(cwd_lbl)
        header.addWidget(cwd_frame)

        self._agent_combo = QComboBox()
        self._agent_combo.addItems(["codex", "local-preview"])
        header.addWidget(self._agent_combo)
        layout.addLayout(header)

        self._transcript = QTextEdit(objectName="transcript")
        self._transcript.setReadOnly(True)
        layout.addWidget(self._transcript, stretch=1)

        composer = QFrame(objectName="composer")
        comp_layout = QVBoxLayout(composer)
        comp_layout.setContentsMargins(12, 10, 12, 10)
        comp_layout.setSpacing(8)

        self._prompt = QTextEdit(objectName="promptInput")
        self._prompt.setPlaceholderText("Peça algo... use @agente ou /comando")
        self._prompt.setFixedHeight(68)
        comp_layout.addWidget(self._prompt)

        actions = QHBoxLayout()
        self._status_lbl = QLabel("Pronto", objectName="muted")
        actions.addWidget(self._status_lbl)
        actions.addStretch(1)

        self._stop_btn = QPushButton("■ Parar agente")
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._cancel_turn)
        actions.addWidget(self._stop_btn)

        self._send_btn = QPushButton("Enviar ↵", objectName="primaryBtn")
        self._send_btn.clicked.connect(self._send_message)
        actions.addWidget(self._send_btn)

        comp_layout.addLayout(actions)
        layout.addWidget(composer)
        return area

    def _build_right_panel(self) -> QFrame:
        panel = QFrame(objectName="rightPanel")
        panel.setFixedWidth(280)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        ctx_card = QFrame(objectName="card")
        ctx_l = QVBoxLayout(ctx_card)
        ctx_l.setContentsMargins(10, 10, 10, 10)
        self._ctx_label = QLabel("Contexto: 0%")
        ctx_l.addWidget(self._ctx_label)
        self._ctx_bar = QProgressBar(objectName="ctxBar")
        self._ctx_bar.setRange(0, 100)
        self._ctx_bar.setValue(0)
        self._ctx_bar.setTextVisible(False)
        ctx_l.addWidget(self._ctx_bar)
        layout.addWidget(ctx_card)

        layout.addWidget(QLabel("ÁRVORE DE AGENTES", objectName="sectionTitle"))
        tree_lbl = QLabel(
            "● Arquiteto (coordenando)\n"
            "  ├─ ✓ Contexto (Vault XDG)\n"
            "  ├─ ● Codex (pronto)\n"
            "  └─ ○ Revisor (na fila)",
            objectName="muted",
        )
        tree_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(tree_lbl)

        layout.addWidget(QLabel("FONTES DO VAULT", objectName="sectionTitle"))
        self._sources_list = QListWidget()
        self._sources_list.setMaximumHeight(160)
        layout.addWidget(self._sources_list)

        layout.addStretch(1)
        return panel

    def _apply_theme(self, theme_name: str, *, persist: bool) -> None:
        self._palette = resolve_desktop_palette(theme_name)
        self.setStyleSheet(build_stylesheet(self._palette))
        if persist:
            save_theme(self._palette.name)

    def _append_html(self, snippet: str) -> None:
        cursor = self._transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertHtml(snippet)
        self._transcript.setTextCursor(cursor)
        self._transcript.ensureCursorVisible()

    def _append_system(self, text: str) -> None:
        safe = html.escape(text)
        self._append_html(f'<p style="color:{self._palette.muted}; margin:4px 0;">{safe}</p>')

    def _new_session(self) -> None:
        self._transcript.clear()
        self._sources_list.clear()
        self._ctx_bar.setValue(0)
        self._ctx_label.setText("Contexto: 0%")
        self._append_system("Nova sessão iniciada.")

    def _show_vault_notes(self) -> None:
        try:
            with open_knowledge_runtime() as runtime:
                notes = [n.path for n in runtime.store.list_notes()]
        except KnowledgeStoreError as exc:
            self._append_system(f"Erro ao ler vault: {exc}")
            return

        if not notes:
            self._append_system("Vault XDG vazio.")
            return
        self._append_system(f"Notas no vault ({len(notes)}): {', '.join(notes)}")

    def _send_message(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        query = self._prompt.toPlainText().strip()
        if not query:
            return
        self._prompt.clear()

        safe_q = html.escape(query).replace("\n", "<br>")
        self._append_html(
            f'<div style="background:{self._palette.surface_alt}; padding:8px 10px; '
            f'border-radius:8px; margin:8px 0;"><b>você</b> &rsaquo; {safe_q}</div>'
        )

        agent_name = self._agent_combo.currentText()
        self._current_reply = ""
        self._turn_prefix_inserted = False
        self._set_busy(True)

        worker = TurnWorker(query, agent_name=agent_name)
        worker.sources_ready.connect(self._on_sources_ready)
        worker.delta_received.connect(self._on_delta)
        worker.turn_finished.connect(self._on_finished)
        worker.turn_cancelled.connect(self._on_cancelled)
        worker.turn_failed.connect(self._on_failed)
        worker.finished.connect(lambda: self._set_busy(False))
        self._worker = worker
        worker.start()

    def _set_busy(self, busy: bool) -> None:
        self._send_btn.setEnabled(not busy)
        self._stop_btn.setEnabled(busy)
        self._status_lbl.setText("Executando..." if busy else "Pronto")

    def _on_sources_ready(self, sources: list[str], ctx_pct: int) -> None:
        self._sources_list.clear()
        for src in sources:
            self._sources_list.addItem(src)
        self._ctx_bar.setValue(ctx_pct)
        self._ctx_label.setText(f"Contexto: {ctx_pct}%")
        if sources:
            self._append_system(f"[fontes: {', '.join(sources)}]")

    def _ensure_reply_prefix(self) -> None:
        if not self._turn_prefix_inserted:
            agent = html.escape(self._agent_combo.currentText())
            self._append_html(
                f'<p style="margin:6px 0 2px 0;">'
                f'<b style="color:{self._palette.accent};">{agent}</b> &rsaquo; </p>'
            )
            self._turn_prefix_inserted = True

    def _on_delta(self, delta: str) -> None:
        self._ensure_reply_prefix()
        self._current_reply += delta
        cursor = self._transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(delta)
        self._transcript.setTextCursor(cursor)
        self._transcript.ensureCursorVisible()

    def _on_finished(self, content: str) -> None:
        if not self._current_reply and content:
            self._ensure_reply_prefix()
            cursor = self._transcript.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertText(content)
            self._transcript.setTextCursor(cursor)
            self._transcript.ensureCursorVisible()

    def _on_cancelled(self) -> None:
        self._append_html(
            f'<p style="color:{self._palette.warning}; margin:4px 0;">[turno cancelado]</p>'
        )

    def _on_failed(self, message: str) -> None:
        safe = html.escape(message)
        self._append_html(
            f'<p style="color:{self._palette.error}; margin:4px 0;">Erro: {safe}</p>'
        )

    def _cancel_turn(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel_turn()


def run_desktop_app(*, theme_name: str | None = None) -> int:
    """Launch the PySide6 desktop application."""
    app = QApplication.instance() or QApplication([])
    window = LothyrMainWindow(theme_name=theme_name)
    window.show()
    return int(app.exec())
