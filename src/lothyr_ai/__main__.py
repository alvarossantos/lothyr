"""Command-line entry point for Lothyr AI."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from lothyr_ai.config import AppSettings, load_settings
from lothyr_ai.context.knowledge_store import KnowledgeStoreError
from lothyr_ai.context.runtime import open_knowledge_runtime, search_with_optional_quiet
from lothyr_ai.core.agent import AgentId
from lothyr_ai.core.errors import AgentError
from lothyr_ai.orchestration.agent_session import open_agent_session
from lothyr_ai.orchestration.context_service import (
    DEFAULT_MAX_CONTEXT_CHARS,
    DEFAULT_MAX_SOURCES,
)
from lothyr_ai.ui.terminal import run_terminal_chat, run_terminal_chat_async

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
    search_cmd.add_argument(
        "--via-quiet",
        action="store_true",
        default=False,
        help="executar busca via QuietBridge (opt-in; fallback para índice local)",
    )
    search_cmd.add_argument(
        "--strict-quiet",
        action="store_true",
        default=False,
        help="com --via-quiet, propaga erro se o quiet não estiver disponível",
    )

    sync_cmd = notes_sub.add_parser("sync", help="incrementally sync the FTS5 index")
    sync_cmd.add_argument("--subdir", default="", help="limit sync to a relative subdirectory")


def _add_chat_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    chat = subparsers.add_parser("chat", help="start the interactive terminal interface")
    chat.add_argument("--vault", default=None, help="override Markdown vault directory")
    chat.add_argument("--index", default=None, help="override SQLite FTS5 index path")
    chat.add_argument(
        "--max-sources",
        type=int,
        default=DEFAULT_MAX_SOURCES,
        help="maximum number of knowledge notes injected per prompt",
    )
    chat.add_argument(
        "--max-chars",
        type=int,
        default=DEFAULT_MAX_CONTEXT_CHARS,
        help="maximum character budget for injected context",
    )
    chat.add_argument(
        "--agent",
        choices=("codex",),
        default=None,
        help="connect an agent adapter instead of running in local-preview mode",
    )
    chat.add_argument(
        "--theme",
        choices=("shell", "figma-dark", "tokyo-night", "catppuccin-mocha", "nord"),
        default=None,
        help="TUI theme (saved as preference for future runs)",
    )
    chat.add_argument(
        "--plain",
        action="store_true",
        help="use the plain sequential terminal UI instead of the Textual TUI",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lothyr", description="Lothyr AI command-line interface")
    parser.add_argument("--version", action="version", version=f"lothyr-ai {VERSION}")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("run", help="initialize the application")
    subparsers.add_parser("gui", help="start the desktop application")
    _add_notes_parser(subparsers)
    _add_chat_parser(subparsers)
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
                if options.via_quiet:
                    result = search_with_optional_quiet(
                        query=options.query,
                        local_search=lambda q: [
                            hit.path for hit in runtime.store.search_fts(q, limit=options.limit)
                        ],
                        bridge=runtime.quiet,
                        prefer_quiet=True,
                        strict_quiet=options.strict_quiet,
                    )
                    for item in result.items:
                        print(item)
                    if result.warning:
                        print(f"[aviso: {result.warning}]", file=sys.stderr)
                    return 0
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


async def _run_chat_with_agent(
    runtime: object,
    options: argparse.Namespace,
) -> int:
    agent_id = AgentId(options.agent)
    async with open_agent_session(agent_id) as connected:
        if options.plain:
            return await run_terminal_chat_async(
                runtime,  # type: ignore[arg-type]
                max_sources=options.max_sources,
                max_context_chars=options.max_chars,
                adapter=connected.adapter,
                session_id=connected.session_id,
            )

        from lothyr_ai.orchestration.context_service import ContextOrchestrator
        from lothyr_ai.ui.tui import LothyrTUI, save_theme

        if options.theme is not None:
            save_theme(options.theme)
        orch = ContextOrchestrator(
            runtime.store,  # type: ignore[attr-defined]
            max_sources=options.max_sources,
            max_context_chars=options.max_chars,
        )
        app = LothyrTUI(
            runtime,  # type: ignore[arg-type]
            orch,
            adapter=connected.adapter,
            session_id=connected.session_id,
            agent_label=options.agent,
            theme_name=options.theme,
        )
        await app.run_async()
        return 0


def _run_chat(options: argparse.Namespace) -> int:
    try:
        with open_knowledge_runtime(
            vault_path=options.vault,
            index_path=options.index,
        ) as runtime:
            if options.agent is None:
                if options.plain:
                    return run_terminal_chat(
                        runtime,
                        max_sources=options.max_sources,
                        max_context_chars=options.max_chars,
                    )

                from lothyr_ai.orchestration.context_service import ContextOrchestrator
                from lothyr_ai.ui.tui import LothyrTUI, save_theme

                if options.theme is not None:
                    save_theme(options.theme)
                orch = ContextOrchestrator(
                    runtime.store,
                    max_sources=options.max_sources,
                    max_context_chars=options.max_chars,
                )
                app = LothyrTUI(
                    runtime,
                    orch,
                    theme_name=options.theme,
                )
                app.run()
                return 0
            try:
                return asyncio.run(_run_chat_with_agent(runtime, options))
            except KeyboardInterrupt:
                print("\nEncerrando LOTHYR terminal.")
                return 0
    except (KnowledgeStoreError, AgentError, ValueError, RuntimeError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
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
    from lothyr_ai.ui.desktop.main_window import LothyrMainWindow

    window = LothyrMainWindow()
    window.show()
    return int(QApplication.instance().exec())


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = list(argv) if argv is not None else None
    if args == [] or (args is None and not sys.argv[1:]):
        args = ["chat"]

    options = parser.parse_args(args)
    if options.command == "run":
        config = load_config()
        initialize_application(config)
    elif options.command == "gui":
        return _run_gui()
    elif options.command == "notes":
        return _run_notes(options)
    elif options.command == "chat":
        return _run_chat(options)
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
