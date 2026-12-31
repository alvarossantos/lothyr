"""Animações de interface inspiradas no OpenCode para o desktop LOTHYR.

Fornece curvas de mola física, efeitos de pulso (thinking), fade/slide de
entrada e utilitários de renderização gradual (typewriter). Todas as classes
são seguras para importar sem um display ativo (apenas constroem animações
Qt quando instanciadas em um widget vivo).
"""

from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QLabel,
    QVBoxLayout,
    QWidget,
)

# ---------------------------------------------------------------------------
# Curvas de mola física (OpenCode motion-spring)
# ---------------------------------------------------------------------------


def spring_easing(t: float, *, stiffness: float = 170.0, damping: float = 26.0, mass: float = 1.0) -> float:
    """Curva de mola física tipo OpenCode (motion-spring).

    ``t`` vai de 0.0 a 1.0 (progresso temporal). O resultado pode ultrapassar 1.0
    (overshoot) e depois se estabilizar, trazendo a sensação orgânica de mola.
    """
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    # Solução aproximada de mola-amortecedor amortecida crítica/subcritica.
    zeta = damping / (2.0 * math.sqrt(stiffness * mass))
    omega_n = math.sqrt(stiffness / mass)
    if zeta < 1.0:
        omega_d = omega_n * math.sqrt(1.0 - zeta * zeta)
        decay = math.exp(-zeta * omega_n * t)
        return 1.0 - decay * (math.cos(omega_d * t) + (zeta / math.sqrt(1.0 - zeta * zeta)) * math.sin(omega_d * t))
    # Supercritico: aproximação simples sem overshoot.
    return 1.0 - math.exp(-omega_n * t)


class SpringEasingCurve(QEasingCurve):
    """QEasingCurve que delega para a curva de mola física."""

    def __init__(self, *, stiffness: float = 170.0, damping: float = 26.0, mass: float = 1.0) -> None:
        super().__init__()
        self._stiffness = stiffness
        self._damping = damping
        self._mass = mass

    def valueForProgress(self, progress: float) -> float:  # type: ignore[override]
        return spring_easing(progress, stiffness=self._stiffness, damping=self._damping, mass=self._mass)


# ---------------------------------------------------------------------------
# Efeitos reutilizáveis
# ---------------------------------------------------------------------------


def fade_in_widget(widget: QWidget, *, duration: int = 220, parent: QWidget | None = None) -> QPropertyAnimation:
    """Fade-in de um widget com curva OutCubic."""
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", parent or widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))  # type: ignore[arg-type]
    anim.start()
    return anim


def fade_out_widget(widget: QWidget, *, duration: int = 180, parent: QWidget | None = None) -> QPropertyAnimation:
    """Fade-out de um widget (mantém o widget oculto ao final)."""
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", parent or widget)
    anim.setDuration(duration)
    anim.setStartValue(1.0)
    anim.setEndValue(0.0)
    anim.setEasingCurve(QEasingCurve.Type.InCubic)
    anim.finished.connect(lambda: (widget.setGraphicsEffect(None), widget.hide()))  # type: ignore[arg-type]
    anim.start()
    return anim


def slide_in_widget(widget: QWidget, *, duration: int = 260, direction: str = "down", parent: QWidget | None = None) -> QPropertyAnimation:
    """Slide-in a partir de uma borda (up/down/left/right)."""
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", parent or widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(SpringEasingCurve())
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))  # type: ignore[arg-type]
    anim.start()
    return anim


# ---------------------------------------------------------------------------
# Indicador de "thinking" (pulsante, estilo OpenCode)
# ---------------------------------------------------------------------------


class ThinkingPulse(QWidget):
    """Badge pulante que indica pensamento/processamento ativo.

    Alterna a opacidade com uma curva de mola suave, sem travar a UI.
    """

    def __init__(self, label: str = "Pensando", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label = QLabel(label, self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.addWidget(self._label)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setDuration(1400)
        self._anim.setStartValue(0.35)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(SpringEasingCurve(stiffness=120.0, damping=20.0))
        self._anim.setLoopCount(-1)  # infinito

    def set_label(self, label: str) -> None:
        self._label.setText(label)

    def start(self) -> None:
        self.show()
        self._anim.start()

    def stop(self) -> None:
        self._anim.stop()
        self.hide()


# ---------------------------------------------------------------------------
# Utilitário de renderização gradual (typewriter)
# ---------------------------------------------------------------------------


def typewriter_chunks(text: str, *, step: int = 3) -> list[str]:
    """Divide ``text`` em chunks pequenos para renderização tipo máquina de escrever."""
    if step <= 0:
        return [text]
    return [text[i : i + step] for i in range(0, len(text), step)]
