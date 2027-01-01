"""MessageBubble: widget de mensagem para o chat desktop LOTHYR.

Exibe mensagens do usuário e do assistente com suporte a:
- Texto rico (Markdown/HTML)
- Deltas de streaming em tempo real
- Metadados (título, timestamp)
- Atividades/ferramentas (search, web, read, tool)
- Cópia de texto bruto
- Estados de thinking e erro
"""

from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.ui.desktop.animations import ThinkingPulse
from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class MessageBubble(QFrame):
    """Native message block with reasoning/activity trail, markdown body, and hover footer."""

    def __init__(
        self,
        *,
        is_user: bool,
        palette: Any = None,
        on_copy=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._is_user = is_user
        self._palette = palette or resolve_desktop_palette()
        self._on_copy = on_copy
        self._raw_text = ""
        self._meta_text = ""
        self._activities: dict[str, tuple[str, str, str]] = {}
        self._counts = {"search": 0, "web": 0, "read": 0, "tool": 0}

        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setStyleSheet("background: transparent; border: none;")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 10, 0, 14)
        outer.setSpacing(6)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        if is_user:
            row.addStretch(1)
            self._bubble = QFrame()
            self._bubble.setStyleSheet(
                f"QFrame {{"
                f"  background-color: {palette.surface_alt};"
                f"  border: 1px solid {palette.border};"
                f"  border-radius: 12px;"
                f"}}"
            )
            bl = QVBoxLayout(self._bubble)
            bl.setContentsMargins(14, 9, 14, 9)
            self._body = QLabel()
            self._body.setMaximumWidth(520)
            self._body.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            self._body.setWordWrap(True)
            self._body.setStyleSheet(
                f"color: {palette.fg}; font-size: 13.5px; background: transparent;"
            )
            bl.addWidget(self._body)
            row.addWidget(self._bubble)
            outer.addLayout(row)

            self._footer = QWidget()
            fl = QHBoxLayout(self._footer)
            fl.setContentsMargins(0, 0, 2, 0)
            fl.setSpacing(6)
            fl.addStretch(1)
        else:
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(6)

            self._thought = QLabel()
            self._thought.setVisible(False)
            self._thought.setWordWrap(True)
            self._thought.setStyleSheet(
                f"color: {palette.muted}; font-size: 12px; background: transparent;"
            )
            col.addWidget(self._thought)

            self._thinking_pulse = ThinkingPulse("Pensando", self)
            self._thinking_pulse.setVisible(False)
            col.addWidget(self._thinking_pulse)

            self._activity_toggle = QPushButton()
            self._activity_toggle.setVisible(False)
            self._activity_toggle.setCheckable(True)
            self._activity_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            self._activity_toggle.setStyleSheet(
                f"QPushButton {{"
                f"  text-align: left; background: transparent; border: none; padding: 0px;"
                f"  color: {palette.muted}; font-size: 12px;"
                f"}}"
                f"QPushButton:hover {{ color: {palette.fg}; }}"
            )
            col.addWidget(self._activity_toggle)

            self._activity_list = QLabel()
            self._activity_list.setVisible(False)
            self._activity_list.setWordWrap(True)
            self._activity_list.setTextFormat(Qt.TextFormat.RichText)
            self._activity_list.setStyleSheet(
                f"color: {palette.muted}; font-size: 11.5px; padding-left: 10px; "
                f"border-left: 1px solid {palette.border}; background: transparent;"
            )
            self._activity_toggle.toggled.connect(self._activity_list.setVisible)
            col.addWidget(self._activity_list)

            row.addLayout(col, stretch=1)
            outer.addLayout(row)

            self._footer = QWidget()
            fl = QHBoxLayout(self._footer)
            fl.setContentsMargins(0, 0, 0, 0)
            fl.setSpacing(6)

        self._copy_btn = QPushButton("⧉")
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background: transparent; border: none; padding: 0px; font-size: 12px;"
            f"  color: {palette.muted};"
            f"}}"
            f"QPushButton:hover {{ color: {palette.fg}; }}"
        )
        self._copy_btn.clicked.connect(self._emit_copy)
        fl.addWidget(self._copy_btn)

        self._meta_lbl = QLabel()
        self._meta_lbl.setStyleSheet(
            f"color: {palette.muted}; font-size: 11px; background: transparent;"
        )
        fl.addWidget(self._meta_lbl)
        if not is_user:
            fl.addStretch(1)

        self._footer.setVisible(False)
        outer.addWidget(self._footer)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_user_text(self, text: str, meta_text: str) -> None:
        self._raw_text = text
        self._meta_text = meta_text
        self._body.setText(text)
        self._meta_lbl.setText(meta_text)

    def set_thought(self, text: str) -> None:
        if self._is_user:
            return
        self._thought.setText(text)
        self._thought.setVisible(bool(text))
        if text:
            self._thinking_pulse.set_label(text)
            self._thinking_pulse.start()
        else:
            self._thinking_pulse.stop()

    def upsert_activity(
        self,
        *,
        call_id: str,
        kind: str,
        detail: str,
        status: str = "running",
    ) -> None:
        if self._is_user:
            return
        is_new = call_id not in self._activities
        self._activities[call_id] = (kind, detail, status)
        if is_new:
            k = kind.lower()
            if "web" in k:
                self._counts["web"] += 1
            elif "search" in k or "grep" in k or "find" in k:
                self._counts["search"] += 1
            elif "read" in k or "file" in k:
                self._counts["read"] += 1
            else:
                self._counts["tool"] += 1

        bits: list[str] = []
        for key, sg, pl in (
            ("search", "search", "searches"),
            ("web", "web search", "web searches"),
            ("read", "file read", "file reads"),
            ("tool", "tool", "tools"),
        ):
            n = self._counts[key]
            if n:
                bits.append(f"{n} {sg if n == 1 else pl}")

        summary = f"Explored {', '.join(bits)}" if bits else "Working"
        chevron = "▾" if self._activity_toggle.isChecked() else "▸"
        self._activity_toggle.setText(f"{chevron} {summary}")
        self._activity_toggle.setVisible(True)

        lines: list[str] = []
        for cid, (k, det, st) in self._activities.items():
            badge = {"running": "…", "completed": "✓", "error": "✕"}.get(st, "·")
            lines.append(
                f"<div>{html.escape(badge)} <b>{html.escape(k)}</b>: {html.escape(det or cid)}</div>"
            )
        self._activity_list.setText("".join(lines))

    def set_assistant_content(self, raw_text: str, html_body: str, meta_text: str = "") -> None:
        self._raw_text = raw_text
        if meta_text:
            self._meta_text = meta_text
            self._meta_lbl.setText(meta_text)
        self._body.setText(html_body)

    def _emit_copy(self) -> None:
        if self._raw_text:
            self._on_copy(self._raw_text)

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._footer.setVisible(bool(self._raw_text or self._meta_text))
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._footer.setVisible(False)
        super().leaveEvent(event)
