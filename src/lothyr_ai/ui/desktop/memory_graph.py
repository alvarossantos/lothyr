"""Grafo de memória para visualização de notas do vault.

Exibe notas como nós e conexões entre elas como arestas, permitindo
navegação visual pelo conhecimento armazenado no vault XDG.

O ``vault_dir`` pode ser injetado para isolamento em testes (tmp_path),
evitando dependência do XDG real do usuário.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from lothyr_ai.context.runtime import open_knowledge_runtime
from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class MemoryGraphWidget(QFrame):
    """Widget que renderiza um grafo simples de notas do vault."""

    def __init__(
        self,
        *,
        palette: Any = None,
        vault_dir: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette or resolve_desktop_palette()
        self._vault_dir = vault_dir
        self._nodes: list[dict[str, Any]] = []
        self._edges: list[tuple[str, str]] = []
        self.setMinimumSize(400, 300)
        self.setFrameStyle(QFrame.Shape.StyledPanel)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self._reload)
        self._refresh_timer.start(500)

    def _reload(self) -> None:
        try:
            with open_knowledge_runtime(vault_path=self._vault_dir) as runtime:
                notes = runtime.store.list_notes()
        except OSError:
            notes = []

        self._nodes = [
            {"id": n.path, "label": n.path, "x": 0.0, "y": 0.0}
            for n in notes[:20]
        ]
        # Cria arestas simples entre notas consecutivas
        self._edges = [
            (self._nodes[i]["id"], self._nodes[i + 1]["id"])
            for i in range(max(0, len(self._nodes) - 1))
        ]
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if not self._nodes:
            painter.setPen(QPen(QColor(self._palette.muted)))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Nenhuma nota no vault",
            )
            return

        # Layout simples em círculo
        center_x = self.width() / 2
        center_y = self.height() / 2
        radius = min(center_x, center_y) * 0.7
        n = len(self._nodes)

        # Desenha arestas
        pen = QPen(QColor(self._palette.border))
        pen.setWidth(1)
        painter.setPen(pen)
        for src_id, dst_id in self._edges:
            src = next((nd for nd in self._nodes if nd["id"] == src_id), None)
            dst = next((nd for nd in self._nodes if nd["id"] == dst_id), None)
            if src is None or dst is None:
                continue
            sx = center_x + radius * math.cos(2 * math.pi * self._nodes.index(src) / n)
            sy = center_y + radius * math.sin(2 * math.pi * self._nodes.index(src) / n)
            dx = center_x + radius * math.cos(2 * math.pi * self._nodes.index(dst) / n)
            dy = center_y + radius * math.sin(2 * math.pi * self._nodes.index(dst) / n)
            painter.drawLine(int(sx), int(sy), int(dx), int(dy))

        # Desenha nós
        for i, node in enumerate(self._nodes):
            angle = 2 * math.pi * i / n
            nx = int(center_x + radius * math.cos(angle))
            ny = int(center_y + radius * math.sin(angle))
            painter.setBrush(QColor(self._palette.accent))
            painter.setPen(QPen(QColor(self._palette.fg), 1))
            painter.drawEllipse(nx - 6, ny - 6, 12, 12)
            painter.setPen(QPen(QColor(self._palette.muted)))
            painter.drawText(nx + 8, ny + 4, node["label"][:12])


class MemoryGraphPanel(QWidget):
    """Painel contendo o grafo de memória com título e controles.

    O ``vault_dir`` é passado para o ``MemoryGraphWidget`` para isolamento
    em testes (tmp_path), evitando dependência do XDG real do usuário.

    Sinais:
        note_selected(str): emitido quando um nó do grafo é selecionado,
            passando o caminho da nota.
    """

    note_selected = Signal(str)

    def __init__(
        self,
        *,
        palette: Any = None,
        vault_dir: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette or resolve_desktop_palette()
        self._vault_dir = vault_dir
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Grafo de Memória", objectName="pageTitle")
        title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {self._palette.fg};")
        header.addWidget(title)
        header.addStretch(1)
        refresh_btn = QLabel("🔄", objectName="muted")
        refresh_btn.setToolTip("Atualizar grafo")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.mousePressEvent = lambda _e: self._graph._reload()  # type: ignore[attr-defined]
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        self._graph = MemoryGraphWidget(
            palette=self._palette, vault_dir=self._vault_dir
        )
        layout.addWidget(self._graph, stretch=1)

        sub = QLabel(
            "Conexões entre notas do vault XDG. Passe o mouse sobre um nó para ver detalhes.",
            objectName="muted",
        )
        sub.setStyleSheet(f"font-size: 11px; color: {self._palette.muted};")
        layout.addWidget(sub)

    def select_note(self, note_path: str) -> None:
        """Emite o sinal de seleção de nota para navegação cruzada."""
        self.note_selected.emit(note_path)
