#!/usr/bin/env python3
"""Script de automação para capturar screenshots das 3 views da MainWindow.

Executa a interface Qt em modo offscreen (sem display gráfico real), navega
por KnowledgeView, ApprovalsView e GatewayStatusView, e salva um PNG de cada
tela em docs/screenshots/.

Uso:
    QT_QPA_PLATFORM=offscreen python scripts/capture_ui_screenshots.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Força o backend offscreen ANTES de importar qualquer módulo Qt, para que
# o script rode em servidores sem display gráfico (CI, SSH, etc.).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from lothyr_ai.ui.desktop.main_window import LothyrMainWindow


def main() -> int:
    # Garante que há exatamente uma QApplication (mantida viva durante a captura)
    _ = QApplication.instance() or QApplication(sys.argv)

    # Diretório de saída para as capturas
    out_dir = Path("docs/screenshots")
    out_dir.mkdir(parents=True, exist_ok=True)

    # Instancia a MainWindow com vault isolado em tmp_path (sem tocar no HOME)
    import tempfile

    vault_dir = Path(tempfile.mkdtemp(prefix="lothyr-screenshots-")) / "vault"
    win = LothyrMainWindow(vault_dir=vault_dir)

    capturas: list[tuple[str, str]] = []

    def capturar(nome: str) -> None:
        pixmap = win.grab()
        caminho = out_dir / f"{nome}.png"
        pixmap.save(str(caminho), "PNG")
        capturas.append((nome, str(caminho)))
        print(f"[ok] {caminho} ({pixmap.width()}x{pixmap.height()})")

    # 1. KnowledgeView
    win._show_knowledge_view()
    win._knowledge_view.refresh()
    capturar("knowledge_view")

    # 2. ApprovalsView
    win._show_approvals_view()
    win._approvals_view.refresh()
    capturar("approvals_view")

    # 3. GatewayStatusView
    win._show_gateway_view()
    win._gateway_status_view.refresh()
    capturar("gateway_status_view")

    # 4. ProvidersView
    win._show_providers_view()
    win._providers_view.refresh()
    capturar("providers_view")

    # 5. McpGovernanceView
    win._show_mcp_governance_view()
    win._mcp_governance_view.refresh()
    capturar("mcp_governance_view")

    print(f"\n{capturas.__len__()} captura(ões) salvas em {out_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
