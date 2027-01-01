"""Compositor de chat da UI desktop LOTHYR.

Contém a área de entrada de mensagem, envio/cancelamento de turnos,
execução de shell em background, seleção de agente/modelo e renderização
de bolhas de mensagem.
"""

from __future__ import annotations

import html
import time
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.context.knowledge_store import KnowledgeStoreError
from lothyr_ai.context.runtime import open_knowledge_runtime
from lothyr_ai.ui.desktop.animations import fade_in_widget
from lothyr_ai.ui.desktop.message_bubble import MessageBubble
from lothyr_ai.ui.desktop.worker import ShellWorker, TurnWorker

if TYPE_CHECKING:
    from lothyr_ai.ui.desktop.main_window import LothyrMainWindow


def html_escape(text: str) -> str:
    return html.escape(text)


def _model_spec_by_id(model_id: str) -> object:
    """Importação tardia para evitar ciclo com main_window."""
    from lothyr_ai.ui.desktop.main_window import _model_spec_by_id as _msb

    return _msb(model_id)


class ChatComposer:
    """Encapsula a área de entrada de mensagem e lógica de envio/cancelamento."""

    def __init__(self, window: LothyrMainWindow) -> None:
        self._w = window
        self._composer_widget = None

    # ------------------------------------------------------------------
    # UI construction (called by MainWindow._build_composer)
    # ------------------------------------------------------------------

    def build(self) -> None:
        """Constrói a UI do compositor como atributos da window."""
        w = self._w

        composer = QFrame(objectName="composer")
        comp_layout = QVBoxLayout(composer)
        comp_layout.setContentsMargins(12, 10, 10, 8)
        comp_layout.setSpacing(6)

        w._prompt = QTextEdit(objectName="promptInput")
        w._prompt.setPlaceholderText("Peça algo, / para comandos, @ para contexto...")
        w._prompt.setFixedHeight(58)
        comp_layout.addWidget(w._prompt)

        actions = QHBoxLayout()
        actions.setSpacing(4)

        w._plus_btn = QPushButton("+", objectName="ghostBtn")
        w._plus_btn.setToolTip("Anexar arquivo ou inserir comando (Ctrl+U)")
        w._plus_btn.clicked.connect(w._open_plus_menu)
        actions.addWidget(w._plus_btn)

        agent = w._current_agent()
        w._agent_btn = QPushButton(
            f"{agent.name if agent else 'Agente'} ▾", objectName="ghostBtn"
        )
        w._agent_btn.setToolTip("Selecionar agente para esta sessão")
        w._agent_btn.clicked.connect(w._open_agent_menu)
        actions.addWidget(w._agent_btn)

        w._model_btn = QPushButton(w._format_model_btn_label(), objectName="modelBtn")
        w._model_btn.setToolTip("Selecionar modelo / provider")
        w._model_btn.clicked.connect(w._open_model_menu)
        actions.addWidget(w._model_btn)

        w._status_lbl = QLabel("", objectName="muted")
        actions.addWidget(w._status_lbl)
        actions.addStretch(1)

        w._stop_btn = QPushButton("■ Parar", objectName="ghostBtn")
        w._stop_btn.setVisible(False)
        w._stop_btn.clicked.connect(w._cancel_turn)
        actions.addWidget(w._stop_btn)

        w._send_btn = QPushButton("↑", objectName="sendIconBtn")
        w._send_btn.setToolTip("Enviar (Ctrl+Enter)")
        w._send_btn.clicked.connect(w._send_message)
        actions.addWidget(w._send_btn)

        w._shell_exit_hint = QPushButton("Sair  ESC", objectName="ghostBtn")
        w._shell_exit_hint.setVisible(False)
        w._shell_exit_hint.clicked.connect(lambda: w._set_shell_mode(False))
        actions.addWidget(w._shell_exit_hint)

        comp_layout.addLayout(actions)

        w._completion_list = QListWidget()
        w._completion_list.setObjectName("card")
        w._completion_list.setMaximumHeight(220)
        w._completion_list.setVisible(False)
        w._completion_list.itemClicked.connect(w._apply_completion_item)
        w._completion_list.itemActivated.connect(w._apply_completion_item)

        w._prompt.textChanged.connect(w._on_prompt_changed)

        wrapper = QWidget()
        w_layout = QVBoxLayout(wrapper)
        w_layout.setContentsMargins(0, 0, 0, 0)
        w_layout.setSpacing(6)
        w_layout.addWidget(w._completion_list)
        w_layout.addWidget(composer)

        w._composer_widget = wrapper

    # ------------------------------------------------------------------
    # Prompt handling
    # ------------------------------------------------------------------

    def on_prompt_changed(self) -> None:
        w = self._w
        raw = w._prompt.toPlainText()
        if not w._shell_mode and raw == "!":
            w._set_shell_mode(True)
            return
        if w._shell_mode:
            w._completion_list.setVisible(False)
            return

        stripped = raw.lstrip()
        if stripped.startswith("/"):
            w._completion_mode = "/"
            w._populate_slash_completions(stripped[1:].lower())
            return

        at_idx = raw.rfind("@")
        if at_idx != -1 and (at_idx == 0 or raw[at_idx - 1].isspace()):
            token = raw[at_idx + 1 :]
            if " " not in token and "\n" not in token:
                w._completion_mode = "@"
                w._populate_at_completions(token.lower())
                return

        w._completion_mode = ""
        w._completion_list.setVisible(False)

    def populate_slash_completions(self, query: str) -> None:
        w = self._w
        commands = (
            ("/new", "Iniciar uma nova sessão"),
            ("/vault", "Listar notas disponíveis no Vault XDG"),
            ("/history", "Abrir histórico de chats"),
            ("/automations", "Abrir tela de automações"),
            ("/model", "Alternar modelo / provider"),
            ("/agent", "Alternar agente ativo"),
            ("/clear", "Limpar texto do campo de envio"),
        )
        w._completion_list.clear()
        for cmd, desc in commands:
            if query and query not in cmd.lower() and query not in desc.lower():
                continue
            item = QListWidgetItem(f"{cmd}   —   {desc}")
            item.setData(Qt.ItemDataRole.UserRole, cmd)
            w._completion_list.addItem(item)
        visible = w._completion_list.count() > 0
        w._completion_list.setVisible(visible)
        if visible:
            w._completion_list.setCurrentRow(0)

    def populate_at_completions(self, token: str) -> None:
        w = self._w
        if not w._vault_note_cache:
            try:
                with open_knowledge_runtime() as runtime:
                    w._vault_note_cache = [n.path for n in runtime.store.list_notes()]
            except KnowledgeStoreError:
                w._vault_note_cache = []

        w._completion_list.clear()
        for agent in w._agents:
            label = f"@{agent.id}   —   {agent.name}"
            if agent.role:
                label += f" ({agent.role})"
            if token and token not in agent.id.lower() and token not in agent.name.lower():
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, f"@{agent.id}")
            w._completion_list.addItem(item)

        for note in w._vault_note_cache:
            if token and token not in note.lower():
                continue
            item = QListWidgetItem(f"@{note}   —   Nota do Vault")
            item.setData(Qt.ItemDataRole.UserRole, f"@{note}")
            w._completion_list.addItem(item)

        visible = w._completion_list.count() > 0
        w._completion_list.setVisible(visible)
        if visible:
            w._completion_list.setCurrentRow(0)

    def apply_completion_item(self, item) -> None:
        w = self._w
        value = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(value, str):
            return
        w._completion_list.setVisible(False)
        if w._completion_mode == "/":
            w._prompt.clear()
            if value == "/new":
                w._new_session()
            elif value == "/vault":
                w._show_vault_notes()
            elif value == "/history":
                w._show_history_page()
            elif value == "/automations":
                w._show_automations_page()
            elif value == "/model":
                w._open_model_menu()
            elif value == "/agent":
                w._open_agent_menu()
            elif value == "/clear":
                w._prompt.clear()
            return

        if w._completion_mode == "@":
            raw = w._prompt.toPlainText()
            at_idx = raw.rfind("@")
            prefix = raw[:at_idx] if at_idx != -1 else raw
            w._prompt.setPlainText(f"{prefix}{value} ")
            cursor = w._prompt.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            w._prompt.setTextCursor(cursor)
            w._prompt.setFocus()

    # ------------------------------------------------------------------
    # Send message
    # ------------------------------------------------------------------

    def send_message(self) -> None:
        w = self._w
        if w._worker is not None and w._worker.isRunning():
            return
        query = w._prompt.toPlainText().strip()
        if not query:
            return
        w._prompt.clear()
        w._completion_list.setVisible(False)
        if w._shell_mode:
            w._run_shell_command(query)
            return

        if not w._session_started:
            w._chat_title = w._title_from_query(query)
            w._title_lbl.setText(w._chat_title)
            w._session_started = True
            w._save_active_session_state()
            w._refresh_sidebar_sessions()
            w._render_tabs()
            w._enter_chat_mode()

        now_str = datetime.now().strftime("%H:%M")
        w._turn_start_time = time.monotonic()
        w._activity_counts = {"search": 0, "web": 0, "tool": 0}
        w._active_assistant_bubble = None
        bubble = MessageBubble(
            is_user=True,
            palette=w._palette,
            on_copy=w._copy_raw_text,
            parent=w._messages_col,
        )
        bubble.set_user_text(query, f"Hoje, {now_str}")
        w._insert_message_bubble(bubble)
        w.hide_empty_state()

        w._current_reply = ""
        w._turn_prefix_inserted = False
        w._set_busy(True)

        worker = TurnWorker(
            query,
            agent_name=w._current_model,
            cwd=w._workspace_dir,
            connected=getattr(w, "_connected_session", None),
            reasoning=w._current_reasoning,
        )
        if hasattr(worker, "activity_steps_updated"):
            worker.activity_steps_updated.connect(w._on_activity_steps_updated)
        elif hasattr(worker, "activity_updated"):
            worker.activity_updated.connect(w._on_activity_updated)
        worker.sources_ready.connect(w._on_sources_ready)
        worker.delta_received.connect(w._on_delta)
        worker.turn_finished.connect(w._on_finished)
        worker.turn_cancelled.connect(w._on_cancelled)
        worker.turn_failed.connect(w._on_failed)
        worker.finished.connect(lambda: w._set_busy(False))
        worker.finished.connect(w._persist_worker_session)
        w._worker = worker
        worker.start()

    def persist_worker_session(self, worker: TurnWorker) -> None:
        """Guarda a sessão do agente entre turnos para reutilização."""
        w = self._w
        connected = getattr(worker, "_connected", None)
        if connected is not None:
            w._connected_session = connected

    # ------------------------------------------------------------------
    # Shell command
    # ------------------------------------------------------------------

    def run_shell_command(self, cmd: str) -> None:
        w = self._w
        if not w._session_started:
            w._chat_title = w._title_from_query(f"$ {cmd}")
            w._title_lbl.setText(w._chat_title)
            w._session_started = True
            w._save_active_session_state()
            w._refresh_sidebar_sessions()
            w._render_tabs()
            w._enter_chat_mode()

        safe_cmd = html_escape(cmd)
        w._append_html(
            f'<div style="background:{w._palette.surface_alt}; padding:8px 10px; '
            f'border-radius:8px; margin:8px 0; font-family:monospace;">'
            f'<b style="color:{w._palette.accent};">$ {safe_cmd}</b>'
            f'<pre style="margin:6px 0 4px 0; white-space:pre-wrap;">Executando...</pre>'
            f'</div>'
        )

        w._worker = ShellWorker(cmd, cwd=w._workspace_dir)
        w._worker.output_ready.connect(w._on_shell_output_ready)
        w._worker.finished.connect(lambda: w._set_busy(False))
        w._worker.start()

    def on_shell_output_ready(self, output: str, exit_code: int) -> None:
        w = self._w
        safe_out = html_escape(output.rstrip() or "(sem saída)")
        color = w._palette.success if exit_code == 0 else w._palette.error
        w._append_html(
            f'<div style="background:{w._palette.surface_alt}; padding:8px 10px; '
            f'border-radius:8px; margin:8px 0; font-family:monospace;">'
            f'<pre style="margin:6px 0 4px 0; white-space:pre-wrap;">{safe_out}</pre>'
            f'<span style="color:{color}; font-size:11px;">exit {exit_code}</span>'
            f'</div>'
        )

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def on_sources_ready(self, sources: list[str], ctx_pct: int) -> None:
        w = self._w
        w._sources_list.clear()
        for src in sources:
            w._sources_list.addItem(src)
        w._ctx_pct = ctx_pct
        w._ctx_bar.setValue(ctx_pct)
        w._ctx_label.setText(f"Contexto: {ctx_pct}%")
        w._collapsed_ctx_btn.setText(f"○ {ctx_pct}%")
        w._has_active_context = bool(sources)
        w._refresh_agent_tree(busy=bool(w._worker and w._worker.isRunning()))
        if sources:
            w._append_system(f"[fontes: {', '.join(sources)}]")
        w._save_active_session_state()

    def on_delta(self, delta: str) -> None:
        w = self._w
        if not hasattr(w, "_current_reply_rendered"):
            w._current_reply_rendered = ""
        w._current_reply += delta
        w._typing_buffer += delta
        if not w._typing_timer.isActive():
            w._typing_timer.start()

    def on_finished(self, content: str) -> None:
        w = self._w
        w._typing_timer.stop()
        w._typing_buffer = ""
        final_text = content or w._current_reply
        if not final_text:
            if w._active_assistant_bubble is not None:
                w._active_assistant_bubble.set_thought("")
            return
        elapsed = max(0.1, time.monotonic() - w._turn_start_time) if w._turn_start_time else 0.1
        est_tokens = max(1, len(final_text) / 4.0)
        tok_s = est_tokens / elapsed
        spec = _model_spec_by_id(w._current_model)
        meta_line = f"{spec.label} · {elapsed:.1f}s · {tok_s:.1f} tok/s"
        if w._active_assistant_bubble is None:
            w._active_assistant_bubble = MessageBubble(
                is_user=False,
                palette=w._palette,
                on_copy=w._copy_raw_text,
                parent=w._messages_col,
            )
            w._insert_message_bubble(w._active_assistant_bubble)
        w._active_assistant_bubble.set_thought("")
        w._active_assistant_bubble.set_assistant_content(
            final_text,
            w._markdown_to_html(final_text),
            meta_line,
        )
        w._current_reply_rendered = ""
        w._active_assistant_bubble = None
        w._save_active_session_state()

    def on_cancelled(self) -> None:
        w = self._w
        if w._active_assistant_bubble is not None:
            w._active_assistant_bubble.set_thought("")
        w._append_html(
            f'<div style="color:{w._palette.warning}; margin:4px 0;">[turno cancelado]</div>'
        )

    def on_failed(self, message: str) -> None:
        w = self._w
        if w._active_assistant_bubble is not None:
            w._active_assistant_bubble.set_thought("")
        safe = html_escape(message)
        w._append_html(
            f'<div style="color:{w._palette.error}; margin:4px 0;">Erro: {safe}</div>'
        )

    def cancel_turn(self) -> None:
        w = self._w
        if w._completion_list.isVisible():
            w._completion_list.setVisible(False)
            return
        if w._shell_mode:
            w._set_shell_mode(False)
            return
        if w._worker is not None and w._worker.isRunning():
            w._worker.cancel_turn()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def copy_raw_text(self, raw: str) -> None:
        w = self._w
        QApplication.clipboard().setText(raw)
        w._status_lbl.setText("Copiado")

    def insert_message_bubble(self, bubble: MessageBubble) -> None:
        w = self._w
        w._ensure_chat_view()
        count = w._messages_layout.count()
        idx = max(0, count - 1)
        w._messages_layout.insertWidget(idx, bubble)
        fade_in_widget(bubble, duration=200, parent=w)
        QTimer.singleShot(
            0,
            lambda: w._chat_scroll.verticalScrollBar().setValue(
                w._chat_scroll.verticalScrollBar().maximum()
            ),
        )

    def clear_message_bubbles(self) -> None:
        w = self._w
        w._active_assistant_bubble = None
        while w._messages_layout.count() > 1:
            item = w._messages_layout.takeAt(0)
            w_item = item.widget()
            if w_item is not None:
                w_item.deleteLater()
        w.show_empty_state()
