"""Unit tests for KnowledgeStore."""

from __future__ import annotations

from pathlib import Path

import pytest

from lothyr_ai.context.fts_index import FTSIndex
from lothyr_ai.context.knowledge_store import (
    KnowledgeStore,
    KnowledgeStoreError,
    NoteExistsError,
    NoteNotFoundError,
    NotePathError,
)


def test_list_notes_empty_or_missing_root(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path / "missing-vault")
    assert store.list_notes() == []


def test_write_and_read_note_extracts_heading(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    content = "# Architecture Decision\n\nKeep state out of Markdown.\n"

    written = store.write_note("adrs/0001-notes.md", content)
    assert written.path == "adrs/0001-notes.md"
    assert written.title == "Architecture Decision"
    assert written.content == content
    assert written.size_bytes == len(content.encode("utf-8"))

    read_back = store.read_note("adrs/0001-notes.md")
    assert read_back == written


def test_write_note_without_heading_uses_stem(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    doc = store.write_note("daily-log.md", "plain text only\n")
    assert doc.title == "daily-log"


def test_write_note_respects_overwrite_false(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    store.write_note("note.md", "# First\n")

    with pytest.raises(NoteExistsError):
        store.write_note("note.md", "# Second\n", overwrite=False)

    assert store.read_note("note.md").content == "# First\n"


def test_read_missing_note_raises(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    with pytest.raises(NoteNotFoundError):
        store.read_note("does-not-exist.md")


def test_list_notes_filters_subdir_and_non_markdown(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    store.write_note("root.md", "# Root\n")
    store.write_note("projects/lothyr.md", "# LOTHYR\n")
    store.write_note("projects/deep/runbook.md", "# Runbook\n")
    (tmp_path / "projects" / "ignored.txt").write_text("not markdown", encoding="utf-8")

    all_notes = [note.path for note in store.list_notes()]
    assert all_notes == [
        "projects/deep/runbook.md",
        "projects/lothyr.md",
        "root.md",
    ]

    sub_notes = [note.path for note in store.list_notes("projects")]
    assert sub_notes == [
        "projects/deep/runbook.md",
        "projects/lothyr.md",
    ]


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "   ",
        "/etc/passwd.md",
        "../escape.md",
        "sub/../../escape.md",
        "notes.txt",
        "bad\x00name.md",
    ],
)
def test_rejects_invalid_or_escaping_paths(tmp_path: Path, bad_path: str) -> None:
    store = KnowledgeStore(tmp_path)
    with pytest.raises(NotePathError):
        store.read_note(bad_path)
    with pytest.raises(NotePathError):
        store.write_note(bad_path, "# nope\n")


def test_rejects_symlink_escaping_root(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    outside = tmp_path / "secret.md"
    outside.write_text("# Secret\n", encoding="utf-8")
    (vault / "leak.md").symlink_to(outside)

    store = KnowledgeStore(vault)
    assert store.list_notes() == []
    with pytest.raises(NotePathError):
        store.read_note("leak.md")


def test_search_notes_case_insensitive_and_limited(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    store.write_note("a.md", "# Alpha\nLine with QUIET-MD integration\nanother quiet-md hit\n")
    store.write_note("b.md", "# Beta\nquiet-md fallback\n")

    hits = store.search_notes("quiet-md", limit=2)
    assert len(hits) == 2
    assert hits[0].path == "a.md"
    assert hits[0].line_number == 2
    assert hits[1].path == "a.md"
    assert hits[1].line_number == 3

    assert store.search_notes("   ") == []
    assert store.search_notes("quiet-md", limit=0) == []


def test_search_notes_without_fts_index_uses_textual_fallback(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    store.write_note("a.md", "# Alpha\nLine with QUIET-MD integration\n")

    hits = store.search_notes("quiet-md")
    assert len(hits) == 1
    assert hits[0].path == "a.md"
    assert hits[0].title == "Alpha"


def test_search_notes_with_fts_index_delegates_to_bm25(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    db_path = tmp_path / "cache" / "index.db"
    index = FTSIndex(db_path)
    store_with_index = KnowledgeStore(vault, fts_index=index)

    store_with_index.write_note("a.md", "# Alpha\nUnique token zebra.\n")
    store_with_index.write_note("b.md", "# Beta\nCommon token apple.\n")
    store_with_index.sync_index()

    hits = store_with_index.search_notes("zebra")
    assert len(hits) == 1
    assert hits[0].path == "a.md"

    hits = store_with_index.search_notes("apple")
    assert len(hits) == 1
    assert hits[0].path == "b.md"


def test_sync_index_and_search_fts_raise_without_index(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path)
    with pytest.raises(KnowledgeStoreError):
        store.sync_index()
    with pytest.raises(KnowledgeStoreError):
        store.search_fts("anything")
