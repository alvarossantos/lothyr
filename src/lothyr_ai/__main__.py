"""Command-line entry point for Lothyr AI."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from lothyr_ai.config import AppSettings, load_settings

VERSION = "0.1.0"


@dataclass(frozen=True)
class AppConfig:
    """Configuração da aplicação carregada do XDG."""

    app_name: str = "lothyr-ai"
    version: str = VERSION


def load_config() -> AppSettings:
    """Carrega a configuração do XDG para inicialização da CLI.

    Retorna configurações padrão se o arquivo não existir ou for inválido.
    Nunca levanta exceção por arquivo ausente ou malformado.
    """
    result = load_settings()
    return result.settings


def initialize_application(config: AppSettings) -> None:
    """Inicializa a aplicação com as configurações carregadas.

    Por enquanto, apenas carrega e valida. Nenhum agente é iniciado,
    nenhuma autenticação é realizada e nenhuma comunicação de rede ocorre.
    """
    _ = config


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lothyr", description="Lothyr AI command-line interface")
    parser.add_argument("--version", action="version", version=f"lothyr-ai {VERSION}")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("run", help="initialize the application")
    subparsers.add_parser("gui", help="start the desktop application")
    return parser


def _run_gui() -> int:
    """Inicia a interface desktop. PySide6 e importado sob demanda."""
    try:
        from PySide6.QtWidgets import QApplication  # type: ignore[import-not-found]
    except ImportError:
        print(
            "A interface desktop requer PySide6. "
            "Instale com: pip install PySide6",
            file=sys.stderr,
        )
        return 1

    _ = QApplication.instance() or QApplication([])
    # TODO: implementar janela principal na fase de interface
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = list(argv) if argv is not None else None
    if args == [] or (args is None and not sys.argv[1:]):
        parser.print_help()
        return 0

    options = parser.parse_args(args)
    if options.command == "run":
        config = load_config()
        initialize_application(config)
    elif options.command == "gui":
        return _run_gui()
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
