"""Local Markdown knowledge store with safe filesystem access."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from lothyr_ai.context.fts_index import FTSIndex

MARKDOWN_SUFFIX = ".md"


class KnowledgeStoreError(Exception):
    """Base error raised by KnowledgeStore operations."""


class NotePathError(KnowledgeStoreError):
    """Raised when a note path is invalid or escapes the store root."""


class NoteNotFoundError(KnowledgeStoreError):
    """Raised when a requested note does not exist."""


class NoteExistsError(KnowledgeStoreError):
    """Raised when creating a note that already exists with overwrite=False."""


@dataclass(frozen=True, slots=True)
class NoteSummary:
    """Lightweight metadata for a Markdown note."""

    path: str
    title: str
    size_bytes: int
    mtime_ns: int


@dataclass(frozen=True, slots=True)
class NoteDocument:
    """Full content and metadata for a Markdown note."""

    path: str
    title: str
    content: str
    size_bytes: int
    mtime_ns: int


@dataclass(frozen=True, slots=True)
class SearchHit:
    """A single line-level search match inside a Markdown note."""

    path: str
    title: str
    line_number: int
    snippet: str


def _extract_title(content: str, fallback: str) -> str:
    """Return the first H1 Markdown heading or the fallback stem."""
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            heading = stripped[2:].strip()
            if heading:
                return heading
    return fallback


class KnowledgeStore:
    """Read, list, write, and search Markdown notes inside a root directory."""

    def __init__(
        self,
        root: Path | str,
        *,
        fts_index: FTSIndex | None = None,
    ) -> None:
        self._root = Path(root).expanduser().resolve()
        self._fts_index = fts_index

    @property
    def root(self) -> Path:
        """Return the resolved root directory of the store."""
        return self._root

    def _ensure_within_root(self, candidate: Path, original: str) -> Path:
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self._root)
        except ValueError as exc:
            raise NotePathError(f"Path escapes knowledge store root: {original!r}") from exc
        return resolved

    def _resolve_subdir(self, subdir: str) -> Path:
        if not subdir:
            return self._root
        if "\x00" in subdir:
            raise NotePathError("Subdirectory contains null byte")
        rel = Path(subdir)
        if rel.is_absolute():
            raise NotePathError(f"Subdirectory must be relative: {subdir!r}")
        return self._ensure_within_root(self._root / rel, subdir)

    def _resolve_note_path(self, rel_path: str) -> Path:
        if not rel_path or not rel_path.strip():
            raise NotePathError("Note path must not be empty")
        if "\x00" in rel_path:
            raise NotePathError("Note path contains null byte")
        rel = Path(rel_path)
        if rel.is_absolute():
            raise NotePathError(f"Note path must be relative: {rel_path!r}")
        if rel.suffix.lower() != MARKDOWN_SUFFIX:
            raise NotePathError(f"Only {MARKDOWN_SUFFIX} notes are supported: {rel_path!r}")
        return self._ensure_within_root(self._root / rel, rel_path)

    def _rel_posix(self, path: Path) -> str:
        return path.relative_to(self._root).as_posix()

    def list_notes(self, subdir: str = "") -> list[NoteSummary]:
        """List Markdown notes sorted by relative POSIX path."""
        base = self._resolve_subdir(subdir)
        if not base.exists():
            return []
        if not base.is_dir():
            raise NotePathError(f"Subdirectory is not a directory: {subdir!r}")

        summaries: list[NoteSummary] = []
        for candidate in sorted(base.rglob(f"*{MARKDOWN_SUFFIX}")):
            if candidate.is_dir():
                continue
            try:
                resolved = self._ensure_within_root(candidate, candidate.as_posix())
            except NotePathError:
                continue
            if not resolved.is_file():
                continue
            stat = resolved.stat()
            content = resolved.read_text(encoding="utf-8")
            summaries.append(
                NoteSummary(
                    path=self._rel_posix(resolved),
                    title=_extract_title(content, resolved.stem),
                    size_bytes=stat.st_size,
                    mtime_ns=stat.st_mtime_ns,
                )
            )
        summaries.sort(key=lambda item: item.path)
        return summaries

    def read_note(self, rel_path: str) -> NoteDocument:
        """Read a single Markdown note by relative path."""
        target = self._resolve_note_path(rel_path)
        if not target.is_file():
            raise NoteNotFoundError(f"Note not found: {rel_path!r}")
        content = target.read_text(encoding="utf-8")
        stat = target.stat()
        return NoteDocument(
            path=self._rel_posix(target),
            title=_extract_title(content, target.stem),
            content=content,
            size_bytes=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
        )

    def write_note(
        self,
        rel_path: str,
        content: str,
        *,
        overwrite: bool = True,
    ) -> NoteDocument:
        """Write a Markdown note atomically inside the store root."""
        target = self._resolve_note_path(rel_path)
        if target.exists() and not overwrite:
            raise NoteExistsError(f"Note already exists: {rel_path!r}")

        target.parent.mkdir(parents=True, exist_ok=True)
        # Re-verify after ensuring parent directories exist.
        target = self._ensure_within_root(target, rel_path)

        fd, tmp_name = tempfile.mkstemp(
            dir=target.parent,
            prefix=".lothyr-note-",
            suffix=".tmp",
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        stat = target.stat()
        return NoteDocument(
            path=self._rel_posix(target),
            title=_extract_title(content, target.stem),
            content=content,
            size_bytes=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
        )

    def sync_index(self, subdir: str = "") -> object:
        """Sincroniza o índice FTS5 incremental com o conteúdo atual do vault."""
        if self._fts_index is None:
            raise KnowledgeStoreError(
                "FTSIndex não configurado para este KnowledgeStore"
            )
        return self._fts_index.sync(self, subdir=subdir)

    def search_fts(self, query: str, *, limit: int = 20) -> list:
        """Busca notas usando o índice FTS5 (BM25), se configurado."""
        if self._fts_index is None:
            raise KnowledgeStoreError(
                "FTSIndex não configurado para este KnowledgeStore"
            )
        return self._fts_index.search(query, limit=limit)

    def search_notes(self, query: str, *, limit: int = 20) -> list[SearchHit]:
        """Perform a case-insensitive substring search over notes.

        Delegates to the FTS5 index when one is configured; otherwise falls back
        to the original line-level textual search.
        """
        needle = query.strip().casefold()
        if not needle or limit <= 0:
            return []
        if self._fts_index is not None:
            hits = self._fts_index.search(query, limit=limit)
            return [
                SearchHit(
                    path=hit.path,
                    title=hit.title,
                    line_number=1,
                    snippet=hit.snippet,
                )
                for hit in hits
            ]
        hits: list[SearchHit] = []
        for summary in self.list_notes():
            doc = self.read_note(summary.path)
            for line_number, line in enumerate(doc.content.splitlines(), start=1):
                if needle in line.casefold():
                    hits.append(
                        SearchHit(
                            path=doc.path,
                            title=doc.title,
                            line_number=line_number,
                            snippet=line.strip(),
                        )
                    )
                    if len(hits) >= limit:
                        return hits
        return hits
