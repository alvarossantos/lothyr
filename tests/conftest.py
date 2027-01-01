"""Fixtures compartilhadas para testes da UI."""

from __future__ import annotations

from collections.abc import Generator

import pytest


@pytest.fixture
def qapp() -> Generator:
    """Cria uma QApplication para testes de UI em modo offscreen."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
