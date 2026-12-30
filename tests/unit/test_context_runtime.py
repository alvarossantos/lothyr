"""Unit tests for XDG knowledge runtime wiring and CLI notes commands."""

from __future__ import annotations

from pathlib import Path

import pytest

from lothyr_ai.__main__ import main
from lothyr_ai.config import XDGDirs
from lothyr_ai.context.runtime import (
    default_index_path,
    default_vault_path,
    open_knowledge_runtime,
)


def test_open_knowledge_runtime_uses_xdg_defaults(tmp_path: Path) -> None:
    xdg = XDGDirs(
        config=tmp_path / "config",
        data=tmp_path / "data",
        cache=tmp_path / "cache",
    )
    with open_knowledge_runtime(xdg=xdg) as runtime:
        assert runtime.store.root == default_vault_path(xdg).resolve()
        assert runtime.index.db_path == default_index_path(xdg)
        assert runtime.index.db_path.is_file()


def test_cli_notes_status_reports_paths_and_quiet_availability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vault = tmp_path / "vault"
    index = tmp_path / "cache" / "index.db"
    monkeypatch.setattr("shutil.which", lambda name: None)

    rc = main(["notes", "--vault", str(vault), "--index", str(index), "status"])
    assert rc == 0
    out = capsys.readouterr().out
    assert f"vault: {vault.resolve()}" in out
    assert f"index: {index}" in out
    assert "quiet: unavailable" in out


def test_cli_notes_write_list_read_search_sync(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vault = tmp_path / "vault"
    index = tmp_path / "cache" / "index.db"
    base = ["notes", "--vault", str(vault), "--index", str(index)]

    assert main([*base, "write", "adrs/0001.md", "--content", "# ADR 1\nUse FTS5 index.\n"]) == 0
    assert capsys.readouterr().out.strip() == "adrs/0001.md"

    assert main([*base, "list"]) == 0
    assert "adrs/0001.md\tADR 1" in capsys.readouterr().out

    assert main([*base, "read", "adrs/0001.md"]) == 0
    assert capsys.readouterr().out == "# ADR 1\nUse FTS5 index.\n"

    assert main([*base, "search", "FTS5"]) == 0
    assert "adrs/0001.md\tADR 1" in capsys.readouterr().out

    assert main([*base, "sync"]) == 0
    assert "unchanged=1" in capsys.readouterr().out


def test_cli_notes_handles_store_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vault = tmp_path / "vault"
    index = tmp_path / "cache" / "index.db"
    rc = main(["notes", "--vault", str(vault), "--index", str(index), "read", "../escape.md"])
    assert rc == 1
    assert "Erro:" in capsys.readouterr().err
