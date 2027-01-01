"""Diálogos da UI desktop LOTHYR.

Contém:
- ModelPickerPopup: seletor de modelo/provedor com níveis de raciocínio
- ProjectPickerDialog: seletor de diretório de projeto
- SearchSessionsDialog: busca rápida de chats (Ctrl+K)
- CreateAutomationDialog: formulário para nova automação
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


def _short_path(path: Path) -> str:
    return str(path).replace(str(Path.home()), "~")


def _load_recent_projects(current: Path) -> list[str]:
    import json
    import os

    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    ui_config_path = base / "lothyr" / "ui.json"
    try:
        data = json.loads(ui_config_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            raw = data.get("recent_projects")
    except (OSError, ValueError, TypeError):
        raw = None
    items: list[str] = [str(current)]
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, str) and entry not in items and Path(entry).is_dir():
                items.append(entry)
    return items[:12]


class ModelPickerPopup(QDialog):
    """OpenCode-style searchable model picker with conditional reasoning levels."""

    def __init__(
        self,
        current_model_id: str,
        current_reasoning: str,
        on_select: Callable,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(340)

        self._on_select = on_select
        from lothyr_ai.ui.desktop.main_window import (
            _model_spec_by_id,
        )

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

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _render_models(self, query: str) -> None:
        self._clear_layout(self._list_layout)
        q = query.strip().lower()

        groups = {}
        from lothyr_ai.ui.desktop.main_window import MODEL_CATALOG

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

    def _pick_model(self, spec) -> None:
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

    def __init__(
        self, sessions: list[tuple[str, str]], parent: QWidget | None = None
    ) -> None:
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
        self.created = None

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
        self._prompt.setPlaceholderText(
            "O que o agente deve fazer em uma nova sessão..."
        )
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
        from lothyr_ai.ui.desktop.main_window import AutomationEntry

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
