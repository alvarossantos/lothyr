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
    panel.setFixedWidth(220)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(4)

    # Brand + toggle
    brand_row = QHBoxLayout()
    brand_row.setContentsMargins(4, 4, 4, 4)
    brand_row.addWidget(QLabel("LOTHYR", objectName="brandTitle"))
    brand_row.addStretch(1)
    hide_left = QPushButton("◧", objectName="iconToggleBtn")
    hide_left.setToolTip("Recolher barra lateral (Ctrl+B)")
    hide_left.setFixedSize(28, 28)
    hide_left.clicked.connect(window._toggle_left_panel)
    brand_row.addWidget(hide_left)
    layout.addLayout(brand_row)

    # -------- WORKSPACE --------
    layout.addWidget(QLabel("WORKSPACE", objectName="sectionTitle"))

    def _add_nav(label: str, handler, tooltip: str = ""):
        btn = QPushButton(label, objectName="navBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(handler)
        if tooltip:
            btn.setToolTip(tooltip)
        layout.addWidget(btn)
        return btn

    window._nav_sessions_btn = _add_nav("Sessão atual", lambda: window._set_nav_active(0), "Workspace (Ctrl+1)")
    window._nav_history_btn = _add_nav("Histórico", lambda: window._set_nav_active(1), "Histórico (Ctrl+2)")
    window._nav_search_btn = _add_nav("Pesquisar", lambda: window._set_nav_active(2), "Pesquisar (Ctrl+3)")
    window._nav_automations_btn = _add_nav("Automações", lambda: window._set_nav_active(3), "Automações (Ctrl+4)")

    # -------- FERRAMENTAS --------
    layout.addWidget(QLabel("FERRAMENTAS", objectName="sectionTitle"))

    window._nav_knowledge_btn = _add_nav("Conhecimento", window._show_knowledge_view, "Base de Conhecimento (Ctrl+5)")
    window._nav_approvals_btn = _add_nav("Aprovações", window._show_approvals_view, "Aprovações (Ctrl+6)")
    window._nav_gateway_btn = _add_nav("Gateway", window._show_gateway_view, "Hermes Gateway (Ctrl+7)")
    window._nav_providers_btn = _add_nav("Provedores", window._show_providers_view, "Provedores (Ctrl+8)")
    window._nav_mcp_btn = _add_nav("Gov. MCP", window._show_mcp_governance_view, "Governança MCP (Ctrl+9)")
    window._nav_permission_btn = _add_nav("Permissão", window._show_permission_view, "Permissão (Ctrl+0)")
    window._nav_memory_btn = _add_nav("Memória", window._show_memory_graph_view, "Grafo de Memória")
    window._nav_browser_btn = _add_nav("Navegador", window._show_browser_view, "Navegador")
    window._nav_terminal_btn = _add_nav("Terminal", window._show_terminal_view, "Terminal")

    # -------- SESSÕES --------
    layout.addWidget(QLabel("SESSÕES", objectName="sectionTitle"))

    new_btn = QPushButton("+ Nova", objectName="primaryBtn")
    new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    new_btn.setToolTip("Nova sessão (Ctrl+N)")
    new_btn.clicked.connect(window._new_session)
    layout.addWidget(new_btn)

    window._sessions_list = QListWidget()
    window._sessions_list.setObjectName("sidebarList")
    window._sessions_list.itemClicked.connect(window._on_sidebar_session_clicked)
    window._sessions_list.setMaximumHeight(140)
    layout.addWidget(window._sessions_list)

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
