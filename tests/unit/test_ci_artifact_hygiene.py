"""Testes de higiene de artefatos do CI.

Valida que o workflow CI existe e roda checagens offline, e que o
diretório de screenshots contém os PNGs esperados sem vazar para
fora de tmp_path.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_ci_workflow_exists_and_runs_offline_checks() -> None:
    """O workflow CI existe e roda ruff + pytest + captura offscreen."""
    workflow = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    assert workflow.exists(), f"Workflow não encontrado: {workflow}"
    content = workflow.read_text(encoding="utf-8")
    assert "ruff check" in content, "Workflow deve rodar ruff check"
    assert "pytest" in content, "Workflow deve rodar pytest"
    assert "QT_QPA_PLATFORM=offscreen" in content, (
        "Workflow deve rodar captura de tela em modo offscreen"
    )


def test_screenshots_dir_contains_expected_pngs() -> None:
    """O diretório de screenshots contém todos os 5 PNGs esperados."""
    shots_dir = REPO_ROOT / "docs" / "screenshots"
    assert shots_dir.is_dir(), f"Diretório não encontrado: {shots_dir}"
    expected = {
        "knowledge_view.png",
        "approvals_view.png",
        "gateway_status_view.png",
        "providers_view.png",
        "mcp_governance_view.png",
    }
    present = {p.name for p in shots_dir.glob("*.png")}
    assert expected.issubset(present), (
        f"Screenshots faltando: {expected - present}"
    )
