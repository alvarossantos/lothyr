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
    fg: str
    muted: str
    accent: str
    accent_text: str
    success: str
    warning: str
    info: str
    error: str


DESKTOP_PALETTES: dict[str, DesktopPalette] = {
    "figma-dark": DesktopPalette(
        name="figma-dark",
        bg="#14131c",
        surface="#1a1924",
        surface_alt="#232130",
        border="#322f42",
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
    chosen = theme_name or load_saved_theme("figma-dark")
    if chosen == "shell":
        return DESKTOP_PALETTES["figma-dark"]
    return DESKTOP_PALETTES.get(chosen, DESKTOP_PALETTES["figma-dark"])


def build_stylesheet(p: DesktopPalette) -> str:
    """Generate the QSS stylesheet matching the Figma layout."""
    return f"""
    QMainWindow, QWidget#root {{
        background-color: {p.bg};
        color: {p.fg};
        font-family: "Inter", "Cantarell", "Noto Sans", sans-serif;
        font-size: 13px;
    }}

    QFrame#sidebar, QFrame#rightPanel {{
        background-color: {p.surface};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}

    QFrame#chatArea {{
        background-color: {p.bg};
    }}

    QFrame#card, QFrame#composer {{
        background-color: {p.surface};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}

    QFrame#chip {{
        background-color: {p.surface_alt};
        border: 1px solid {p.border};
        border-radius: 12px;
    }}

    QLabel {{
        color: {p.fg};
        background: transparent;
    }}

    QLabel#brandTitle {{
        color: {p.accent};
        font-size: 17px;
        font-weight: 700;
    }}

    QLabel#sectionTitle {{
        color: {p.muted};
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.6px;
        margin-top: 8px;
    }}

    QLabel#muted {{
        color: {p.muted};
        font-size: 12px;
    }}

    QLabel#chatTitle {{
        color: {p.fg};
        font-size: 16px;
        font-weight: 700;
    }}

    QPushButton {{
        background-color: {p.surface_alt};
        color: {p.fg};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 6px 12px;
    }}

    QPushButton:hover {{
        border-color: {p.accent};
    }}

    QPushButton#primaryBtn {{
        background-color: {p.accent};
        color: {p.accent_text};
        border: none;
        font-weight: 700;
    }}

    QPushButton#primaryBtn:hover {{
        opacity: 0.92;
    }}

    QPushButton#navBtn {{
        background-color: transparent;
        border: 1px solid transparent;
        text-align: left;
        padding: 6px 8px;
        border-radius: 7px;
    }}

    QPushButton#navBtn:hover {{
        background-color: {p.surface_alt};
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

    QComboBox {{
        background-color: {p.surface_alt};
        color: {p.fg};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 4px 10px;
    }}

    QProgressBar#ctxBar {{
        background-color: {p.surface_alt};
        border: none;
        border-radius: 3px;
        height: 6px;
        text-align: center;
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
        padding: 5px 8px;
        border-radius: 6px;
    }}

    QListWidget::item:selected {{
        background-color: {p.surface_alt};
        color: {p.fg};
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: {p.border};
        border-radius: 4px;
        min-height: 24px;
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
