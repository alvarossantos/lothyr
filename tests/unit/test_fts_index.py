"""Unit tests for FTSIndex."""

from __future__ import annotations

from pathlib import Path

from lothyr_ai.context.fts_index import FTSIndex, SyncStats
from lothyr_ai.context.knowledge_store import KnowledgeStore


def test_sync_tracks_added_unchanged_updated_and_removed(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    db_path = tmp_path / "cache" / "index.db"
    store = KnowledgeStore(vault)

    store.write_note("adrs/0001.md", "# First ADR\nUse SQLite FTS5 for search.\n")
    store.write_note("notes/todo.md", "# Todo\nIntegrate quiet-md bridge.\n")

    with FTSIndex(db_path) as index:
        assert index.sync(store) == SyncStats(added=2, updated=0, removed=0, unchanged=0)
        assert index.sync(store) == SyncStats(added=0, updated=0, removed=0, unchanged=2)

        store.write_note(
            "notes/todo.md",
            "# Todo\nIntegrate quiet-md bridge and verify tests.\n",
        )
        assert index.sync(store) == SyncStats(added=0, updated=1, removed=0, unchanged=1)

        (vault / "adrs" / "0001.md").unlink()
        assert index.sync(store) == SyncStats(added=0, updated=0, removed=1, unchanged=1)

        assert index.search("SQLite") == []
        hits = index.search("verify")
        assert len(hits) == 1
        assert hits[0].path == "notes/todo.md"
        assert hits[0].title == "Todo"


def test_search_is_read_only_over_vault_and_handles_special_chars(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    db_path = tmp_path / "index.db"
    store = KnowledgeStore(vault)
    original = "# Architecture\nKeep quiet-md optional and state in SQLite.\n"
    store.write_note("arch.md", original)

    with FTSIndex(db_path) as index:
        index.sync(store)

        hits = index.search('quiet-md "AND" OR (test)')
        assert hits == []

        prefix_hits = index.search("arch")
        assert len(prefix_hits) == 1
        assert prefix_hits[0].path == "arch.md"
        assert prefix_hits[0].title == "Architecture"

        assert index.search("   ") == []
        assert index.search("arch", limit=0) == []

    assert store.read_note("arch.md").content == original
