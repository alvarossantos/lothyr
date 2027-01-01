"""Testes de empacotamento e distribuição.

Valida que o pacote lothyr-ai está configurado corretamente no
pyproject.toml para a release v1.0.0, sem depender de instalação via pip.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_pyproject_has_expected_version() -> None:
    """A versão declarada no pyproject.toml é 1.0.0."""
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == "1.0.0"


def test_pyproject_has_required_dependencies() -> None:
    """PySide6 está declarada como dependência obrigatória."""
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = pyproject["project"]["dependencies"]
    assert any("PySide6" in dep for dep in deps)


def test_pyproject_has_entry_point() -> None:
    """O entry point console 'lothyr' está declarado."""
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    scripts = pyproject["project"]["scripts"]
    assert scripts["lothyr"] == "lothyr_ai.__main__:main"


def test_pyproject_has_license_and_classifiers() -> None:
    """Metadados de licença e classificadores estão presentes."""
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["license"]["text"] == "MIT"
    classifiers = pyproject["project"]["classifiers"]
    assert "License :: OSI Approved :: MIT License" in classifiers
    assert "Programming Language :: Python :: 3.11" in classifiers


def test_package_is_importable() -> None:
    """O pacote lothyr_ai pode ser importado sem erros."""
    import lothyr_ai  # noqa: F401
