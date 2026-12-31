"""Desktop GUI package (PySide6) for LOTHYR."""

from lothyr_ai.ui.desktop.animations import (
    SpringEasingCurve,
    ThinkingPulse,
    fade_in_widget,
    fade_out_widget,
    slide_in_widget,
    spring_easing,
    typewriter_chunks,
)
from lothyr_ai.ui.desktop.main_window import LothyrMainWindow, run_desktop_app

__all__ = [
    "LothyrMainWindow",
    "SpringEasingCurve",
    "ThinkingPulse",
    "fade_in_widget",
    "fade_out_widget",
    "run_desktop_app",
    "slide_in_widget",
    "spring_easing",
    "typewriter_chunks",
]
