"""Command-line entry point for Lothyr AI."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from lothyr_ai.config import AppSettings, load_settings
from lothyr_ai.context.knowledge_store import KnowledgeStoreError
from lothyr_ai.context.runtime import open_knowledge_runtime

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


def _add_notes_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    notes = subparsers.add_parser("notes", help="manage local Markdown knowledge notes")
    notes.add_argument("--vault", default=None, help="override Markdown vault directory")
    notes.add_argument("--index", default=None, help="override SQLite FTS5 index path")
    notes_sub = notes.add_subparsers(dest="notes_command", required=True)

    notes_sub.add_parser("status", help="show vault, index, and quiet-md availability")

    ls_cmd = notes_sub.add_parser("list", help="list Markdown notes")
    ls_cmd.add_argument("--subdir", default="", help="limit listing to a relative subdirectory")

    read_cmd = notes_sub.add_parser("read", help="read a Markdown note")
    read_cmd.add_argument("path", help="relative path to the .md note")

    write_cmd = notes_sub.add_parser("write", help="write a Markdown note")
    write_cmd.add_argument("path", help="relative path to the .md note")
    write_cmd.add_argument("--content", default=None, help="note content (defaults to stdin)")
    write_cmd.add_argument(
        "--no-overwrite",
        action="store_true",
        help="fail if the note already exists",
    )

    search_cmd = notes_sub.add_parser("search", help="search Markdown notes")
    search_cmd.add_argument("query", help="search query")
    search_cmd.add_argument("--limit", type=int, default=20, help="maximum number of hits")

    sync_cmd = notes_sub.add_parser("sync", help="incrementally sync the FTS5 index")
    sync_cmd.add_argument("--subdir", default="", help="limit sync to a relative subdirectory")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lothyr", description="Lothyr AI command-line interface")
    parser.add_argument("--version", action="version", version=f"lothyr-ai {VERSION}")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("run", help="initialize the application")
    subparsers.add_parser("gui", help="start the desktop application")
    _add_notes_parser(subparsers)
    return parser


def _run_notes(options: argparse.Namespace) -> int:
    try:
        with open_knowledge_runtime(
            vault_path=options.vault,
            index_path=options.index,
        ) as runtime:
            cmd = options.notes_command
            if cmd == "status":
                quiet_state = "available" if runtime.quiet_available else "unavailable"
                print(f"vault: {runtime.store.root}")
                print(f"index: {runtime.index.db_path}")
                print(f"quiet: {quiet_state}")
                return 0

            if cmd == "list":
                for summary in runtime.store.list_notes(subdir=options.subdir):
                    print(f"{summary.path}\t{summary.title}")
                return 0

            if cmd == "read":
                doc = runtime.store.read_note(options.path)
                sys.stdout.write(doc.content)
                return 0

            if cmd == "write":
                content = options.content if options.content is not None else sys.stdin.read()
                doc = runtime.store.write_note(
                    options.path,
                    content,
                    overwrite=not options.no_overwrite,
                )
                runtime.store.sync_index()
                print(doc.path)
                return 0

            if cmd == "search":
                runtime.store.sync_index()
                hits = runtime.store.search_fts(options.query, limit=options.limit)
                for hit in hits:
                    print(f"{hit.path}\t{hit.title}\t{hit.snippet}")
                return 0

            if cmd == "sync":
                stats = runtime.store.sync_index(subdir=options.subdir)
                print(
                    f"added={stats.added} updated={stats.updated} "
                    f"removed={stats.removed} unchanged={stats.unchanged}"
                )
                return 0
    except KnowledgeStoreError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    return 1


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
    elif options.command == "notes":
        return _run_notes(options)
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
