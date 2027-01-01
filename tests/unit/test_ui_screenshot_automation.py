"""Teste de automação de UI: captura screenshots das 3 views da MainWindow.

Valida que o script de captura gera arquivos PNG válidos para KnowledgeView,
ApprovalsView e GatewayStatusView, em modo offscreen (sem display real).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_capture_ui_screenshots(tmp_path: Path) -> None:
    """Roda o script de captura e valida que 3 PNGs são gerados."""
    script = Path("scripts/capture_ui_screenshots.py")
    assert script.is_file(), f"Script não encontrado: {script}"

    # Apaga screenshots antigas para teste limpo
    out_dir = Path("docs/screenshots")
    if out_dir.exists():
        for png in out_dir.glob("*.png"):
            png.unlink()

    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"

    resultado = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(Path.cwd()),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    print(resultado.stdout)
    if resultado.stderr:
        print(resultado.stderr, file=sys.stderr)

    assert resultado.returncode == 0, f"Script falhou com código {resultado.returncode}"

    pngs = sorted(out_dir.glob("*.png"))
    assert len(pngs) == 5, f"Esperava 5 PNGs, encontrou {len(pngs)}: {[p.name for p in pngs]}"

    nomes_esperados = {
        "knowledge_view.png",
        "approvals_view.png",
        "gateway_status_view.png",
        "providers_view.png",
        "mcp_governance_view.png",
    }
    nomes_encontrados = {p.name for p in pngs}
    assert nomes_encontrados == nomes_esperados, f"Nomes inesperados: {nomes_encontrados}"

    # Valida que cada PNG tem tamanho não nulo
    for png in pngs:
        tamanho = png.stat().st_size
        assert tamanho > 1000, f"{png.name} muito pequeno ({tamanho} bytes), pode estar vazio"
