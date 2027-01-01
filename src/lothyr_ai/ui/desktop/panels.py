"""Painéis laterais da UI desktop LOTHYR.

Contém:
- build_sidebar: barra lateral esquerda com sessões, agentes e providers
- build_right_panel: painel direito com contexto, ações rápidas, árvore de agentes
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)


def build_sidebar(window) -> QFrame:
    """Constrói a barra lateral esquerda com sessões, agentes e providers."""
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
    hide_left.clicked.connect(window._toggle_left_panel)
    brand_row.addWidget(hide_left)
    layout.addLayout(brand_row)

    new_btn = QPushButton("+ Nova sessão", objectName="primaryBtn")
    new_btn.clicked.connect(window._new_session)
    layout.addWidget(new_btn)

    mem_btn = QPushButton("◈ Memória (Vault XDG)", objectName="navBtn")
    mem_btn.clicked.connect(window._show_vault_notes)
    layout.addWidget(mem_btn)

    layout.addWidget(QLabel("SESSÕES", objectName="sectionTitle"))
    window._sessions_list = QListWidget()
    window._sessions_list.itemClicked.connect(window._on_sidebar_session_clicked)
    window._sessions_list.setMaximumHeight(160)
    layout.addWidget(window._sessions_list)

    layout.addWidget(QLabel("AGENTES", objectName="sectionTitle"))
    window._agents_list = QListWidget()
    window._agents_list.setMaximumHeight(72)
    layout.addWidget(window._agents_list)

    layout.addWidget(QLabel("PROVIDERS", objectName="sectionTitle"))
    window._providers_list = QListWidget()
    window._providers_list.setMaximumHeight(96)
    layout.addWidget(window._providers_list)

    layout.addStretch(1)
    return panel


def build_right_panel(window) -> QFrame:
    """Constrói o painel direito com contexto, ações rápidas e árvore de agentes."""
    panel = QFrame(objectName="rightPanel")
    panel.setFixedWidth(280)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(12, 12, 12, 12)
    layout.setSpacing(8)

    top = QHBoxLayout()
    plus = QPushButton("+", objectName="iconToggleBtn")
    plus.setToolTip("Nova sessão")
    plus.clicked.connect(window._new_session)
    top.addWidget(plus)
    top.addStretch(1)
    collapse = QPushButton("◨", objectName="iconToggleBtn")
    collapse.setToolTip("Recolher painel direito (Ctrl+Alt+S)")
    collapse.clicked.connect(window._toggle_right_panel)
    top.addWidget(collapse)
    layout.addLayout(top)

    ctx_card = QFrame(objectName="card")
    ctx_l = QVBoxLayout(ctx_card)
    ctx_l.setContentsMargins(10, 8, 10, 8)
    window._ctx_label = QLabel("Contexto: 0%")
    ctx_l.addWidget(window._ctx_label)
    window._ctx_bar = QProgressBar(objectName="ctxBar")
    window._ctx_bar.setRange(0, 100)
    window._ctx_bar.setValue(0)
    window._ctx_bar.setTextVisible(False)
    ctx_l.addWidget(window._ctx_bar)
    layout.addWidget(ctx_card)

    layout.addWidget(QLabel("AÇÕES RÁPIDAS", objectName="sectionTitle"))
    for label, shortcut in (
        ("±  Revisar alterações", "Ctrl+Alt+R"),
        ("◎  Navegador", "Ctrl+Alt+B"),
        (">_  Terminal", "Ctrl+Alt+T"),
        ("□  Abrir arquivo", "Ctrl+Alt+P"),
    ):
        btn = QPushButton(f"{label}     {shortcut}", objectName="quickActionRow")
        btn.clicked.connect(lambda _c=False, name=label: window._on_quick_action(name))
        layout.addWidget(btn)

    layout.addWidget(QLabel("ÁRVORE DE AGENTES", objectName="sectionTitle"))
    window._tree_lbl = QLabel(objectName="muted")
    window._tree_lbl.setTextFormat(Qt.TextFormat.RichText)
    window._tree_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    layout.addWidget(window._tree_lbl)

    layout.addWidget(QLabel("FONTES DO VAULT", objectName="sectionTitle"))
    window._sources_list = QListWidget()
    window._sources_list.setMaximumHeight(140)
    layout.addWidget(window._sources_list)

    layout.addStretch(1)
    return panel
