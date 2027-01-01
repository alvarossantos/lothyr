"""Componente de estado unificado para views do desktop LOTHYR.

Padroniza a apresentação dos estados:
- vazio: nenhum item encontrado
- carregando: operação em andamento
- erro: falha sanitizada (sem vazar segredos ou detalhes internos)
- desabilitado: funcionalidade opt-in não habilitada

Todas as views da MainWindow devem usar este componente para manter
consistência visual entre telas.
"""

from __future__ import annotations

from typing import Any, ClassVar

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class StateView(QWidget):
    """Widget de estado padronizado para views da MainWindow.

    Exibe um ícone de ponto colorido, título e descrição, alinhados ao
    centro da área disponível. Usado para estados vazio/carregando/erro/
    desabilitado sem duplicar HTML/estilos em cada view.
    """

    _ICON_BY_STATE: ClassVar[dict[str, str]] = {
        "empty": "◌",
        "loading": "⟳",
        "error": "⚠",
        "disabled": "⊘",
    }

    _COLOR_PROP_BY_STATE: ClassVar[dict[str, str]] = {
        "empty": "muted",
        "loading": "thinking",
        "error": "error",
        "disabled": "idle",
    }

    def __init__(
        self,
        *,
        state: str = "empty",
        title: str = "",
        description: str = "",
        palette: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette or resolve_desktop_palette()
        self._state = state

        self._build_ui()
        self.set_state(state, title, description)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._dot = QLabel("●")
        self._dot.setObjectName("statusDot")
        layout.addWidget(self._dot, alignment=Qt.AlignmentFlag.AlignCenter)

        self._title_lbl = QLabel()
        self._title_lbl.setObjectName("pageTitle")
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._title_lbl, alignment=Qt.AlignmentFlag.AlignCenter)

        self._desc_lbl = QLabel()
        self._desc_lbl.setObjectName("muted")
        self._desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._desc_lbl.setWordWrap(True)
        layout.addWidget(self._desc_lbl, alignment=Qt.AlignmentFlag.AlignCenter)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_state(
        self,
        state: str,
        title: str = "",
        description: str = "",
    ) -> None:
        """Atualiza o estado, título e descrição do componente."""
        self._state = state

        self._dot.setText(self._ICON_BY_STATE.get(state, "●"))
        self._dot.setProperty(self._COLOR_PROP_BY_STATE.get(state, "idle"), "true")
        # Resetar outras propriedades de cor para não acumular
        for other_state, other_prop in self._COLOR_PROP_BY_STATE.items():
            if other_state != state:
                self._dot.setProperty(other_prop, "false")
        self._dot.style().unpolish(self._dot)
        self._dot.style().polish(self._dot)

        self._title_lbl.setText(title)
        self._desc_lbl.setText(description)

        self._title_lbl.setVisible(bool(title))
        self._desc_lbl.setVisible(bool(description))

    # ------------------------------------------------------------------
    # Convenience factories
    # ------------------------------------------------------------------

    @classmethod
    def empty(cls, title: str, description: str = "", palette: Any | None = None) -> StateView:
        """Estado vazio: nenhum item encontrado."""
        return cls(state="empty", title=title, description=description, palette=palette)

    @classmethod
    def loading(cls, title: str = "Carregando…", description: str = "", palette: Any | None = None) -> StateView:
        """Estado carregando: operação em andamento."""
        return cls(state="loading", title=title, description=description, palette=palette)

    @classmethod
    def error(cls, title: str, description: str = "", palette: Any | None = None) -> StateView:
        """Estado erro: falha sanitizada, sem vazar segredos ou detalhes internos."""
        return cls(state="error", title=title, description=description, palette=palette)

    @classmethod
    def disabled(cls, title: str, description: str = "", palette: Any | None = None) -> StateView:
        """Estado desabilitado: funcionalidade opt-in não habilitada."""
        return cls(state="disabled", title=title, description=description, palette=palette)
