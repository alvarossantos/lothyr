"""Página de conhecimento (vault de notas) para o desktop LOTHYR.

Exibe notas Markdown armazenadas no KnowledgeStore com estados:
- vazio: nenhuma nota encontrada
- carregando: enquanto busca dados
- erro: falha ao ler/escrever (mensagem sanitizada)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.context.knowledge_store import (
    KnowledgeStore,
    KnowledgeStoreError,
    NoteNotFoundError,
    NotePathError,
)
from lothyr_ai.ui.desktop.animations import fade_in_widget
from lothyr_ai.ui.desktop.state_view import StateView
from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class KnowledgeView(QWidget):
    """Widget de listagem e leitura de notas Markdown do vault."""

    def __init__(
        self,
        store: KnowledgeStore,
        *,
        palette: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self._palette = palette or resolve_desktop_palette()
        self._current_note: str | None = None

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

        self._title_lbl = QLabel("Base de Conhecimento")
        self._title_lbl.setObjectName("pageTitle")
        header_layout.addWidget(self._title_lbl)

        self._refresh_btn = QPushButton("↻")
        self._refresh_btn.setObjectName("iconToggleBtn")
        self._refresh_btn.setToolTip("Atualizar lista de notas")
        self._refresh_btn.clicked.connect(self._refresh)
        header_layout.addStretch(1)
        header_layout.addWidget(self._refresh_btn)

        layout.addWidget(header)

        # Busca
        self._search_input = QLineEdit()
        self._search_input.setObjectName("searchInput")
        self._search_input.setPlaceholderText("Buscar notas...")
        self._search_input.textChanged.connect(self._filter_notes)
        layout.addWidget(self._search_input)

        # Lista de notas
        self._notes_list = QListWidget()
        self._notes_list.setObjectName("notesList")
        self._notes_list.itemClicked.connect(self._on_note_clicked)
        layout.addWidget(self._notes_list, stretch=1)

        # Área de conteúdo (inicialmente vazia)
        self._content_frame = QFrame()
        self._content_frame.setObjectName("card")
        content_layout = QVBoxLayout(self._content_frame)

        self._state_view = StateView.empty(
            "Selecione uma nota para visualizar.",
            palette=self._palette,
        )
        content_layout.addWidget(self._state_view)

        self._content_text = QLabel()
        self._content_text.setObjectName("noteContent")
        self._content_text.setWordWrap(True)
        self._content_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        content_layout.addWidget(self._content_text)
        self._content_text.hide()

        layout.addWidget(self._content_frame, stretch=1)

        # Barra de status
        self._status_lbl = QLabel()
        self._status_lbl.setObjectName("muted")
        layout.addWidget(self._status_lbl)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Recarrega a lista de notas do vault."""
        self._refresh()

    def open_note(self, note_path: str) -> None:
        """Abre uma nota específica pelo caminho.

        Usado para navegação cruzada (ex.: seleção de nó no grafo de
        memória). Se a nota não estiver na lista atual, ela é adicionada
        antes de ser aberta.

        Garante isolamento do vault: apenas notas dentro do vault_dir
        do store podem ser abertas, bloqueando tentativas de acesso
        fora do diretório permitido (zero-vaza).
        """
        path = Path(note_path)
        if not path.exists():
            return

        # Validação de isolamento: apenas notas dentro do vault_dir do store
        try:
            path.resolve().relative_to(self._store.root)
        except ValueError:
            self._state_view.set_state(
                "error",
                "Nota fora do vault permitido",
                f"Caminho {note_path} está fora do vault isolado.",
            )
            self._content_text.hide()
            return

        # Procura o item existente na lista
        for i in range(self._notes_list.count()):
            item = self._notes_list.item(i)
            if item.data(1) == str(path):
                self._notes_list.setCurrentItem(item)
                self._on_note_clicked(item)
                return

        # Se não estiver na lista, tenta ler diretamente
        try:
            rel_path = path.resolve().relative_to(self._store.root).as_posix()
            doc = self._store.read_note(rel_path)
        except (KnowledgeStoreError, NoteNotFoundError, NotePathError, ValueError) as exc:
            self._state_view.set_state(
                "error",
                "Não foi possível ler a nota",
                str(exc),
            )
            self._content_text.hide()
            return

        self._current_note = str(path)
        self._title_lbl.setText(doc.title or doc.path)
        self._content_text.setText(doc.content)
        self._state_view.hide()
        self._content_text.show()
        self._status_lbl.setText(f"Nota: {doc.path}")


    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        """Atualiza a lista de notas."""
        self._notes_list.clear()
        self._status_lbl.setText("")

        try:
            notes = self._store.list_notes()
        except Exception as exc:  # noqa: BLE001 - sanitizar qualquer falha do store
            self._state_view.set_state(
                "error",
                "Não foi possível listar notas",
                str(exc),
            )
            self._content_text.hide()
            return

        if not notes:
            self._state_view.set_state(
                "empty",
                "Nenhuma nota encontrada.",
            )
            self._content_text.hide()
            return

        for note in notes:
            item = QListWidgetItem(note.title or note.path)
            item.setData(1, note.path)  # UserRole = 1
            self._notes_list.addItem(item)

        self._status_lbl.setText(f"{len(notes)} nota(s) encontrada(s).")

    def _filter_notes(self, text: str) -> None:
        """Filtra a lista de notas pelo texto de busca."""
        for i in range(self._notes_list.count()):
            item = self._notes_list.item(i)
            match = text.lower() in item.text().lower()
            item.setHidden(not match)

    def _on_note_clicked(self, item: QListWidgetItem) -> None:
        """Abre uma nota selecionada."""
        path = item.data(1)
        if not path:
            return

        try:
            doc = self._store.read_note(path)
        except (KnowledgeStoreError, NoteNotFoundError, NotePathError) as exc:
            self._state_view.set_state(
                "error",
                "Não foi possível ler a nota",
                str(exc),
            )
            self._content_text.hide()
            return

        self._current_note = path
        self._title_lbl.setText(doc.title or doc.path)
        self._content_text.setText(doc.content)
        self._state_view.hide()
        self._content_text.show()
        self._status_lbl.setText(f"Nota: {doc.path}")

    def _show_error(self, message: str) -> None:
        """Exibe erro sanitizado na área de conteúdo."""
        self._state_view.set_state("error", message)
        self._state_view.show()
        self._content_text.hide()
        self._status_lbl.setText("Erro ao carregar nota.")

    def reset_state(self) -> None:
        """Limpa o estado da view ao sair da aba.

        Remove a nota selecionada, esconde o conteúdo e reseta o estado
        para evitar vazamento de informações entre abas.
        """
        self._current_note = None
        self._notes_list.clearSelection()
        self._content_text.hide()
        self._state_view.set_state("empty", "Selecione uma nota para visualizar.")
        self._state_view.show()
        self._status_lbl.setText("")

    def _show_loading(self) -> None:
        """Exibe estado de carregamento."""
        self._state_view.set_state("loading", "Carregando…")
        self._state_view.show()
        self._content_text.hide()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def showEvent(self, event: Any) -> None:  # type: ignore[override]
        super().showEvent(event)
        fade_in_widget(self, duration=200, parent=self)
