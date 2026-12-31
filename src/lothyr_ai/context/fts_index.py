"""Incremental local SQLite FTS5 index for Markdown knowledge stores."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from lothyr_ai.context.knowledge_store import KnowledgeStore

_TOKEN_RE = re.compile(r"\w+", flags=re.UNICODE)


@dataclass(frozen=True, slots=True)
class SyncStats:
    """Summary of an incremental index sync."""

    added: int
    updated: int
    removed: int
    unchanged: int


@dataclass(frozen=True, slots=True)
class FTSSearchHit:
    """A ranked search match returned by the FTS5 index."""

    path: str
    title: str
    snippet: str
    score: float


def _build_fts_query(raw_query: str) -> str:
    """Convert arbitrary user text into a safe FTS5 prefix query."""
    tokens = _TOKEN_RE.findall(raw_query.strip())
    if not tokens:
        return ""
    return " ".join(f'"{token}"*' for token in tokens)


class FTSIndex:
    """SQLite FTS5 index kept separately from the Markdown notes directory."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path).expanduser()
        if str(self._db_path) != ":memory:":
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    @property
    def db_path(self) -> Path:
        """Return the configured SQLite database path."""
        return self._db_path

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS note_meta (
                    path TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    mtime_ns INTEGER NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS note_fts USING fts5(
                    path UNINDEXED,
                    title,
                    content,
                    tokenize = 'unicode61'
                )
                """
            )

    def sync(self, store: KnowledgeStore, subdir: str = "") -> SyncStats:
        """Incrementally index Markdown notes from the given KnowledgeStore."""
        summaries = store.list_notes(subdir=subdir)
        current_by_path = {item.path: item for item in summaries}

        existing_rows = self._conn.execute(
            "SELECT path, size_bytes, mtime_ns FROM note_meta"
        ).fetchall()
        existing_meta = {
            row["path"]: (row["size_bytes"], row["mtime_ns"]) for row in existing_rows
        }

        added = 0
        updated = 0
        removed = 0
        unchanged = 0

        with self._conn:
            for path in set(existing_meta) - set(current_by_path):
                self._conn.execute("DELETE FROM note_meta WHERE path = ?", (path,))
                self._conn.execute("DELETE FROM note_fts WHERE path = ?", (path,))
                removed += 1

            for path, summary in current_by_path.items():
                prev = existing_meta.get(path)
                if prev is not None and prev == (summary.size_bytes, summary.mtime_ns):
                    unchanged += 1
                    continue

                doc = store.read_note(path)
                if prev is None:
                    added += 1
                else:
                    self._conn.execute("DELETE FROM note_fts WHERE path = ?", (path,))
                    updated += 1

                self._conn.execute(
                    """
                    INSERT INTO note_meta (path, title, size_bytes, mtime_ns)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(path) DO UPDATE SET
                        title = excluded.title,
                        size_bytes = excluded.size_bytes,
                        mtime_ns = excluded.mtime_ns
                    """,
                    (doc.path, doc.title, doc.size_bytes, doc.mtime_ns),
                )
                self._conn.execute(
                    "INSERT INTO note_fts (path, title, content) VALUES (?, ?, ?)",
                    (doc.path, doc.title, doc.content),
                )

        return SyncStats(
            added=added,
            updated=updated,
            removed=removed,
            unchanged=unchanged,
        )

    def search(self, query: str, *, limit: int = 20) -> list[FTSSearchHit]:
        """Search indexed notes using FTS5 BM25 ranking."""
        if limit <= 0:
            return []
        fts_query = _build_fts_query(query)
        if not fts_query:
            return []

        rows = self._conn.execute(
            """
            SELECT
                path,
                title,
                snippet(note_fts, 2, '[', ']', '...', 12) AS snippet,
                bm25(note_fts) AS score
            FROM note_fts
            WHERE note_fts MATCH ?
            ORDER BY score, path
            LIMIT ?
            """,
            (fts_query, limit),
        ).fetchall()

        return [
            FTSSearchHit(
                path=row["path"],
                title=row["title"],
                snippet=row["snippet"],
                score=float(row["score"]),
            )
            for row in rows
        ]

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()
