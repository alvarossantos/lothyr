"""Theme tokens and QSS stylesheet builder for the LOTHYR desktop UI."""

from __future__ import annotations

from dataclasses import dataclass

from lothyr_ai.ui.tui import load_saved_theme


@dataclass(frozen=True, slots=True)
class DesktopPalette:
    """Color tokens for PySide6 widgets."""

    name: str
    bg: str
    surface: str
    surface_alt: str
    border: str
    border_strong: str
    fg: str
    muted: str
    accent: str
    accent_text: str
    success: str
    warning: str
    info: str
    error: str


DESKTOP_PALETTES: dict[str, DesktopPalette] = {
    "dark": DesktopPalette(
        name="dark",
        bg="#050505",
        surface="#0e0e0e",
        surface_alt="#171717",
        border="#222222",
        border_strong="#333333",
        fg="#ededed",
        muted="#808080",
        accent="#d4d4d8",
        accent_text="#09090b",
        success="#4ade80",
        warning="#facc15",
        info="#60a5fa",
        error="#f87171",
    ),
    "white": DesktopPalette(
        name="white",
        bg="#f7f7f8",
        surface="#ffffff",
        surface_alt="#f0f0f2",
        border="#e4e4e7",
        border_strong="#cfcfd6",
        fg="#111113",
        muted="#71717a",
        accent="#18181b",
        accent_text="#fafafa",
        success="#16a34a",
        warning="#ca8a04",
        info="#2563eb",
        error="#dc2626",
    ),
    "figma-dark": DesktopPalette(
        name="figma-dark",
        bg="#14131c",
        surface="#1a1924",
        surface_alt="#232130",
        border="#322f42",
        border_strong="#45415a",
        fg="#e2dfef",
        muted="#85809c",
        accent="#c8a8ff",
        accent_text="#16141f",
        success="#8ad8a3",
        warning="#e5c07b",
        info="#7aa2f7",
        error="#e06c75",
    ),
    "tokyo-night": DesktopPalette(
        name="tokyo-night",
        bg="#16161e",
        surface="#1a1b26",
        surface_alt="#24283b",
        border="#3b4261",
        border_strong="#525c87",
        fg="#c0caf5",
        muted="#6872a1",
        accent="#bb9af7",
        accent_text="#16161e",
        success="#9ece6a",
        warning="#e0af68",
        info="#7aa2f7",
        error="#f7768e",
    ),
    "catppuccin-mocha": DesktopPalette(
        name="catppuccin-mocha",
        bg="#181825",
        surface="#1e1e2e",
        surface_alt="#262637",
        border="#45475a",
        border_strong="#585b70",
        fg="#cdd6f4",
        muted="#7f849c",
        accent="#cba6f7",
        accent_text="#11111b",
        success="#a6e3a1",
        warning="#f9e2af",
        info="#89b4fa",
        error="#f38ba8",
    ),
    "nord": DesktopPalette(
        name="nord",
        bg="#242933",
        surface="#2e3440",
        surface_alt="#3b4252",
        border="#4c566a",
        border_strong="#616e88",
        fg="#eceff4",
        muted="#8f9db3",
        accent="#b48ead",
        accent_text="#2e3440",
        success="#a3be8c",
        warning="#ebcb8b",
        info="#88c0d0",
        error="#bf616a",
    ),
}


def resolve_desktop_palette(theme_name: str | None = None) -> DesktopPalette:
    """Resolve the active palette from explicit choice or saved ui.json."""
    chosen = theme_name or load_saved_theme("dark")
    if chosen == "shell":
        return DESKTOP_PALETTES["dark"]
    return DESKTOP_PALETTES.get(chosen, DESKTOP_PALETTES["dark"])


def build_stylesheet(p: DesktopPalette) -> str:
    """Generate a refined, low-noise OpenCode-inspired QSS stylesheet."""
    return f"""
    QMainWindow, QWidget#root, QDialog#projectDialog {{
        background-color: {p.bg};
        color: {p.fg};
        font-family: "Inter", "Cantarell", "Noto Sans", sans-serif;
        font-size: 13px;
        border: none;
    }}

    QFrame#chromeBar {{
        background-color: {p.bg};
        border-bottom: 1px solid {p.border};
    }}

    QFrame#sidebar, QFrame#rightPanel {{
        background-color: {p.surface_alt};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}

    QFrame#chatArea {{
        background-color: {p.bg};
    }}

    QFrame#card, QFrame#composer {{
        background-color: {p.surface};
        border: 1px solid {p.border};
        border-radius: 12px;
    }}

    QFrame#composer:focus-within {{
        border-color: {p.border_strong};
    }}

    /* Quick action buttons no empty state */
    QPushButton#quickActionBtn {{
        background-color: {p.surface_alt};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 8px 16px;
        font-size: 12px;
        color: {p.fg};
    }}
    QPushButton#quickActionBtn:hover {{
        background-color: {p.surface};
        border-color: {p.border_strong};
    }}

    QScrollArea#modelScroll, QWidget#modelListHost {{
        background-color: transparent;
        border: none;
    }}

    QFrame#modelPopup {{
        background-color: {p.surface};
        border: 1px solid {p.border_strong};
        border-radius: 12px;
    }}

    QFrame#reasoningBar {{
        background-color: {p.surface};
        border-top: 1px solid {p.border};
        border-bottom-left-radius: 12px;
        border-bottom-right-radius: 12px;
    }}

    QLabel {{
        color: {p.fg};
        background: transparent;
    }}

    QLabel#brandTitle {{
        color: {p.fg};
        font-size: 14px;
        font-weight: 700;
        letter-spacing: 1.4px;
    }}

    QLabel#opencodeWordmark {{
        color: {p.accent};
        font-size: 56px;
        font-weight: 800;
        letter-spacing: 8px;
    }}

    QLabel#sectionTitle {{
        color: {p.muted};
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 0.9px;
        margin-top: 8px;
    }}

    QLabel#muted {{
        color: {p.muted};
        font-size: 12px;
    }}

    QLabel#chatTitle, QLabel#pageTitle {{
        color: {p.fg};
        font-size: 14px;
        font-weight: 600;
    }}

    QLabel#emptyIcon {{
        color: {p.muted};
        font-size: 26px;
    }}

    QLabel#kbdHint {{
        background-color: {p.surface_alt};
        color: {p.muted};
        border: 1px solid {p.border};
        border-radius: 4px;
        padding: 1px 5px;
        font-size: 10px;
        font-family: monospace;
    }}

    QLabel#modelBadge {{
        color: {p.muted};
        font-size: 11px;
        padding-left: 6px;
    }}

    QLabel#modelBadgeFree {{
        color: {p.info};
        font-size: 11px;
        font-weight: 600;
        padding-left: 6px;
    }}

    QLabel#modelGroupTitle {{
        color: {p.muted};
        font-size: 11px;
        font-weight: 600;
        padding: 8px 10px 4px 10px;
    }}

    QPushButton {{
        background-color: {p.surface_alt};
        color: {p.fg};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 5px 10px;
    }}

    QPushButton:hover {{
        border-color: {p.border_strong};
    }}

    QPushButton#primaryBtn {{
        background-color: {p.accent};
        color: {p.accent_text};
        border: none;
        font-weight: 600;
    }}

    QPushButton#primaryBtn:hover {{
        opacity: 0.9;
    }}

    QPushButton#sendIconBtn {{
        background-color: {p.accent};
        color: {p.accent_text};
        border: none;
        border-radius: 7px;
        font-size: 14px;
        font-weight: 700;
        min-width: 28px;
        max-width: 28px;
        min-height: 26px;
        max-height: 26px;
        padding: 0px;
    }}

    QPushButton#ghostBtn {{
        background-color: transparent;
        color: {p.muted};
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 4px 8px;
        font-size: 12px;
    }}

    QPushButton#ghostBtn:hover {{
        background-color: {p.surface_alt};
        color: {p.fg};
    }}

    QPushButton#modelBtn {{
        background-color: transparent;
        color: {p.fg};
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 4px 8px;
        font-size: 12px;
        font-weight: 600;
    }}

    QPushButton#modelBtn:hover {{
        background-color: {p.surface_alt};
        border-color: {p.border};
    }}

    QPushButton#iconToggleBtn, QPushButton#chromeIconBtn {{
        background-color: transparent;
        color: {p.muted};
        border: 1px solid transparent;
        border-radius: 6px;
        min-width: 28px;
        max-width: 28px;
        min-height: 26px;
        max-height: 26px;
        padding: 0px;
        font-size: 14px;
    }}

    QPushButton#iconToggleBtn:hover, QPushButton#chromeIconBtn:hover {{
        background-color: {p.surface_alt};
        color: {p.fg};
    }}

    QPushButton#chromeIconBtn[active="true"] {{
        background-color: {p.surface_alt};
        color: {p.fg};
        border-color: {p.border};
    }}

    QPushButton#sessionTabBtn {{
        background-color: {p.surface_alt};
        color: {p.fg};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 500;
        text-align: left;
    }}

    QPushButton#sessionTabBtn[active="true"] {{
        background-color: {p.surface_alt};
        color: {p.fg};
        border-color: {p.border_strong};
    }}

    QPushButton#sessionTabBtn[active="false"] {{
        background-color: transparent;
        color: {p.muted};
        border-color: transparent;
    }}

    QPushButton#tabCloseBtn {{
        background-color: transparent;
        color: {p.muted};
        border: none;
        border-radius: 4px;
        min-width: 18px;
        max-width: 18px;
        min-height: 18px;
        max-height: 18px;
        padding: 0px;
        font-size: 12px;
    }}

    QPushButton#tabCloseBtn:hover {{
        background-color: {p.border};
        color: {p.fg};
    }}

    QPushButton#sessionTabBtn:hover {{
        border-color: {p.border_strong};
    }}

    QPushButton#navBtn {{
        background-color: transparent;
        border: 1px solid transparent;
        text-align: left;
        padding: 8px 10px;
        border-radius: 7px;
        color: {p.fg};
        font-size: 12px;
    }}

    QPushButton#navBtn:hover {{
        background-color: {p.surface_alt};
    }}

    QPushButton#navBtn:checked {{
        background-color: {p.surface};
        border-color: {p.accent};
        color: {p.accent};
        font-weight: 600;
    }}

    QListWidget#sidebarList {{
        background-color: transparent;
        border: none;
        outline: none;
    }}

    QListWidget#sidebarList::item {{
        padding: 6px 8px;
        border-radius: 5px;
        color: {p.fg};
    }}

    QListWidget#sidebarList::item:hover {{
        background-color: {p.surface_alt};
    }}

    QListWidget#sidebarList::item:selected {{
        background-color: {p.surface};
        border: 1px solid {p.accent};
        color: {p.accent};
    }}

    QPushButton#quickActionRow {{
        background-color: {p.surface_alt};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 7px 10px;
        text-align: left;
        color: {p.fg};
        font-size: 12px;
    }}

    QPushButton#quickActionRow:hover {{
        border-color: {p.border_strong};
    }}

    QPushButton#reasoningBtn {{
        background-color: transparent;
        color: {p.muted};
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 6px 10px;
        font-size: 12px;
        font-weight: 500;
    }}

    QPushButton#reasoningBtn:hover {{
        background-color: {p.surface_alt};
        color: {p.fg};
    }}

    QPushButton#reasoningBtn[active="true"] {{
        background-color: {p.surface_alt};
        color: {p.fg};
        border-color: {p.border_strong};
    }}

    QTextEdit#transcript {{
        background-color: transparent;
        color: {p.fg};
        border: none;
        font-size: 13px;
        selection-background-color: {p.accent};
        selection-color: {p.accent_text};
    }}

    QTextEdit#promptInput {{
        background-color: transparent;
        color: {p.fg};
        border: none;
        font-size: 13px;
    }}

    QLineEdit#searchInput {{
        background-color: {p.bg};
        color: {p.fg};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 7px 10px;
    }}

    QLineEdit#searchInput:focus {{
        border-color: {p.border_strong};
    }}

    QProgressBar#ctxBar {{
        background-color: {p.surface_alt};
        border: none;
        border-radius: 3px;
        height: 5px;
    }}

    QProgressBar#ctxBar::chunk {{
        background-color: {p.accent};
        border-radius: 3px;
    }}

    QListWidget {{
        background-color: transparent;
        border: none;
        color: {p.fg};
        outline: 0;
    }}

    QListWidget::item {{
        padding: 6px 8px;
        border-radius: 6px;
    }}

    QListWidget::item:selected {{
        background-color: {p.surface_alt};
        color: {p.fg};
    }}

    QListWidget::item:hover {{
        background-color: {p.surface_alt};
    }}

    QMenu {{
        background-color: {p.surface};
        color: {p.fg};
        border: 1px solid {p.border_strong};
        border-radius: 9px;
        padding: 4px;
        min-width: 135px;
    }}

    QMenu::item {{
        padding: 6px 24px 6px 10px;
        border-radius: 5px;
        margin: 1px 0px;
    }}

    QMenu::item:selected {{
        background-color: {p.surface_alt};
        color: {p.fg};
    }}

    QMenu::separator {{
        height: 1px;
        background-color: {p.border};
        margin: 5px 8px;
    }}

    QMenu::right-arrow {{
        width: 10px;
        height: 10px;
        margin-right: 8px;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: {p.border_strong};
        border-radius: 3px;
        min-height: 24px;
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    /* Estados animados (OpenCode style) */
    QPushButton[busy="true"] {{
        background-color: {p.surface_alt};
        color: {p.muted};
        border: 1px solid {p.border};
    }}
    QPushButton[busy="true"]:hover {{
        border-color: {p.border};
    }}

    QLabel[thinking="true"] {{
        color: {p.accent};
        font-weight: 600;
    }}

    QFrame#card[busy="true"], QFrame#composer[busy="true"] {{
        border-color: {p.border_strong};
    }}

    QLabel#statusDot {{
        color: {p.success};
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel#statusDot[idle="true"] {{
        color: {p.muted};
    }}
    QLabel#statusDot[thinking="true"] {{
        color: {p.warning};
    }}
    QLabel#statusDot[error="true"] {{
        color: {p.error};
    }}
    """
