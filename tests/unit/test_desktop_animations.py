"""Testes de lógica pura para o módulo de animações do desktop (sem display)."""

from lothyr_ai.ui.desktop.animations import SpringEasingCurve, spring_easing, typewriter_chunks


def test_spring_easing_bounds() -> None:
    """A curva de mola começa em 0 e termina em 1."""
    assert spring_easing(0.0) == 0.0
    assert spring_easing(1.0) == 1.0


def test_spring_easing_monotonicish() -> None:
    """Valores intermediários devem ser razoáveis (entre 0 e ~1.2 com overshoot)."""
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        val = spring_easing(t)
        assert 0.0 <= val <= 1.3, f"spring_easing({t}) = {val}"


def test_spring_easing_curve() -> None:
    """QEasingCurve delega para a função de mola."""
    curve = SpringEasingCurve()
    assert curve.valueForProgress(0.0) == 0.0
    assert curve.valueForProgress(1.0) == 1.0


def test_typewriter_chunks() -> None:
    """typewriter_chunks divide o texto em pedaços de tamanho ``step``."""
    assert typewriter_chunks("abcdef", step=2) == ["ab", "cd", "ef"]
    assert typewriter_chunks("abcde", step=2) == ["ab", "cd", "e"]
    assert typewriter_chunks("", step=3) == []
    assert typewriter_chunks("oi", step=10) == ["oi"]


def test_typewriter_chunks_step_one() -> None:
    """Com step=1 cada caractere vira um chunk."""
    assert typewriter_chunks("abc", step=1) == ["a", "b", "c"]
