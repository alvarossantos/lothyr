"""XDG-aware wiring for KnowledgeStore, FTSIndex, and optional QuietBridge."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Self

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
