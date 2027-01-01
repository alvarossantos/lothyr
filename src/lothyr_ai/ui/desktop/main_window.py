"""Main PySide6 window with OpenCode-style navigation, history, and automations."""

from __future__ import annotations

import html
import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.agents.hermes_gateway import (
    HermesGatewayClient,
    HermesGatewayConfig,
)
from lothyr_ai.context.knowledge_store import KnowledgeStore, KnowledgeStoreError
from lothyr_ai.context.quiet_bridge import QuietBridge
from lothyr_ai.context.runtime import open_knowledge_runtime
from lothyr_ai.mcp.governance import MCPGovernance
from lothyr_ai.providers.config import ProviderCatalog, ProviderConfig
from lothyr_ai.providers.registry import ProviderRegistry
from lothyr_ai.ui.desktop.agents import AgentProfile, load_agents
from lothyr_ai.ui.desktop.animations import ThinkingPulse, fade_in_widget
from lothyr_ai.ui.desktop.approvals_view import ApprovalsView
from lothyr_ai.ui.desktop.gateway_status_view import GatewayStatusView
from lothyr_ai.ui.desktop.knowledge_view import KnowledgeView
from lothyr_ai.ui.desktop.mcp_governance_view import McpGovernanceView
from lothyr_ai.ui.desktop.providers_view import ProvidersView
from lothyr_ai.ui.desktop.theme import build_stylesheet, resolve_desktop_palette
from lothyr_ai.ui.desktop.worker import ShellWorker, TurnWorker
from lothyr_ai.ui.tui import save_theme


@dataclass(frozen=True, slots=True)
class AutomationEntry:
    """User-defined automation rule persisted in automations.json."""

    name: str
    trigger: str
    prompt: str


@dataclass(slots=True)
class SessionRecord:
    """In-memory state for a single chat session."""

    id: str
    title: str
    project: str
    workspace_dir: Path
    agent_id: str
    model: str
    reasoning: str
    html_content: str = ""
    sources: list[str] | None = None
    ctx_pct: int = 0
    started: bool = False


def _config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "lothyr"


def _ui_config_path() -> Path:
    return _config_dir() / "ui.json"


def _automations_path() -> Path:
    return _config_dir() / "automations.json"


def _load_ui_json() -> dict[str, object]:
    try:
        data = json.loads(_ui_config_path().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _save_ui_json(data: dict[str, object]) -> None:
    path = _ui_config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass


def _load_ui_pref(key: str, default: str, allowed: tuple[str, ...] | None = None) -> str:
    val = _load_ui_json().get(key)
    if isinstance(val, str) and (allowed is None or val in allowed):
        return val
    return default


def _load_recent_projects(current: Path) -> list[str]:
    raw = _load_ui_json().get("recent_projects")
    items: list[str] = [str(current)]
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, str) and entry not in items and Path(entry).is_dir():
                items.append(entry)
    return items[:12]


def _save_recent_project(path: Path) -> None:
    data = _load_ui_json()
    raw = data.get("recent_projects")
    items: list[str] = [str(path)]
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, str) and entry != str(path):
                items.append(entry)
    data["recent_projects"] = items[:12]
    _save_ui_json(data)


def _load_automations() -> list[AutomationEntry]:
    path = _automations_path()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        result: list[AutomationEntry] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            trigger = item.get("trigger", "")
            prompt = item.get("prompt", "")
            if isinstance(name, str) and name.strip():
                result.append(
                    AutomationEntry(
                        name=name.strip(),
                        trigger=trigger if isinstance(trigger, str) else "",
                        prompt=prompt if isinstance(prompt, str) else "",
                    )
                )
        return result
    except (OSError, ValueError, TypeError):
        return []


def _save_automations(entries: list[AutomationEntry]) -> None:
    path = _automations_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps([asdict(e) for e in entries], indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError, TypeError):
        pass


def _short_path(path: Path) -> str:
    return str(path).replace(str(Path.home()), "~")


def _title_from_query(text: str, limit: int = 32) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return f"{cleaned[: limit - 1].rstrip()}…"


@dataclass(frozen=True, slots=True)
class ModelSpec:
    """Model metadata including supported reasoning effort levels."""

    id: str
    label: str
    provider: str
    badge: str = ""
    reasoning_levels: tuple[str, ...] = ()
    default_reasoning: str = ""


MODEL_CATALOG: tuple[ModelSpec, ...] = (
    ModelSpec(
        id="codex",
        label="Codex CLI",
        provider="OpenAI",
        badge="Medium",
        reasoning_levels=("None", "Low", "Medium", "High"),
        default_reasoning="Medium",
    ),
    ModelSpec(
        id="local-preview",
        label="Local Preview",
        provider="Local",
        badge="Free",
        reasoning_levels=(),
    ),
)


def _model_spec_by_id(model_id: str) -> ModelSpec:
    for spec in MODEL_CATALOG:
        if spec.id == model_id:
            return spec
    return MODEL_CATALOG[0]


class ModelPickerPopup(QDialog):
    """OpenCode-style searchable model picker with conditional reasoning levels."""

    def __init__(
        self,
        current_model_id: str,
        current_reasoning: str,
        on_select,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(340)

        self._on_select = on_select
        self._active_spec = _model_spec_by_id(current_model_id)
        self._selected_reasoning = (
            current_reasoning
            if current_reasoning in self._active_spec.reasoning_levels
            else self._active_spec.default_reasoning
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        frame = QFrame(objectName="modelPopup")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        search_wrap = QWidget()
        sw = QVBoxLayout(search_wrap)
        sw.setContentsMargins(10, 10, 10, 8)
        self._search = QLineEdit(objectName="searchInput")
        self._search.setPlaceholderText("Buscar modelos...")
        self._search.textChanged.connect(self._render_models)
        sw.addWidget(self._search)
        layout.addWidget(search_wrap)

        self._scroll = QScrollArea(objectName="modelScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setMaximumHeight(280)
        self._list_host = QWidget(objectName="modelListHost")
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(6, 0, 6, 8)
        self._list_layout.setSpacing(2)
        self._scroll.setWidget(self._list_host)
        layout.addWidget(self._scroll)

        self._reasoning_bar = QFrame(objectName="reasoningBar")
        self._reasoning_layout = QHBoxLayout(self._reasoning_bar)
        self._reasoning_layout.setContentsMargins(8, 6, 8, 6)
        self._reasoning_layout.setSpacing(6)
        layout.addWidget(self._reasoning_bar)

        outer.addWidget(frame)
        self._render_models("")
        self._render_reasoning_bar()
        self._search.setFocus()

    def _clear_layout(self, layout: QVBoxLayout | QHBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _render_models(self, query: str) -> None:
        self._clear_layout(self._list_layout)
        q = query.strip().lower()

        groups: dict[str, list[ModelSpec]] = {}
        for spec in MODEL_CATALOG:
            if q and q not in spec.label.lower() and q not in spec.id.lower() and q not in spec.provider.lower():
                continue
            groups.setdefault(spec.provider, []).append(spec)

        for provider, specs in groups.items():
            hdr = QLabel(provider, objectName="modelGroupTitle")
            self._list_layout.addWidget(hdr)
            for spec in specs:
                row = QPushButton(objectName="navBtn")
                is_active = spec.id == self._active_spec.id
                badge = f"  {spec.badge}" if spec.badge else ""
                prefix = "●  " if is_active else "○  "
                row.setText(f"{prefix}{spec.label}{badge}")
                row.clicked.connect(lambda _c=False, s=spec: self._pick_model(s))
                self._list_layout.addWidget(row)

        if not groups:
            empty = QLabel("Nenhum modelo encontrado.", objectName="muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._list_layout.addWidget(empty)
        self._list_layout.addStretch(1)

    def _render_reasoning_bar(self) -> None:
        self._clear_layout(self._reasoning_layout)
        levels = self._active_spec.reasoning_levels
        if not levels:
            self._reasoning_bar.setVisible(False)
            return
        self._reasoning_bar.setVisible(True)
        for level in levels:
            btn = QPushButton(level, objectName="reasoningBtn")
            btn.setProperty("active", level == self._selected_reasoning)
            btn.clicked.connect(lambda _c=False, lv=level: self._pick_reasoning(lv))
            self._reasoning_layout.addWidget(btn, stretch=1)

    def _pick_model(self, spec: ModelSpec) -> None:
        self._active_spec = spec
        if spec.reasoning_levels:
            if self._selected_reasoning not in spec.reasoning_levels:
                self._selected_reasoning = spec.default_reasoning or spec.reasoning_levels[0]
        else:
            self._selected_reasoning = ""
        self._on_select(spec, self._selected_reasoning)
        self._render_models(self._search.text())
        self._render_reasoning_bar()
        if not spec.reasoning_levels:
            self.close()

    def _pick_reasoning(self, level: str) -> None:
        self._selected_reasoning = level
        self._on_select(self._active_spec, level)
        self._render_reasoning_bar()
        self.close()


class ProjectPickerDialog(QDialog):
    """OpenCode-inspired searchable project directory picker."""

    def __init__(self, current: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent, objectName="projectDialog")
        self.setWindowTitle("Projetos")
        self.resize(460, 320)
        self.selected_path: Path | None = None
        self._all_paths = _load_recent_projects(current)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self._search = QLineEdit(objectName="searchInput")
        self._search.setPlaceholderText("Buscar projetos...")
        self._search.textChanged.connect(self._filter_items)
        layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.itemActivated.connect(self._accept_selected)
        self._list.itemClicked.connect(self._accept_selected)
        layout.addWidget(self._list, stretch=1)

        footer = QHBoxLayout()
        add_btn = QPushButton("+ Adicionar projeto", objectName="ghostBtn")
        add_btn.clicked.connect(self._add_directory)
        footer.addWidget(add_btn)
        footer.addStretch(1)
        footer.addWidget(QLabel("CTRL+O", objectName="kbdHint"))
        layout.addLayout(footer)

        self._filter_items("")
        self._search.setFocus()

    def _filter_items(self, query: str) -> None:
        q = query.strip().lower()
        self._list.clear()
        for raw in self._all_paths:
            path = Path(raw)
            if q and q not in path.name.lower() and q not in raw.lower():
                continue
            item = QListWidgetItem(f"{path.name}   {_short_path(path)}")
            item.setData(Qt.ItemDataRole.UserRole, raw)
            self._list.addItem(item)
        if self._list.count() > 0:
            self._list.setCurrentRow(0)

    def _accept_selected(self, item: QListWidgetItem) -> None:
        raw = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(raw, str):
            self.selected_path = Path(raw)
            self.accept()

    def _add_directory(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Selecionar pasta do projeto", self._all_paths[0]
        )
        if chosen:
            self.selected_path = Path(chosen)
            self.accept()


class SearchSessionsDialog(QDialog):
    """Quick session search modal (Ctrl+K)."""

    def __init__(self, sessions: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent, objectName="projectDialog")
        self.setWindowTitle("Pesquisar chats")
        self.resize(460, 320)
        self.selected_title: str | None = None
        self._sessions = sessions

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self._search = QLineEdit(objectName="searchInput")
        self._search.setPlaceholderText("Pesquisar chats...")
        self._search.textChanged.connect(self._filter)
        layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.itemActivated.connect(self._accept_selected)
        self._list.itemClicked.connect(self._accept_selected)
        layout.addWidget(self._list, stretch=1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(QLabel("CTRL+K", objectName="kbdHint"))
        layout.addLayout(footer)

        self._filter("")
        self._search.setFocus()

    def _filter(self, query: str) -> None:
        q = query.strip().lower()
        self._list.clear()
        for title, project in self._sessions:
            if q and q not in title.lower() and q not in project.lower():
                continue
            item = QListWidgetItem(f"{title}   {project}")
            item.setData(Qt.ItemDataRole.UserRole, title)
            self._list.addItem(item)
        if not self._list.count():
            empty = QListWidgetItem("Nenhum chat encontrado.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(empty)
        else:
            self._list.setCurrentRow(0)

    def _accept_selected(self, item: QListWidgetItem) -> None:
        raw = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(raw, str):
            self.selected_title = raw
            self.accept()


class CreateAutomationDialog(QDialog):
    """Simple form dialog to add a new automation entry."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, objectName="projectDialog")
        self.setWindowTitle("Nova automação")
        self.resize(440, 260)
        self.created: AutomationEntry | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        layout.addWidget(QLabel("Nome", objectName="muted"))
        self._name = QLineEdit(objectName="searchInput")
        self._name.setPlaceholderText("Ex.: Resumo diário do projeto")
        layout.addWidget(self._name)

        layout.addWidget(QLabel("Gatilho", objectName="muted"))
        self._trigger = QLineEdit(objectName="searchInput")
        self._trigger.setPlaceholderText("Ex.: Todo dia às 09:00 ou ao abrir o projeto")
        layout.addWidget(self._trigger)

        layout.addWidget(QLabel("Ação / Prompt", objectName="muted"))
        self._prompt = QLineEdit(objectName="searchInput")
        self._prompt.setPlaceholderText("O que o agente deve fazer em uma nova sessão...")
        layout.addWidget(self._prompt)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancelar", objectName="ghostBtn")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton("Salvar automação", objectName="primaryBtn")
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _save(self) -> None:
        name = self._name.text().strip()
        if not name:
            self._name.setFocus()
            return
        self.created = AutomationEntry(
            name=name,
            trigger=self._trigger.text().strip() or "Manual",
            prompt=self._prompt.text().strip(),
        )
        self.accept()


class MessageBubble(QFrame):
    """Native message block with reasoning/activity trail, markdown body, and hover footer."""

    def __init__(
        self,
        *,
        is_user: bool,
        palette,
        on_copy,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._is_user = is_user
        self._palette = palette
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
            self._body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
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

            self._body = QLabel()
            self._body.setTextFormat(Qt.TextFormat.RichText)
            self._body.setOpenExternalLinks(True)
            self._body.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.LinksAccessibleByMouse
            )
            self._body.setWordWrap(True)
            self._body.setStyleSheet(
                f"color: {palette.fg}; font-size: 13.5px; line-height: 1.55; background: transparent;"
            )
            col.addWidget(self._body)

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

class LothyrMainWindow(QMainWindow):
    """OpenCode-style shell with global chrome bar, history, automations, and 3-column chat."""

    _MODELS = tuple(spec.id for spec in MODEL_CATALOG)
    _VIEW_WORKSPACE = 0
    _VIEW_HISTORY = 1
    _VIEW_AUTOMATIONS = 2
    _VIEW_KNOWLEDGE = 3
    _VIEW_APPROVALS = 4
    _VIEW_GATEWAY = 5
    _VIEW_PROVIDERS = 6
    _VIEW_MCP_GOVERNANCE = 7

    def __init__(self, *, theme_name: str | None = None, vault_dir: Path | None = None) -> None:
        super().__init__()
        self._vault_dir = vault_dir
        self._connected_session = None
        self._palette = resolve_desktop_palette(theme_name)
        self._agents: list[AgentProfile] = load_agents()
        self._default_model = _load_ui_pref("default_agent", "codex", self._MODELS)
        self._current_model = self._default_model
        _spec = _model_spec_by_id(self._current_model)
        self._current_reasoning = (
            _load_ui_pref("default_reasoning", _spec.default_reasoning, _spec.reasoning_levels)
            if _spec.reasoning_levels
            else ""
        )

        agent_ids = tuple(a.id for a in self._agents)
        fallback_agent = agent_ids[0] if agent_ids else "arquiteto"
        self._default_agent_id = _load_ui_pref("default_persona", fallback_agent, agent_ids)
        self._current_agent_id = self._default_agent_id

        self._workspace_dir = Path.cwd()
        self._worker: TurnWorker | None = None
        self._current_reply = ""
        self._typing_buffer = ""
        self._typing_timer = QTimer(self)
        self._typing_timer.setInterval(16)
        self._typing_timer.timeout.connect(self._flush_typing_buffer)
        self._reply_texts: dict[str, str] = {}
        self._hover_meta_map: list[tuple[int, int, str]] = []
        self._last_hovered_meta: str = ""
        self._current_reply_id = ""
        self._turn_start_time = 0.0
        self._page_anim: QPropertyAnimation | None = None
        self._turn_prefix_inserted = False
        self._reply_start_pos = 0
        self._has_active_context = False
        self._ctx_pct = 0
        self._session_started = False
        self._chat_title = "Sessão"
        self._sessions: dict[str, SessionRecord] = {}
        self._open_tab_ids: list[str] = []
        self._active_session_id: str = ""
        self._session_history: list[tuple[str, str]] = []
        self._automations: list[AutomationEntry] = _load_automations()
        self._background_providers: list[str] = []
        self._shell_mode = False
        self._completion_mode = ""
        self._vault_note_cache: list[str] = []
        self._left_open = False
        self._right_open = False

        self.setWindowTitle("LOTHYR")
        self.resize(1360, 820)
        self._build_ui()
        self._apply_theme(self._palette.name)
        self._create_and_activate_session(enter_welcome=True)

    def _current_agent(self) -> AgentProfile | None:
        for agent in self._agents:
            if agent.id == self._current_agent_id:
                return agent
        return self._agents[0] if self._agents else None

    def _build_ui(self) -> None:
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_chrome_bar())

        self._main_stack = QStackedWidget()
        self._main_stack.addWidget(self._build_workspace_view())
        self._main_stack.addWidget(self._build_history_page())
        self._main_stack.addWidget(self._build_automations_page())

        # Novas páginas de governança e conhecimento (sem rede automática no init)
        self._store = KnowledgeStore(
            self._vault_dir or (_config_dir() / "vault"),
        )
        self._knowledge_view = KnowledgeView(self._store, palette=self._palette)
        self._main_stack.addWidget(self._knowledge_view)

        self._quiet_bridge = QuietBridge()
        self._approvals_view = ApprovalsView(
            self._quiet_bridge, palette=self._palette
        )
        self._main_stack.addWidget(self._approvals_view)

        self._gateway_client = HermesGatewayClient(
            HermesGatewayConfig(base_url="http://localhost:8765", enabled=False)
        )
        self._gateway_status_view = GatewayStatusView(
            self._gateway_client, palette=self._palette
        )
        self._main_stack.addWidget(self._gateway_status_view)

        # Novas páginas de governança (sem rede automática no init)
        self._provider_catalog = ProviderCatalog(
            providers=(
                ProviderConfig(
                    id="openai",
                    kind="openai",
                    base_url="https://api.openai.com/v1",
                    discovery_enabled=False,
                    env_var="OPENAI_API_KEY",
                ),
                ProviderConfig(
                    id="openrouter",
                    kind="openrouter",
                    base_url="https://openrouter.ai/api/v1",
                    discovery_enabled=False,
                    env_var="OPENROUTER_API_KEY",
                ),
                ProviderConfig(
                    id="litellm",
                    kind="litellm",
                    base_url="http://localhost:4000",
                    discovery_enabled=False,
                    env_var="LITELLM_API_KEY",
                ),
            )
        )
        self._provider_registry = ProviderRegistry(self._provider_catalog)
        self._providers_view = ProvidersView(
            self._provider_registry, palette=self._palette
        )
        self._main_stack.addWidget(self._providers_view)

        self._mcp_governance = MCPGovernance()
        self._mcp_governance_view = McpGovernanceView(
            self._mcp_governance, palette=self._palette
        )
        self._main_stack.addWidget(self._mcp_governance_view)
        outer.addWidget(self._main_stack, stretch=1)

        QShortcut(QKeySequence("Escape"), self, activated=self._cancel_turn)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._send_message)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._open_project_picker)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._open_search_dialog)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._toggle_left_panel)
        QShortcut(QKeySequence("Ctrl+Alt+S"), self, activated=self._toggle_right_panel)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=self._new_session)
        QShortcut(QKeySequence("Ctrl+U"), self, activated=self._attach_files)

    def _build_chrome_bar(self) -> QFrame:
        bar = QFrame(objectName="chromeBar")
        bar.setFixedHeight(40)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(6)

        self._menu_btn = QPushButton("≡", objectName="chromeIconBtn")
        self._menu_btn.setToolTip("Menu LOTHYR")
        self._menu_btn.clicked.connect(self._open_app_menu)
        layout.addWidget(self._menu_btn)

        self._history_nav_btn = QPushButton("◫", objectName="chromeIconBtn")
        self._history_nav_btn.setToolTip("Histórico de chats")
        self._history_nav_btn.clicked.connect(self._show_history_page)
        layout.addWidget(self._history_nav_btn)

        self._search_nav_btn = QPushButton("⌕", objectName="chromeIconBtn")
        self._search_nav_btn.setToolTip("Pesquisar chats (Ctrl+K)")
        self._search_nav_btn.clicked.connect(self._open_search_dialog)
        layout.addWidget(self._search_nav_btn)

        self._auto_nav_btn = QPushButton("◷", objectName="chromeIconBtn")
        self._auto_nav_btn.setToolTip("Automações")
        self._auto_nav_btn.clicked.connect(self._show_automations_page)
        layout.addWidget(self._auto_nav_btn)

        self._knowledge_nav_btn = QPushButton("◈", objectName="chromeIconBtn")
        self._knowledge_nav_btn.setToolTip("Base de Conhecimento (Vault)")
        self._knowledge_nav_btn.clicked.connect(self._show_knowledge_view)
        layout.addWidget(self._knowledge_nav_btn)

        self._approvals_nav_btn = QPushButton("☐", objectName="chromeIconBtn")
        self._approvals_nav_btn.setToolTip("Aprovações Pendentes")
        self._approvals_nav_btn.clicked.connect(self._show_approvals_view)
        layout.addWidget(self._approvals_nav_btn)

        self._gateway_nav_btn = QPushButton("⟡", objectName="chromeIconBtn")
        self._gateway_nav_btn.setToolTip("Status Hermes Gateway")
        self._gateway_nav_btn.clicked.connect(self._show_gateway_view)
        layout.addWidget(self._gateway_nav_btn)

        self._providers_nav_btn = QPushButton("🔌", objectName="chromeIconBtn")
        self._providers_nav_btn.setToolTip("Provedores de Modelo")
        self._providers_nav_btn.clicked.connect(self._show_providers_view)
        layout.addWidget(self._providers_nav_btn)

        self._mcp_nav_btn = QPushButton("🔐", objectName="chromeIconBtn")
        self._mcp_nav_btn.setToolTip("Governança MCP")
        self._mcp_nav_btn.clicked.connect(self._show_mcp_governance_view)
        layout.addWidget(self._mcp_nav_btn)

        self._tabs_host = QWidget()
        self._tabs_layout = QHBoxLayout(self._tabs_host)
        self._tabs_layout.setContentsMargins(0, 0, 0, 0)
        self._tabs_layout.setSpacing(4)
        layout.addWidget(self._tabs_host)

        new_tab_btn = QPushButton("+", objectName="chromeIconBtn")
        new_tab_btn.setToolTip("Nova sessão (Ctrl+T)")
        new_tab_btn.clicked.connect(self._new_session)
        layout.addWidget(new_tab_btn)

        layout.addStretch(1)
        return bar

    def _build_workspace_view(self) -> QWidget:
        wrapper = QWidget()
        layout = QHBoxLayout(wrapper)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(10)

        self._left_panel = self._build_sidebar()
        self._center_area = self._build_center_area()
        self._right_panel = self._build_right_panel()

        layout.addWidget(self._left_panel)
        layout.addWidget(self._center_area, stretch=1)
        layout.addWidget(self._right_panel)
        return wrapper

    def _build_history_page(self) -> QWidget:
        page = QWidget()
        outer = QHBoxLayout(page)
        outer.setContentsMargins(48, 36, 48, 36)
        outer.setSpacing(40)

        # Left column: projects + links
        left = QVBoxLayout()
        left.setSpacing(6)
        proj_hdr = QHBoxLayout()
        proj_hdr.addWidget(QLabel("Projetos", objectName="pageTitle"))
        proj_hdr.addStretch(1)
        add_proj = QPushButton("+", objectName="chromeIconBtn")
        add_proj.setToolTip("Adicionar projeto (Ctrl+O)")
        add_proj.clicked.connect(self._open_project_picker)
        proj_hdr.addWidget(add_proj)
        left.addLayout(proj_hdr)

        self._history_projects_list = QListWidget()
        self._history_projects_list.setFixedWidth(220)
        self._history_projects_list.setMaximumHeight(240)
        self._history_projects_list.itemClicked.connect(self._on_history_project_clicked)
        left.addWidget(self._history_projects_list)

        left.addSpacing(12)
        auto_btn = QPushButton("◷  Automações", objectName="navBtn")
        auto_btn.clicked.connect(self._show_automations_page)
        left.addWidget(auto_btn)

        settings_btn = QPushButton("⚙  Configurações", objectName="navBtn")
        settings_btn.clicked.connect(lambda: self._on_quick_action("Configurações"))
        left.addWidget(settings_btn)

        help_btn = QPushButton("?  Ajuda", objectName="navBtn")
        help_btn.clicked.connect(lambda: self._on_quick_action("Ajuda"))
        left.addWidget(help_btn)
        left.addStretch(1)
        outer.addLayout(left)

        # Right column: search + recent sessions
        right = QVBoxLayout()
        right.setSpacing(14)

        self._history_search = QLineEdit(objectName="searchInput")
        self._history_search.setPlaceholderText("Pesquisar sessões...")
        self._history_search.textChanged.connect(self._refresh_history_list)
        right.addWidget(self._history_search)

        hdr = QHBoxLayout()
        hdr.addWidget(QLabel("Sessões recentes", objectName="muted"))
        hdr.addStretch(1)
        new_btn = QPushButton("✎  Nova sessão", objectName="ghostBtn")
        new_btn.clicked.connect(self._new_session)
        hdr.addWidget(new_btn)
        right.addLayout(hdr)

        self._history_sessions_list = QListWidget()
        self._history_sessions_list.itemActivated.connect(self._on_history_session_clicked)
        self._history_sessions_list.itemClicked.connect(self._on_history_session_clicked)
        right.addWidget(self._history_sessions_list, stretch=1)

        outer.addLayout(right, stretch=1)
        return page

    def _build_automations_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 24)
        layout.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.addWidget(QLabel("Automações", objectName="pageTitle"))
        hdr.addStretch(1)
        self._auto_add_top_btn = QPushButton("+ Nova automação", objectName="ghostBtn")
        self._auto_add_top_btn.clicked.connect(self._create_automation)
        hdr.addWidget(self._auto_add_top_btn)
        layout.addLayout(hdr)

        self._auto_stack = QStackedWidget()

        # Empty state
        empty = QWidget()
        e_layout = QVBoxLayout(empty)
        e_layout.addStretch(1)
        icon = QLabel("◷", objectName="emptyIcon")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e_layout.addWidget(icon)
        title = QLabel("Nenhuma automação ainda", objectName="pageTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e_layout.addWidget(title)
        sub = QLabel(
            "Descreva um gatilho e o que deve acontecer em uma nova sessão.",
            objectName="muted",
        )
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e_layout.addWidget(sub)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        create_btn = QPushButton("+ Criar automação")
        create_btn.clicked.connect(self._create_automation)
        btn_row.addWidget(create_btn)
        btn_row.addStretch(1)
        e_layout.addLayout(btn_row)
        e_layout.addStretch(1)
        self._auto_stack.addWidget(empty)

        # Populated list
        self._automations_list = QListWidget()
        self._auto_stack.addWidget(self._automations_list)

        layout.addWidget(self._auto_stack, stretch=1)
        self._refresh_automations_view()
        return page

    def _build_sidebar(self) -> QFrame:
        panel = QFrame(objectName="sidebar")
        panel.setFixedWidth(240)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        brand_row = QHBoxLayout()
        brand_row.addWidget(QLabel("LOTHYR", objectName="brandTitle"))
        brand_row.addStretch(1)
        hide_left = QPushButton("◧", objectName="iconToggleBtn")
        hide_left.setToolTip("Recolher barra lateral (Ctrl+B)")
        hide_left.clicked.connect(self._toggle_left_panel)
        brand_row.addWidget(hide_left)
        layout.addLayout(brand_row)

        new_btn = QPushButton("+ Nova sessão", objectName="primaryBtn")
        new_btn.clicked.connect(self._new_session)
        layout.addWidget(new_btn)

        mem_btn = QPushButton("◈ Memória (Vault XDG)", objectName="navBtn")
        mem_btn.clicked.connect(self._show_vault_notes)
        layout.addWidget(mem_btn)

        layout.addWidget(QLabel("SESSÕES", objectName="sectionTitle"))
        self._sessions_list = QListWidget()
        self._sessions_list.itemClicked.connect(self._on_sidebar_session_clicked)
        self._sessions_list.setMaximumHeight(160)
        layout.addWidget(self._sessions_list)

        layout.addWidget(QLabel("AGENTES", objectName="sectionTitle"))
        self._agents_list = QListWidget()
        self._agents_list.setMaximumHeight(72)
        layout.addWidget(self._agents_list)

        layout.addWidget(QLabel("PROVIDERS", objectName="sectionTitle"))
        self._providers_list = QListWidget()
        self._providers_list.setMaximumHeight(96)
        layout.addWidget(self._providers_list)

        layout.addStretch(1)
        return panel

    def _build_center_area(self) -> QFrame:
        area = QFrame(objectName="chatArea")
        layout = QVBoxLayout(area)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(8)

        self._top_bar = self._build_top_bar()
        layout.addWidget(self._top_bar)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_welcome_page())
        self._stack.addWidget(self._build_chat_page())
        layout.addWidget(self._stack, stretch=1)

        self._chat_composer_slot = QVBoxLayout()
        self._chat_composer_slot.setContentsMargins(0, 6, 0, 12)
        composer_row = QHBoxLayout()
        composer_row.setContentsMargins(16, 0, 16, 0)
        composer_row.addStretch(1)
        composer_holder = QWidget()
        composer_holder.setMaximumWidth(780)
        composer_holder.setMinimumWidth(360)
        holder_l = QVBoxLayout(composer_holder)
        holder_l.setContentsMargins(0, 0, 0, 0)
        holder_l.addLayout(self._chat_composer_slot)
        composer_row.addWidget(composer_holder, stretch=10)
        composer_row.addStretch(1)
        layout.addLayout(composer_row)

        self._composer_widget = self._build_composer()
        return area

    def _build_top_bar(self) -> QWidget:
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(8)

        self._show_left_btn = QPushButton("◧", objectName="iconToggleBtn")
        self._show_left_btn.setToolTip("Mostrar barra lateral (Ctrl+B)")
        self._show_left_btn.clicked.connect(self._toggle_left_panel)
        layout.addWidget(self._show_left_btn)

        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        self._title_lbl = QLabel(self._chat_title, objectName="chatTitle")
        self._subtitle_lbl = QLabel(objectName="muted")
        self._title_lbl.setVisible(False)
        self._subtitle_lbl.setVisible(False)
        title_box.addWidget(self._title_lbl)
        title_box.addWidget(self._subtitle_lbl)
        layout.addLayout(title_box)

        layout.addStretch(1)

        self._collapsed_ctx_btn = QPushButton("○ 0%", objectName="ghostBtn")
        self._collapsed_ctx_btn.setToolTip("Uso de contexto do vault")
        self._collapsed_ctx_btn.clicked.connect(self._toggle_right_panel)
        layout.addWidget(self._collapsed_ctx_btn)

        self._ext_btn = QPushButton("⊞ Extensões", objectName="ghostBtn")
        self._ext_btn.setToolTip("MCP, Plugins e Skills")
        self._ext_btn.clicked.connect(self._open_extensions_menu)
        layout.addWidget(self._ext_btn)

        self._show_right_btn = QPushButton("◨", objectName="iconToggleBtn")
        self._show_right_btn.setToolTip("Mostrar painel direito (Ctrl+Alt+S)")
        self._show_right_btn.clicked.connect(self._toggle_right_panel)
        layout.addWidget(self._show_right_btn)
        return bar

    def _build_welcome_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch(2)

        wordmark = QLabel("LOTHYR", objectName="opencodeWordmark")
        wordmark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(wordmark)
        layout.addSpacing(20)

        center_row = QHBoxLayout()
        center_row.addStretch(1)
        self._welcome_box = QWidget()
        self._welcome_box.setMaximumWidth(660)
        self._welcome_box.setMinimumWidth(520)
        wb_layout = QVBoxLayout(self._welcome_box)
        wb_layout.setContentsMargins(0, 0, 0, 0)
        wb_layout.setSpacing(8)

        self._welcome_composer_slot = QVBoxLayout()
        self._welcome_composer_slot.setContentsMargins(0, 0, 0, 0)
        wb_layout.addLayout(self._welcome_composer_slot)

        proj_row = QHBoxLayout()
        proj_row.setContentsMargins(4, 2, 4, 0)
        self._project_btn = QPushButton(
            f"▣ {self._workspace_dir.name} ▾", objectName="ghostBtn"
        )
        self._project_btn.setToolTip("Selecionar diretório do projeto (Ctrl+O)")
        self._project_btn.clicked.connect(self._open_project_picker)
        proj_row.addWidget(self._project_btn)
        proj_row.addStretch(1)
        self._project_path_lbl = QLabel(_short_path(self._workspace_dir), objectName="muted")
        proj_row.addWidget(self._project_path_lbl)
        wb_layout.addLayout(proj_row)

        center_row.addWidget(self._welcome_box)
        center_row.addStretch(1)
        layout.addLayout(center_row)

        layout.addStretch(3)
        return page

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 6, 0, 0)
        outer.setSpacing(0)

        self._chat_scroll = QScrollArea()
        self._chat_scroll.setWidgetResizable(True)
        self._chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._chat_scroll.setStyleSheet("background: transparent;")

        host = QWidget()
        host.setStyleSheet("background: transparent;")
        host_layout = QHBoxLayout(host)
        host_layout.setContentsMargins(16, 12, 16, 20)
        host_layout.addStretch(1)

        self._messages_col = QWidget()
        self._messages_col.setMaximumWidth(780)
        self._messages_col.setMinimumWidth(360)
        self._messages_col.setStyleSheet("background: transparent;")
        self._messages_layout = QVBoxLayout(self._messages_col)
        self._messages_layout.setContentsMargins(0, 0, 0, 0)
        self._messages_layout.setSpacing(4)
        self._messages_layout.addStretch(1)

        host_layout.addWidget(self._messages_col, stretch=10)
        host_layout.addStretch(1)
        self._chat_scroll.setWidget(host)
        outer.addWidget(self._chat_scroll, stretch=1)

        # Compatibilidade com salvamento/restauração de sessão
        self._transcript = QTextBrowser()
        self._transcript.setVisible(False)
        self._active_assistant_bubble: MessageBubble | None = None
        return page

    def _build_composer(self) -> QWidget:
        composer = QFrame(objectName="composer")
        comp_layout = QVBoxLayout(composer)
        comp_layout.setContentsMargins(12, 10, 10, 8)
        comp_layout.setSpacing(6)

        self._prompt = QTextEdit(objectName="promptInput")
        self._prompt.setPlaceholderText("Peça algo, / para comandos, @ para contexto...")
        self._prompt.setFixedHeight(58)
        comp_layout.addWidget(self._prompt)

        actions = QHBoxLayout()
        actions.setSpacing(4)

        self._plus_btn = QPushButton("+", objectName="ghostBtn")
        self._plus_btn.setToolTip("Anexar arquivo ou inserir comando (Ctrl+U)")
        self._plus_btn.clicked.connect(self._open_plus_menu)
        actions.addWidget(self._plus_btn)

        agent = self._current_agent()
        self._agent_btn = QPushButton(
            f"{agent.name if agent else 'Agente'} ▾", objectName="ghostBtn"
        )
        self._agent_btn.setToolTip("Selecionar agente para esta sessão")
        self._agent_btn.clicked.connect(self._open_agent_menu)
        actions.addWidget(self._agent_btn)

        self._model_btn = QPushButton(self._format_model_btn_label(), objectName="modelBtn")
        self._model_btn.setToolTip("Selecionar modelo / provider")
        self._model_btn.clicked.connect(self._open_model_menu)
        actions.addWidget(self._model_btn)

        self._status_lbl = QLabel("", objectName="muted")
        actions.addWidget(self._status_lbl)
        actions.addStretch(1)

        self._stop_btn = QPushButton("■ Parar", objectName="ghostBtn")
        self._stop_btn.setVisible(False)
        self._stop_btn.clicked.connect(self._cancel_turn)
        actions.addWidget(self._stop_btn)

        self._send_btn = QPushButton("↑", objectName="sendIconBtn")
        self._send_btn.setToolTip("Enviar (Ctrl+Enter)")
        self._send_btn.clicked.connect(self._send_message)
        actions.addWidget(self._send_btn)

        self._shell_exit_hint = QPushButton("Sair  ESC", objectName="ghostBtn")
        self._shell_exit_hint.setVisible(False)
        self._shell_exit_hint.clicked.connect(lambda: self._set_shell_mode(False))
        actions.addWidget(self._shell_exit_hint)

        comp_layout.addLayout(actions)

        self._completion_list = QListWidget()
        self._completion_list.setObjectName("card")
        self._completion_list.setMaximumHeight(220)
        self._completion_list.setVisible(False)
        self._completion_list.itemClicked.connect(self._apply_completion_item)
        self._completion_list.itemActivated.connect(self._apply_completion_item)

        self._prompt.textChanged.connect(self._on_prompt_changed)

        wrapper = QWidget()
        w_layout = QVBoxLayout(wrapper)
        w_layout.setContentsMargins(0, 0, 0, 0)
        w_layout.setSpacing(6)
        w_layout.addWidget(self._completion_list)
        w_layout.addWidget(composer)
        return wrapper

    def _build_right_panel(self) -> QFrame:
        panel = QFrame(objectName="rightPanel")
        panel.setFixedWidth(280)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        top = QHBoxLayout()
        plus = QPushButton("+", objectName="iconToggleBtn")
        plus.setToolTip("Nova sessão")
        plus.clicked.connect(self._new_session)
        top.addWidget(plus)
        top.addStretch(1)
        collapse = QPushButton("◨", objectName="iconToggleBtn")
        collapse.setToolTip("Recolher painel direito (Ctrl+Alt+S)")
        collapse.clicked.connect(self._toggle_right_panel)
        top.addWidget(collapse)
        layout.addLayout(top)

        ctx_card = QFrame(objectName="card")
        ctx_l = QVBoxLayout(ctx_card)
        ctx_l.setContentsMargins(10, 8, 10, 8)
        self._ctx_label = QLabel("Contexto: 0%")
        ctx_l.addWidget(self._ctx_label)
        self._ctx_bar = QProgressBar(objectName="ctxBar")
        self._ctx_bar.setRange(0, 100)
        self._ctx_bar.setValue(0)
        self._ctx_bar.setTextVisible(False)
        ctx_l.addWidget(self._ctx_bar)
        layout.addWidget(ctx_card)

        layout.addWidget(QLabel("AÇÕES RÁPIDAS", objectName="sectionTitle"))
        for label, shortcut in (
            ("±  Revisar alterações", "Ctrl+Alt+R"),
            ("◎  Navegador", "Ctrl+Alt+B"),
            (">_  Terminal", "Ctrl+Alt+T"),
            ("□  Abrir arquivo", "Ctrl+Alt+P"),
        ):
            btn = QPushButton(f"{label}     {shortcut}", objectName="quickActionRow")
            btn.clicked.connect(lambda _c=False, name=label: self._on_quick_action(name))
            layout.addWidget(btn)

        layout.addWidget(QLabel("ÁRVORE DE AGENTES", objectName="sectionTitle"))
        self._tree_lbl = QLabel(objectName="muted")
        self._tree_lbl.setTextFormat(Qt.TextFormat.RichText)
        self._tree_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self._tree_lbl)

        layout.addWidget(QLabel("FONTES DO VAULT", objectName="sectionTitle"))
        self._sources_list = QListWidget()
        self._sources_list.setMaximumHeight(140)
        layout.addWidget(self._sources_list)

        layout.addStretch(1)
        return panel

    def _fade_in_widget(self, widget: QWidget) -> None:
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        self._page_anim = anim
        anim.start()

    def _set_nav_active(self, view_idx: int) -> None:
        changed = self._main_stack.currentIndex() != view_idx
        old_idx = self._main_stack.currentIndex()
        self._main_stack.setCurrentIndex(view_idx)
        if changed:
            # Limpa o estado da view que está saindo para evitar vazamento
            # de informações entre abas.
            old_widget = self._main_stack.widget(old_idx)
            if old_widget is not None and hasattr(old_widget, "reset_state"):
                old_widget.reset_state()
            current = self._main_stack.currentWidget()
            if current is not None:
                self._fade_in_widget(current)
        for btn, active in (
            (self._history_nav_btn, view_idx == self._VIEW_HISTORY),
            (self._auto_nav_btn, view_idx == self._VIEW_AUTOMATIONS),
            (self._knowledge_nav_btn, view_idx == self._VIEW_KNOWLEDGE),
            (self._approvals_nav_btn, view_idx == self._VIEW_APPROVALS),
            (self._gateway_nav_btn, view_idx == self._VIEW_GATEWAY),
            (self._providers_nav_btn, view_idx == self._VIEW_PROVIDERS),
            (self._mcp_nav_btn, view_idx == self._VIEW_MCP_GOVERNANCE),
        ):
            btn.setProperty("active", active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _show_workspace_view(self) -> None:
        self._set_nav_active(self._VIEW_WORKSPACE)

    def _show_history_page(self) -> None:
        self._refresh_history_projects()
        self._refresh_history_list(self._history_search.text())
        self._set_nav_active(self._VIEW_HISTORY)

    def _show_automations_page(self) -> None:
        self._refresh_automations_view()
        self._set_nav_active(self._VIEW_AUTOMATIONS)

    def _show_knowledge_view(self) -> None:
        self._knowledge_view.refresh()
        self._set_nav_active(self._VIEW_KNOWLEDGE)

    def _show_approvals_view(self) -> None:
        self._approvals_view.refresh()
        self._set_nav_active(self._VIEW_APPROVALS)

    def _show_gateway_view(self) -> None:
        self._gateway_status_view.refresh()
        self._set_nav_active(self._VIEW_GATEWAY)

    def _show_providers_view(self) -> None:
        self._providers_view.refresh()
        self._set_nav_active(self._VIEW_PROVIDERS)

    def _show_mcp_governance_view(self) -> None:
        self._mcp_governance_view.refresh()
        self._set_nav_active(self._VIEW_MCP_GOVERNANCE)

    def _refresh_history_projects(self) -> None:
        self._history_projects_list.clear()
        for raw in _load_recent_projects(self._workspace_dir):
            path = Path(raw)
            item = QListWidgetItem(f"▣  {path.name}")
            item.setData(Qt.ItemDataRole.UserRole, raw)
            item.setToolTip(_short_path(path))
            self._history_projects_list.addItem(item)

    def _save_active_session_state(self) -> None:
        if not self._active_session_id or self._active_session_id not in self._sessions:
            return
        rec = self._sessions[self._active_session_id]
        rec.title = self._chat_title
        rec.project = self._workspace_dir.name
        rec.workspace_dir = self._workspace_dir
        rec.agent_id = self._current_agent_id
        rec.model = self._current_model
        rec.reasoning = self._current_reasoning
        rec.html_content = self._transcript.toHtml() if self._session_started else ""
        rec.sources = [self._sources_list.item(i).text() for i in range(self._sources_list.count())]
        rec.ctx_pct = self._ctx_pct
        rec.started = self._session_started

    def _render_tabs(self) -> None:
        while self._tabs_layout.count():
            item = self._tabs_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for sid in self._open_tab_ids:
            rec = self._sessions.get(sid)
            if rec is None:
                continue
            tab_wrap = QWidget()
            tl = QHBoxLayout(tab_wrap)
            tl.setContentsMargins(0, 0, 0, 0)
            tl.setSpacing(2)

            label = _title_from_query(rec.title or "Sessão", limit=22)
            btn = QPushButton(f"✎  {label}", objectName="sessionTabBtn")
            btn.setProperty("active", sid == self._active_session_id)
            btn.setToolTip(rec.title)
            btn.clicked.connect(lambda _c=False, s=sid: self._switch_to_session(s))
            tl.addWidget(btn)

            if len(self._open_tab_ids) > 1:
                close_btn = QPushButton("×", objectName="tabCloseBtn")
                close_btn.setToolTip("Fechar aba (fica no histórico)")
                close_btn.clicked.connect(lambda _c=False, s=sid: self._close_session_tab(s))
                tl.addWidget(close_btn)

            self._tabs_layout.addWidget(tab_wrap)

    def _create_and_activate_session(self, *, enter_welcome: bool = True) -> None:
        self._save_active_session_state()
        sid = uuid.uuid4().hex[:8]
        rec = SessionRecord(
            id=sid,
            title="Sessão",
            project=self._workspace_dir.name,
            workspace_dir=self._workspace_dir,
            agent_id=self._default_agent_id,
            model=self._default_model,
            reasoning=self._current_reasoning,
            sources=[],
            ctx_pct=0,
            started=False,
        )
        self._sessions[sid] = rec
        self._open_tab_ids.append(sid)
        self._active_session_id = sid
        self._load_session_into_ui(rec, enter_welcome=enter_welcome)
        self._render_tabs()

    def _switch_to_session(self, session_id: str) -> None:
        rec = self._sessions.get(session_id)
        if rec is None:
            return
        if session_id != self._active_session_id:
            self._save_active_session_state()
            self._active_session_id = session_id
        if session_id not in self._open_tab_ids:
            self._open_tab_ids.append(session_id)
        self._load_session_into_ui(rec, enter_welcome=not rec.started)
        self._render_tabs()
        self._show_workspace_view()

    def _close_session_tab(self, session_id: str) -> None:
        if session_id not in self._open_tab_ids or len(self._open_tab_ids) <= 1:
            return
        self._save_active_session_state()
        idx = self._open_tab_ids.index(session_id)
        self._open_tab_ids.remove(session_id)
        if self._active_session_id == session_id:
            next_idx = max(0, idx - 1)
            next_id = self._open_tab_ids[next_idx]
            self._active_session_id = next_id
            rec = self._sessions[next_id]
            self._load_session_into_ui(rec, enter_welcome=not rec.started)
        self._render_tabs()

    def _load_session_into_ui(self, rec: SessionRecord, *, enter_welcome: bool) -> None:
        self._chat_title = rec.title
        self._workspace_dir = rec.workspace_dir
        self._current_agent_id = rec.agent_id
        self._current_model = rec.model
        self._current_reasoning = rec.reasoning
        self._ctx_pct = rec.ctx_pct
        self._session_started = rec.started
        self._has_active_context = bool(rec.sources)

        self._title_lbl.setText(self._chat_title)
        self._project_btn.setText(f"▣ {self._workspace_dir.name} ▾")
        self._project_path_lbl.setText(_short_path(self._workspace_dir))
        self._model_btn.setText(self._format_model_btn_label())
        agent = self._current_agent()
        self._agent_btn.setText(f"{agent.name if agent else 'Agente'} ▾")

        self._sources_list.clear()
        for src in rec.sources or []:
            self._sources_list.addItem(src)
        self._ctx_bar.setValue(self._ctx_pct)
        self._ctx_label.setText(f"Contexto: {self._ctx_pct}%")
        self._collapsed_ctx_btn.setText(f"○ {self._ctx_pct}%")

        self._clear_message_bubbles()
        self._transcript.clear()
        if rec.html_content:
            self._transcript.setHtml(rec.html_content)
            cursor = self._transcript.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self._transcript.setTextCursor(cursor)
            self._transcript.ensureCursorVisible()

        if enter_welcome:
            self._enter_welcome_mode()
        else:
            self._enter_chat_mode()
        self._sync_status_views()

    def _refresh_sidebar_sessions(self) -> None:
        self._sessions_list.clear()
        for sid, rec in reversed(list(self._sessions.items())):
            if not rec.started:
                continue
            item = QListWidgetItem(rec.title)
            item.setData(Qt.ItemDataRole.UserRole, sid)
            self._sessions_list.addItem(item)

    def _on_sidebar_session_clicked(self, item: QListWidgetItem) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(sid, str):
            self._switch_to_session(sid)

    def _refresh_history_list(self, query: str) -> None:
        q = query.strip().lower()
        self._history_sessions_list.clear()
        for sid, rec in reversed(list(self._sessions.items())):
            if not rec.started:
                continue
            if q and q not in rec.title.lower() and q not in rec.project.lower():
                continue
            item = QListWidgetItem(f"{rec.title}   ·   {rec.project}")
            item.setData(Qt.ItemDataRole.UserRole, sid)
            self._history_sessions_list.addItem(item)
        if self._history_sessions_list.count() == 0:
            empty = QListWidgetItem("Nenhuma sessão registrada ainda.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self._history_sessions_list.addItem(empty)

    def _on_history_project_clicked(self, item: QListWidgetItem) -> None:
        raw = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(raw, str):
            self._workspace_dir = Path(raw)
            _save_recent_project(self._workspace_dir)
            self._project_btn.setText(f"▣ {self._workspace_dir.name} ▾")
            self._project_path_lbl.setText(_short_path(self._workspace_dir))
            self._show_workspace_view()

    def _on_history_session_clicked(self, item: QListWidgetItem) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(sid, str):
            self._switch_to_session(sid)

    def _refresh_automations_view(self) -> None:
        has_items = bool(self._automations)
        self._auto_add_top_btn.setVisible(has_items)
        self._auto_stack.setCurrentIndex(1 if has_items else 0)
        self._automations_list.clear()
        for entry in self._automations:
            self._automations_list.addItem(
                f"◷  {entry.name}   ·   {entry.trigger}"
                + (f"   —   {entry.prompt}" if entry.prompt else "")
            )

    def _create_automation(self) -> None:
        dialog = CreateAutomationDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.created is not None:
            self._automations.append(dialog.created)
            _save_automations(self._automations)
            self._refresh_automations_view()

    def _open_app_menu(self) -> None:
        menu = QMenu(self)
        menu.setMinimumWidth(140)
        file_menu = menu.addMenu("Arquivo")
        file_menu.setMinimumWidth(210)
        act_new = QAction("Nova sessão\tCtrl+T", file_menu)
        act_new.triggered.connect(self._new_session)
        file_menu.addAction(act_new)

        act_proj = QAction("Abrir projeto\tCtrl+O", file_menu)
        act_proj.triggered.connect(self._open_project_picker)
        file_menu.addAction(act_proj)

        act_settings = QAction("Configurações\tCtrl+,", file_menu)
        act_settings.triggered.connect(lambda: self._on_quick_action("Configurações"))
        file_menu.addAction(act_settings)

        file_menu.addSeparator()
        act_quit = QAction("Sair\tCtrl+Q", file_menu)
        act_quit.triggered.connect(self.close)
        file_menu.addAction(act_quit)

        view_menu = menu.addMenu("Visualizar")
        view_menu.setMinimumWidth(240)
        act_left = QAction("Alternar barra lateral\tCtrl+B", view_menu)
        act_left.triggered.connect(self._toggle_left_panel)
        view_menu.addAction(act_left)

        act_right = QAction("Alternar painel direito\tCtrl+Alt+S", view_menu)
        act_right.triggered.connect(self._toggle_right_panel)
        view_menu.addAction(act_right)

        view_menu.addSeparator()
        theme_menu = view_menu.addMenu("Tema")
        for theme_id, label in (
            ("dark", "Dark (OpenCode)"),
            ("white", "White"),
            ("catppuccin-mocha", "Catppuccin Mocha"),
            ("tokyo-night", "Tokyo Night"),
            ("nord", "Nord"),
            ("figma-dark", "Figma Dark"),
            ("shell", "Shell"),
        ):
            act_t = QAction(label, theme_menu)
            act_t.setCheckable(True)
            act_t.setChecked(self._palette.name == theme_id)
            act_t.triggered.connect(lambda _c=False, t=theme_id: self._switch_theme(t))
            theme_menu.addAction(act_t)

        go_menu = menu.addMenu("Ir para")
        go_menu.setMinimumWidth(220)
        act_chat = QAction("Sessão atual", go_menu)
        act_chat.triggered.connect(self._show_workspace_view)
        go_menu.addAction(act_chat)

        act_hist = QAction("Histórico de chats", go_menu)
        act_hist.triggered.connect(self._show_history_page)
        go_menu.addAction(act_hist)

        act_search = QAction("Pesquisar chats\tCtrl+K", go_menu)
        act_search.triggered.connect(self._open_search_dialog)
        go_menu.addAction(act_search)

        act_auto = QAction("Automações", go_menu)
        act_auto.triggered.connect(self._show_automations_page)
        go_menu.addAction(act_auto)

        help_menu = menu.addMenu("Ajuda")
        help_menu.setMinimumWidth(220)
        act_mem = QAction("Listar notas do Vault XDG", help_menu)
        act_mem.triggered.connect(self._show_vault_notes)
        help_menu.addAction(act_mem)

        menu.exec(self._menu_btn.mapToGlobal(self._menu_btn.rect().bottomLeft()))

    def _open_search_dialog(self) -> None:
        entries = [
            (rec.title, rec.project)
            for rec in reversed(list(self._sessions.values()))
            if rec.started
        ]
        dialog = SearchSessionsDialog(entries, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_title is not None:
            for sid, rec in self._sessions.items():
                if rec.title == dialog.selected_title:
                    self._switch_to_session(sid)
                    return

    def _enter_welcome_mode(self) -> None:
        self._session_started = False
        self._left_panel.setVisible(False)
        self._right_panel.setVisible(False)
        self._top_bar.setVisible(False)
        self._chat_composer_slot.removeWidget(self._composer_widget)
        self._welcome_composer_slot.addWidget(self._composer_widget)
        self._stack.setCurrentIndex(0)
        self._show_workspace_view()
        self._prompt.setFocus()

    def _enter_chat_mode(self) -> None:
        self._welcome_composer_slot.removeWidget(self._composer_widget)
        self._chat_composer_slot.addWidget(self._composer_widget)
        self._top_bar.setVisible(True)
        self._left_panel.setVisible(self._left_open)
        self._right_panel.setVisible(self._right_open)
        self._sync_panel_buttons()
        self._stack.setCurrentIndex(1)
        self._show_workspace_view()

    def _toggle_left_panel(self) -> None:
        if not self._session_started:
            return
        self._left_open = not self._left_open
        self.setUpdatesEnabled(False)
        try:
            self._left_panel.setVisible(self._left_open)
            self._sync_panel_buttons()
            if self.centralWidget() and self.centralWidget().layout():
                self.centralWidget().layout().activate()
        finally:
            self.setUpdatesEnabled(True)
            self.update()

    def _toggle_right_panel(self) -> None:
        if not self._session_started:
            return
        self._right_open = not self._right_open
        self.setUpdatesEnabled(False)
        try:
            self._right_panel.setVisible(self._right_open)
            self._sync_panel_buttons()
            if self.centralWidget() and self.centralWidget().layout():
                self.centralWidget().layout().activate()
        finally:
            self.setUpdatesEnabled(True)
            self.update()

    def _sync_panel_buttons(self) -> None:
        self._show_left_btn.setVisible(not self._left_open)
        self._show_right_btn.setVisible(not self._right_open)
        self._collapsed_ctx_btn.setVisible(not self._right_open)
        self._ext_btn.setVisible(not self._right_open)
        self._collapsed_ctx_btn.setText(f"○ {self._ctx_pct}%")

    def _on_quick_action(self, name: str) -> None:
        self._ensure_chat_view()
        self._append_system(f"Ação '{name.strip()}' ainda não implementada nesta etapa.")

    def _open_extensions_menu(self) -> None:
        menu = QMenu(self)
        for label in ("MCP", "Plugins", "Skills"):
            act = QAction(label, menu)
            act.triggered.connect(lambda _c=False, item=label: self._on_quick_action(item))
            menu.addAction(act)
        menu.exec(self._ext_btn.mapToGlobal(self._ext_btn.rect().bottomLeft()))

    def _open_project_picker(self) -> None:
        dialog = ProjectPickerDialog(self._workspace_dir, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_path is not None:
            self._workspace_dir = dialog.selected_path
            _save_recent_project(self._workspace_dir)
            self._project_btn.setText(f"▣ {self._workspace_dir.name} ▾")
            self._project_path_lbl.setText(_short_path(self._workspace_dir))
            if self._main_stack.currentIndex() == self._VIEW_HISTORY:
                self._refresh_history_projects()

    def _open_plus_menu(self) -> None:
        menu = QMenu(self)
        menu.setMinimumWidth(230)

        act_files = QAction("Imagens e arquivos	Ctrl+U", menu)
        act_files.triggered.connect(self._attach_files)
        menu.addAction(act_files)

        menu.addSeparator()

        act_cmd = QAction("Comandos	/", menu)
        act_cmd.triggered.connect(lambda: self._insert_prompt_prefix("/"))
        menu.addAction(act_cmd)

        act_ctx = QAction("Contexto	@", menu)
        act_ctx.triggered.connect(lambda: self._insert_prompt_prefix("@"))
        menu.addAction(act_ctx)

        act_sh = QAction("Comando shell	!", menu)
        act_sh.triggered.connect(lambda: self._insert_prompt_prefix("!"))
        menu.addAction(act_sh)

        menu.exec(self._plus_btn.mapToGlobal(self._plus_btn.rect().topLeft()))

    def _attach_files(self) -> None:
        dialog = QFileDialog(self, "Selecionar imagens ou arquivos", str(self._workspace_dir))
        dialog.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog, False)
        dialog.setNameFilter(
            "Todos os arquivos (*);;Imagens (*.png *.jpg *.jpeg *.webp *.gif)"
        )
        paths = dialog.selectedFiles() if dialog.exec() == QDialog.DialogCode.Accepted else []
        if not paths:
            return
        refs = " ".join(f"@{p}" for p in paths)
        current = self._prompt.toPlainText().rstrip()
        self._prompt.setPlainText(f"{current} {refs} ".lstrip() if current else f"{refs} ")
        cursor = self._prompt.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self._prompt.setTextCursor(cursor)
        self._prompt.setFocus()

    def _insert_prompt_prefix(self, prefix: str) -> None:
        if prefix == "!":
            self._set_shell_mode(True)
            return
        current = self._prompt.toPlainText()
        if not current.startswith(prefix):
            self._prompt.setPlainText(f"{prefix}{current}")
        cursor = self._prompt.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self._prompt.setTextCursor(cursor)
        self._prompt.setFocus()

    def _set_shell_mode(self, enabled: bool) -> None:
        self._shell_mode = enabled
        self._completion_list.setVisible(False)
        self._plus_btn.setVisible(not enabled)
        self._agent_btn.setVisible(not enabled)
        self._model_btn.setVisible(not enabled)
        self._shell_exit_hint.setVisible(enabled)
        if enabled:
            self._prompt.setPlaceholderText("Digite um comando shell... ex.: git status")
            self._send_btn.setText("↵")
            self._send_btn.setToolTip("Executar comando shell (Ctrl+Enter)")
            if self._prompt.toPlainText().strip() == "!":
                self._prompt.clear()
        else:
            self._prompt.setPlaceholderText("Peça algo, / para comandos, @ para contexto...")
            self._send_btn.setText("↑")
            self._send_btn.setToolTip("Enviar (Ctrl+Enter)")
        self._prompt.setFocus()

    def _on_prompt_changed(self) -> None:
        raw = self._prompt.toPlainText()
        if not self._shell_mode and raw == "!":
            self._set_shell_mode(True)
            return
        if self._shell_mode:
            self._completion_list.setVisible(False)
            return

        stripped = raw.lstrip()
        if stripped.startswith("/"):
            self._completion_mode = "/"
            self._populate_slash_completions(stripped[1:].lower())
            return

        at_idx = raw.rfind("@")
        if at_idx != -1 and (at_idx == 0 or raw[at_idx - 1].isspace()):
            token = raw[at_idx + 1 :]
            if " " not in token and "\n" not in token:
                self._completion_mode = "@"
                self._populate_at_completions(token.lower())
                return

        self._completion_mode = ""
        self._completion_list.setVisible(False)

    def _populate_slash_completions(self, query: str) -> None:
        commands = (
            ("/new", "Iniciar uma nova sessão"),
            ("/vault", "Listar notas disponíveis no Vault XDG"),
            ("/history", "Abrir histórico de chats"),
            ("/automations", "Abrir tela de automações"),
            ("/model", "Alternar modelo / provider"),
            ("/agent", "Alternar agente ativo"),
            ("/clear", "Limpar texto do campo de envio"),
        )
        self._completion_list.clear()
        for cmd, desc in commands:
            if query and query not in cmd.lower() and query not in desc.lower():
                continue
            item = QListWidgetItem(f"{cmd}   —   {desc}")
            item.setData(Qt.ItemDataRole.UserRole, cmd)
            self._completion_list.addItem(item)
        visible = self._completion_list.count() > 0
        self._completion_list.setVisible(visible)
        if visible:
            self._completion_list.setCurrentRow(0)

    def _populate_at_completions(self, query: str) -> None:
        if not self._vault_note_cache:
            try:
                with open_knowledge_runtime() as runtime:
                    self._vault_note_cache = [n.path for n in runtime.store.list_notes()]
            except KnowledgeStoreError:
                self._vault_note_cache = []

        self._completion_list.clear()
        for agent in self._agents:
            label = f"@{agent.id}   —   {agent.name}"
            if agent.role:
                label += f" ({agent.role})"
            if query and query not in agent.id.lower() and query not in agent.name.lower():
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, f"@{agent.id}")
            self._completion_list.addItem(item)

        for note in self._vault_note_cache:
            if query and query not in note.lower():
                continue
            item = QListWidgetItem(f"@{note}   —   Nota do Vault")
            item.setData(Qt.ItemDataRole.UserRole, f"@{note}")
            self._completion_list.addItem(item)

        visible = self._completion_list.count() > 0
        self._completion_list.setVisible(visible)
        if visible:
            self._completion_list.setCurrentRow(0)

    def _apply_completion_item(self, item: QListWidgetItem) -> None:
        value = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(value, str):
            return
        self._completion_list.setVisible(False)
        if self._completion_mode == "/":
            self._prompt.clear()
            if value == "/new":
                self._new_session()
            elif value == "/vault":
                self._show_vault_notes()
            elif value == "/history":
                self._show_history_page()
            elif value == "/automations":
                self._show_automations_page()
            elif value == "/model":
                self._open_model_menu()
            elif value == "/agent":
                self._open_agent_menu()
            elif value == "/clear":
                self._prompt.clear()
            return

        if self._completion_mode == "@":
            raw = self._prompt.toPlainText()
            at_idx = raw.rfind("@")
            prefix = raw[:at_idx] if at_idx != -1 else raw
            self._prompt.setPlainText(f"{prefix}{value} ")
            cursor = self._prompt.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self._prompt.setTextCursor(cursor)
            self._prompt.setFocus()

    def _run_shell_command(self, cmd: str) -> None:
        if not self._session_started:
            self._chat_title = _title_from_query(f"$ {cmd}")
            self._title_lbl.setText(self._chat_title)
            self._session_started = True
            self._save_active_session_state()
            self._refresh_sidebar_sessions()
            self._render_tabs()
            self._enter_chat_mode()

        safe_cmd = html.escape(cmd)
        self._append_html(
            f'<div style="background:{self._palette.surface_alt}; padding:8px 10px; '
            f'border-radius:8px; margin:8px 0; font-family:monospace;">'
            f'<b style="color:{self._palette.accent};">$ {safe_cmd}</b>'
            f'<pre style="margin:6px 0 4px 0; white-space:pre-wrap;">Executando...</pre>'
            f'</div>'
        )

        self._worker = ShellWorker(cmd, cwd=self._workspace_dir)
        self._worker.output_ready.connect(self._on_shell_output_ready)
        self._worker.finished.connect(lambda: self._set_busy(False))
        self._worker.start()

    def _on_shell_output_ready(self, output: str, exit_code: int) -> None:
        safe_out = html.escape(output.rstrip() or "(sem saída)")
        color = self._palette.success if exit_code == 0 else self._palette.error
        self._append_html(
            f'<div style="background:{self._palette.surface_alt}; padding:8px 10px; '
            f'border-radius:8px; margin:8px 0; font-family:monospace;">'
            f'<pre style="margin:6px 0 4px 0; white-space:pre-wrap;">{safe_out}</pre>'
            f'<span style="color:{color}; font-size:11px;">exit {exit_code}</span>'
            f'</div>'
        )

    def _format_model_btn_label(self) -> str:
        spec = _model_spec_by_id(self._current_model)
        return f"{spec.label} ▾"

    def _switch_theme(self, theme_id: str) -> None:
        self._apply_theme(theme_id)
        save_theme(theme_id)

    def _open_model_menu(self) -> None:
        popup = ModelPickerPopup(
            self._current_model,
            self._current_reasoning,
            self._on_model_picked,
            self,
        )
        pos = self._model_btn.mapToGlobal(self._model_btn.rect().bottomLeft())
        popup.move(pos.x(), pos.y() + 4)
        popup.exec()

    def _on_model_picked(self, spec: ModelSpec, reasoning: str) -> None:
        prev_model = self._current_model
        prev_reasoning = self._current_reasoning
        self._current_model = spec.id
        self._current_reasoning = reasoning if spec.reasoning_levels else ""
        self._model_btn.setText(self._format_model_btn_label())
        data = _load_ui_json()
        data["default_agent"] = spec.id
        data["default_reasoning"] = self._current_reasoning
        _save_ui_json(data)
        self._sync_status_views()
        if self._session_started and (
            prev_model != self._current_model or prev_reasoning != self._current_reasoning
        ):
            r_suffix = f" ({self._current_reasoning})" if self._current_reasoning else ""
            self._append_system(f"── modelo alterado para {spec.label}{r_suffix} ──")

    def _open_agent_menu(self) -> None:
        self._agents = load_agents()
        menu = QMenu(self)
        for agent in self._agents:
            label = f"{agent.name}  —  {agent.role}" if agent.role else agent.name
            act = QAction(label, menu)
            act.triggered.connect(lambda _c=False, a=agent: self._select_agent(a))
            menu.addAction(act)
        menu.exec(self._agent_btn.mapToGlobal(self._agent_btn.rect().topLeft()))

    def _select_model(self, model: str) -> None:
        self._current_model = model
        self._model_btn.setText(self._format_model_btn_label())
        self._sync_status_views()

    def _select_agent(self, agent: AgentProfile) -> None:
        self._current_agent_id = agent.id
        self._agent_btn.setText(f"{agent.name} ▾")
        self._sync_status_views()

    def _apply_theme(self, theme_name: str) -> None:
        self._palette = resolve_desktop_palette(theme_name)
        self.setStyleSheet(build_stylesheet(self._palette))
        self._sync_status_views()

    def _populate_sidebar_status(self) -> None:
        p = self._palette
        is_live = self._current_model != "local-preview"

        self._agents_list.clear()
        active_agent = self._current_agent()
        if active_agent is not None:
            item = QListWidgetItem(f"●  {active_agent.name}")
            item.setForeground(QColor(p.accent))
            if active_agent.role:
                item.setToolTip(active_agent.role)
            self._agents_list.addItem(item)

        self._providers_list.clear()
        provider_item = QListWidgetItem(
            f"{'●' if is_live else '○'}  {self._current_model} (atual)"
        )
        provider_item.setForeground(QColor(p.success if is_live else p.warning))
        self._providers_list.addItem(provider_item)

        for bg_provider in self._background_providers:
            if bg_provider == self._current_model:
                continue
            bg_item = QListWidgetItem(f"●  {bg_provider} (segundo plano)")
            bg_item.setForeground(QColor(p.info))
            self._providers_list.addItem(bg_item)

    def _refresh_agent_tree(self, *, busy: bool = False) -> None:
        p = self._palette
        if not self._session_started:
            self._tree_lbl.setText(
                f'<span style="color:{p.muted};">Nenhum agente em execução</span>'
            )
            return

        agent = self._current_agent()
        agent_name = agent.name if agent else self._current_model
        state = "executando" if busy else "pronto"
        color = p.info if busy else p.success
        ctx_line = (
            f'&nbsp;&nbsp;├─ <span style="color:{p.success};">✓</span> '
            f'Contexto (Vault XDG)<br>'
            if self._has_active_context
            else ""
        )
        self._tree_lbl.setText(
            f'<div style="line-height:1.6;">'
            f'<span style="color:{p.accent};">●</span> '
            f'<span style="color:{p.fg};">{html.escape(self._chat_title)}</span><br>'
            f'{ctx_line}'
            f'&nbsp;&nbsp;└─ <span style="color:{color};">●</span> '
            f'{html.escape(agent_name)} ({state})'
            f'</div>'
        )

    def _sync_status_views(self) -> None:
        agent = self._current_agent()
        agent_name = agent.name if agent else "—"
        mode = "stdio" if self._current_model != "local-preview" else "preview local"
        self._subtitle_lbl.setText(f"{agent_name} · {self._current_model} ({mode})")
        self._populate_sidebar_status()
        self._refresh_agent_tree(busy=bool(self._worker and self._worker.isRunning()))

    def _ensure_chat_view(self) -> None:
        if not self._session_started:
            self._session_started = True
            self._enter_chat_mode()
        else:
            self._show_workspace_view()

    def _append_html(self, snippet: str) -> None:
        self._ensure_chat_view()
        cursor = self._transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self._transcript.document().isEmpty():
            cursor.insertBlock()
        cursor.insertHtml(snippet)
        self._transcript.setTextCursor(cursor)
        self._transcript.ensureCursorVisible()
        self._save_active_session_state()

    def _append_system(self, text: str) -> None:
        safe = html.escape(text)
        self._append_html(
            f'<div style="color:{self._palette.muted}; margin:4px 0;">{safe}</div>'
        )

    def _markdown_to_html(self, md: str) -> str:
        p = self._palette
        pre_style = (
            f"background:{p.surface}; border:1px solid {p.border}; "
            f"border-radius:8px; padding:10px 12px; margin:8px 0; "
            f"font-family:monospace; font-size:12px; color:{p.fg}; white-space:pre-wrap;"
        )
        code_style = (
            f"background:{p.surface_alt}; color:{p.fg}; border:1px solid {p.border}; "
            f"padding:1px 5px; border-radius:4px; font-family:monospace; font-size:12px;"
        )
        link_style = f"color:{p.info}; text-decoration:none;"

        def _inline(raw: str) -> str:
            esc = html.escape(raw)
            esc = re.sub(
                r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
                rf'<a href="\2" style="{link_style}">\1</a>',
                esc,
            )
            esc = re.sub(r"`([^`]+)`", rf'<code style="{code_style}">\1</code>', esc)
            esc = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", esc)
            return esc

        parts: list[str] = []
        fence_re = re.compile(r"```([a-zA-Z0-9_-]*)\n(.*?)```", flags=re.DOTALL)
        pos = 0
        for m in fence_re.finditer(md):
            before = md[pos : m.start()]
            if before.strip():
                parts.append(self._render_markdown_prose(before, _inline))
            code_body = html.escape(m.group(2).rstrip("\n"))
            parts.append(f'<pre style="{pre_style}">{code_body}</pre>')
            pos = m.end()

        tail = md[pos:]
        if tail.strip():
            parts.append(self._render_markdown_prose(tail, _inline))
        return "".join(parts)

    def _render_markdown_prose(self, block: str, inline_fn) -> str:
        lines: list[str] = []
        in_list = False
        for raw_line in block.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("- "):
                if not in_list:
                    lines.append('<ul style="margin:6px 0 8px 18px; padding:0;">')
                    in_list = True
                lines.append(f'<li style="margin:3px 0;">{inline_fn(stripped[2:])}</li>')
            else:
                if in_list:
                    lines.append("</ul>")
                    in_list = False
                if stripped:
                    lines.append(f'<div style="margin:4px 0 6px 0;">{inline_fn(raw_line)}</div>')
        if in_list:
            lines.append("</ul>")
        return "".join(lines)

    def _new_session(self) -> None:
        self._create_and_activate_session(enter_welcome=True)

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
        self._completion_list.setVisible(False)
        if self._shell_mode:
            self._run_shell_command(query)
            return

        if not self._session_started:
            self._chat_title = _title_from_query(query)
            self._title_lbl.setText(self._chat_title)
            self._session_started = True
            self._save_active_session_state()
            self._refresh_sidebar_sessions()
            self._render_tabs()
            self._enter_chat_mode()

        now_str = datetime.now().strftime("%H:%M")
        self._turn_start_time = time.monotonic()
        self._activity_counts = {"search": 0, "web": 0, "tool": 0}
        self._active_assistant_bubble = None
        bubble = MessageBubble(
            is_user=True,
            palette=self._palette,
            on_copy=self._copy_raw_text,
            parent=self._messages_col,
        )
        bubble.set_user_text(query, f"Hoje, {now_str}")
        self._insert_message_bubble(bubble)

        self._current_reply = ""
        self._turn_prefix_inserted = False
        self._set_busy(True)

        worker = TurnWorker(
            query,
            agent_name=self._current_model,
            cwd=self._workspace_dir,
            connected=getattr(self, "_connected_session", None),
            reasoning=self._current_reasoning,
        )
        if hasattr(worker, 'activity_steps_updated'):
            worker.activity_steps_updated.connect(self._on_activity_steps_updated)
        elif hasattr(worker, 'activity_updated'):
            worker.activity_updated.connect(self._on_activity_updated)
        worker.sources_ready.connect(self._on_sources_ready)
        worker.delta_received.connect(self._on_delta)
        worker.turn_finished.connect(self._on_finished)
        worker.turn_cancelled.connect(self._on_cancelled)
        worker.turn_failed.connect(self._on_failed)
        worker.finished.connect(lambda: self._set_busy(False))
        worker.finished.connect(self._persist_worker_session)
        self._worker = worker
        worker.start()

    def _persist_worker_session(self, worker: TurnWorker) -> None:
        """Guarda a sessão do agente entre turnos para reutilização."""
        connected = getattr(worker, "_connected", None)
        if connected is not None:
            self._connected_session = connected


    def _set_busy(self, busy: bool) -> None:
        self._send_btn.setVisible(not busy)
        self._stop_btn.setVisible(busy)
        self._status_lbl.setText("Executando..." if busy else "")
        self._refresh_agent_tree(busy=busy)

    def _copy_raw_text(self, raw: str) -> None:
        QApplication.clipboard().setText(raw)
        self._status_lbl.setText("Copiado")

    def _insert_message_bubble(self, bubble: MessageBubble) -> None:
        self._ensure_chat_view()
        count = self._messages_layout.count()
        idx = max(0, count - 1)
        self._messages_layout.insertWidget(idx, bubble)
        fade_in_widget(bubble, duration=200, parent=self)
        QTimer.singleShot(
            0,
            lambda: self._chat_scroll.verticalScrollBar().setValue(
                self._chat_scroll.verticalScrollBar().maximum()
            ),
        )

    def _clear_message_bubbles(self) -> None:
        self._active_assistant_bubble = None
        while self._messages_layout.count() > 1:
            item = self._messages_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()


    def _on_activity_steps_updated(self, steps: list[dict[str, str]]) -> None:
        bubble = self._ensure_assistant_bubble()
        for idx, step in enumerate(steps):
            kind = step.get("kind") or "tool"
            label = step.get("label") or kind
            detail = step.get("detail") or ""
            raw_status = detail.lower()
            if "erro" in raw_status or kind == "error":
                status = "error"
            elif "conclu" in raw_status or "done" in raw_status:
                status = "completed"
            else:
                status = "running"
            bubble.upsert_activity(
                call_id=f"step-{idx}-{label}",
                kind=kind,
                detail=detail or label,
                status=status,
            )

    def _on_activity_updated(self, kind: str, detail: str) -> None:
        self._ensure_chat_view()
        if self._active_assistant_bubble is None:
            self._active_assistant_bubble = MessageBubble(
                is_user=False,
                palette=self._palette,
                on_copy=self._copy_raw_text,
                parent=self._messages_col,
            )
            self._insert_message_bubble(self._active_assistant_bubble)

        if not hasattr(self, "_activity_counts"):
            self._activity_counts = {"search": 0, "web": 0, "tool": 0}

        low = detail.lower()
        if "web" in low or "http" in low or "pesquis" in low:
            self._activity_counts["web"] += 1
        elif "search" in low or "busca" in low or "grep" in low or "find" in low:
            self._activity_counts["search"] += 1
        elif kind != "thinking":
            self._activity_counts["tool"] += 1

        summary_bits: list[str] = []
        if self._activity_counts["search"]:
            n = self._activity_counts["search"]
            summary_bits.append(f"{n} {'search' if n == 1 else 'searches'}")
        if self._activity_counts["web"]:
            n = self._activity_counts["web"]
            summary_bits.append(f"{n} {'web search' if n == 1 else 'web searches'}")
        if self._activity_counts["tool"]:
            n = self._activity_counts["tool"]
            summary_bits.append(f"{n} {'tool' if n == 1 else 'tools'}")

        if summary_bits:
            label = f"Explored {', '.join(summary_bits)}"
        elif kind == "thinking":
            label = "Thought"
        else:
            label = detail
        self._active_assistant_bubble.set_thought(label)

    def _on_sources_ready(self, sources: list[str], ctx_pct: int) -> None:
        self._sources_list.clear()
        for src in sources:
            self._sources_list.addItem(src)
        self._ctx_pct = ctx_pct
        self._ctx_bar.setValue(ctx_pct)
        self._ctx_label.setText(f"Contexto: {ctx_pct}%")
        self._collapsed_ctx_btn.setText(f"○ {ctx_pct}%")
        self._has_active_context = bool(sources)
        self._refresh_agent_tree(busy=bool(self._worker and self._worker.isRunning()))
        if sources:
            self._append_system(f"[fontes: {', '.join(sources)}]")
        self._save_active_session_state()

    def _ensure_reply_prefix(self) -> None:
        if not self._turn_prefix_inserted:
            self._current_reply_id = uuid.uuid4().hex[:8]
            cursor = self._transcript.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            if not self._transcript.document().isEmpty():
                cursor.insertBlock()
            self._reply_start_pos = cursor.position()
            self._turn_prefix_inserted = True

    def _flush_typing_buffer(self) -> None:
        if not self._typing_buffer:
            self._typing_timer.stop()
            return
        step = max(2, len(self._typing_buffer) // 6)
        chunk, self._typing_buffer = self._typing_buffer[:step], self._typing_buffer[step:]
        self._current_reply_rendered += chunk
        if self._active_assistant_bubble is None:
            self._active_assistant_bubble = MessageBubble(
                is_user=False,
                palette=self._palette,
                on_copy=self._copy_raw_text,
                parent=self._messages_col,
            )
            self._insert_message_bubble(self._active_assistant_bubble)
        self._active_assistant_bubble.set_assistant_content(
            self._current_reply,
            self._markdown_to_html(self._current_reply_rendered),
        )

    def _on_delta(self, delta: str) -> None:
        if not hasattr(self, "_current_reply_rendered"):
            self._current_reply_rendered = ""
        self._current_reply += delta
        self._typing_buffer += delta
        if not self._typing_timer.isActive():
            self._typing_timer.start()

    def _on_finished(self, content: str) -> None:
        self._typing_timer.stop()
        self._typing_buffer = ""
        final_text = content or self._current_reply
        if not final_text:
            if self._active_assistant_bubble is not None:
                self._active_assistant_bubble.set_thought("")
            return
        elapsed = max(0.1, time.monotonic() - self._turn_start_time) if self._turn_start_time else 0.1
        est_tokens = max(1, len(final_text) / 4.0)
        tok_s = est_tokens / elapsed
        spec = _model_spec_by_id(self._current_model)
        meta_line = f"{spec.label} · {elapsed:.1f}s · {tok_s:.1f} tok/s"
        if self._active_assistant_bubble is None:
            self._active_assistant_bubble = MessageBubble(
                is_user=False,
                palette=self._palette,
                on_copy=self._copy_raw_text,
                parent=self._messages_col,
            )
            self._insert_message_bubble(self._active_assistant_bubble)
        self._active_assistant_bubble.set_thought("")
        self._active_assistant_bubble.set_assistant_content(
            final_text,
            self._markdown_to_html(final_text),
            meta_line,
        )
        self._current_reply_rendered = ""
        self._active_assistant_bubble = None
        self._save_active_session_state()

    def _on_cancelled(self) -> None:
        if self._active_assistant_bubble is not None:
            self._active_assistant_bubble.set_thought("")
        self._append_html(
            f'<div style="color:{self._palette.warning}; margin:4px 0;">[turno cancelado]</div>'
        )

    def _on_failed(self, message: str) -> None:
        if self._active_assistant_bubble is not None:
            self._active_assistant_bubble.set_thought("")
        safe = html.escape(message)
        self._append_html(
            f'<div style="color:{self._palette.error}; margin:4px 0;">Erro: {safe}</div>'
        )

    def _cancel_turn(self) -> None:
        if self._completion_list.isVisible():
            self._completion_list.setVisible(False)
            return
        if self._shell_mode:
            self._set_shell_mode(False)
            return
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel_turn()


def run_desktop_app(*, theme_name: str | None = None) -> int:
    """Launch the PySide6 desktop application."""
    app = QApplication.instance() or QApplication([])
    window = LothyrMainWindow(theme_name=theme_name)
    window.show()
    return int(app.exec())
