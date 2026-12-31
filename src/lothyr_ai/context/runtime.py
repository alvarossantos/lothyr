"""XDG-aware wiring for KnowledgeStore, FTSIndex, and optional QuietBridge."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

from lothyr_ai.config import XDGDirs, resolve_xdg_dirs
from lothyr_ai.context.fts_index import FTSIndex
from lothyr_ai.context.knowledge_store import KnowledgeStore
from lothyr_ai.context.quiet_bridge import QuietBridge

DEFAULT_INDEX_FILENAME = "index.db"
DEFAULT_VAULT_DIRNAME = "vault"


def default_vault_path(xdg: XDGDirs | None = None) -> Path:
    """Return the default Markdown vault directory under XDG data."""
    dirs = xdg or resolve_xdg_dirs()
    return dirs.data / DEFAULT_VAULT_DIRNAME


def default_index_path(xdg: XDGDirs | None = None) -> Path:
    """Return the default SQLite FTS5 index path under XDG cache."""
    dirs = xdg or resolve_xdg_dirs()
    return dirs.cache / DEFAULT_INDEX_FILENAME


@dataclass(slots=True)
class KnowledgeRuntime:
    """Lifecycle wrapper combining store, FTS5 index, and optional QuietBridge."""

    store: KnowledgeStore
    index: FTSIndex
    quiet: QuietBridge

    @property
    def quiet_available(self) -> bool:
        """Return True when the optional quiet CLI executable is available."""
        return self.quiet.is_available

    def close(self) -> None:
        """Close underlying index resources."""
        self.index.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()


def open_knowledge_runtime(
    *,
    vault_path: Path | str | None = None,
    index_path: Path | str | None = None,
    xdg: XDGDirs | None = None,
    quiet_bridge: QuietBridge | None = None,
) -> KnowledgeRuntime:
    """Create a KnowledgeRuntime backed by XDG paths unless overridden."""
    dirs = xdg or resolve_xdg_dirs()
    resolved_vault = Path(vault_path).expanduser() if vault_path else default_vault_path(dirs)
    resolved_index = Path(index_path).expanduser() if index_path else default_index_path(dirs)
    index = FTSIndex(resolved_index)
    store = KnowledgeStore(resolved_vault, fts_index=index)
    quiet = quiet_bridge or QuietBridge()
    return KnowledgeRuntime(store=store, index=index, quiet=quiet)


SourceKind = Literal["quiet", "local"]


@dataclass(frozen=True, slots=True)
class NotesQueryResult:
    """Resultado padronizado de busca de notas com fallback explícito."""

    source: SourceKind
    fallback_used: bool
    items: list[str]
    warning: str | None = None


def search_with_optional_quiet(
    *,
    query: str,
    local_search: Callable[[str], list[str]],
    bridge: QuietBridge,
    prefer_quiet: bool = False,
    strict_quiet: bool = False,
) -> NotesQueryResult:
    """Busca notas priorizando o QuietBridge quando solicitado.

    Quando ``prefer_quiet`` é falso, executa apenas a busca local (índice FTS5).
    Quando verdadeiro, tenta via ``bridge.run("search", ...)``; em caso de
    ``QuietUnavailableError`` ou falha de execução, cai para a busca local com
    ``fallback_used=True``, a menos que ``strict_quiet`` seja verdadeiro (que
    propaga o erro sem fallback silencioso).

    A saída do ``quiet`` continua passando por ``sanitize_output`` dentro do
    próprio bridge, nunca vazando tokens/chaves cruas.
    """
    from lothyr_ai.context.quiet_bridge import (
        QuietCommandError,
        QuietUnavailableError,
        sanitize_output,
    )

    if not prefer_quiet:
        return NotesQueryResult(
            source="local",
            fallback_used=False,
            items=list(local_search(query)),
        )

    try:
        result = bridge.run("search", (query,), check=True)
    except (QuietUnavailableError, QuietCommandError) as exc:
        if strict_quiet:
            raise
        return NotesQueryResult(
            source="local",
            fallback_used=True,
            items=list(local_search(query)),
            warning=f"quiet indisponível, usando índice local: {exc}",
        )

    lines = [
        line for line in sanitize_output(result.stdout or "").splitlines() if line.strip()
    ]
    return NotesQueryResult(
        source="quiet",
        fallback_used=False,
        items=lines,
    )
