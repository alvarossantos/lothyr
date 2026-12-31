"""Unit tests for XDG knowledge runtime wiring and CLI notes commands."""

from __future__ import annotations

from pathlib import Path

import pytest

from lothyr_ai.__main__ import main
from lothyr_ai.config import XDGDirs
from lothyr_ai.context.quiet_bridge import (
    QuietBridge,
    QuietCommandError,
    QuietCommandResult,
    QuietUnavailableError,
)
from lothyr_ai.context.runtime import (
    default_index_path,
    default_vault_path,
    open_knowledge_runtime,
    search_with_optional_quiet,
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


def test_xdg_env_vars_are_respected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cache_dir = tmp_path / "cache"
    data_dir = tmp_path / "data"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache_dir))
    monkeypatch.setenv("XDG_DATA_HOME", str(data_dir))

    assert default_index_path() == cache_dir / "lothyr" / "index.db"
    assert default_vault_path() == data_dir / "lothyr" / "vault"


def test_xdg_empty_env_falls_back_to_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", "")
    monkeypatch.setenv("XDG_DATA_HOME", "")
    assert str(default_index_path()).startswith(
        str(Path.home() / ".cache")
    )
    assert str(default_vault_path()).startswith(
        str(Path.home() / ".local/share")
    )


def test_cli_notes_incremental_sync_after_external_edit(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vault = tmp_path / "vault"
    index = tmp_path / "cache" / "index.db"
    base = ["notes", "--vault", str(vault), "--index", str(index)]

    # Escreve nota diretamente no disco (fora do CLI).
    note = vault / "external.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("# Externo\nconteúdo inicial.\n", encoding="utf-8")

    # Primeiro sync: added=1.
    assert main([*base, "sync"]) == 0
    out = capsys.readouterr().out
    assert "added=1" in out
    assert "unchanged=0" in out

    # Edita o arquivo externamente (fora do CLI).
    note.write_text("# Externo\nconteúdo atualizado.\n", encoding="utf-8")

    # Segundo sync: updated=1.
    assert main([*base, "sync"]) == 0
    out = capsys.readouterr().out
    assert "updated=1" in out
    assert "unchanged=0" in out

    # Terceiro sync: tudo unchanged.
    assert main([*base, "sync"]) == 0
    out = capsys.readouterr().out
    assert "unchanged=1" in out
    assert "added=0" in out
    assert "updated=0" in out
    assert "removed=0" in out


def test_search_with_optional_quiet_prefer_false_never_calls_bridge() -> None:
    """prefer_quiet=False nunca invoca bridge.run."""
    calls: list[str] = []

    def fake_run(subcommand: str, args: tuple[str, ...], **kwargs: object) -> None:
        calls.append(subcommand)
        raise AssertionError("bridge.run não deve ser chamado com prefer_quiet=False")

    bridge = QuietBridge(runner=fake_run)  # type: ignore[arg-type]

    result = search_with_optional_quiet(
        query="teste",
        local_search=lambda q: ["local_result"],
        bridge=bridge,
        prefer_quiet=False,
    )
    assert result.source == "local"
    assert result.fallback_used is False
    assert result.items == ["local_result"]
    assert calls == []


def test_search_with_optional_quiet_unavailable_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """QuietUnavailableError com strict_quiet=False cai para local com fallback_used=True."""
    bridge = QuietBridge()  # sem executável disponível

    def local_search(q: str) -> list[str]:
        return [f"local:{q}"]

    result = search_with_optional_quiet(
        query="teste",
        local_search=local_search,
        bridge=bridge,
        prefer_quiet=True,
        strict_quiet=False,
    )
    assert result.source == "local"
    assert result.fallback_used is True
    assert result.items == ["local:teste"]
    assert result.warning is not None
    assert "quiet" in result.warning.lower()


def test_search_with_optional_quiet_strict_propagates() -> None:
    """QuietUnavailableError com strict_quiet=True propaga o erro."""
    bridge = QuietBridge()  # sem executável disponível

    def local_search(q: str) -> list[str]:
        return [f"local:{q}"]

    with pytest.raises(QuietUnavailableError):
        search_with_optional_quiet(
            query="teste",
            local_search=local_search,
            bridge=bridge,
            prefer_quiet=True,
            strict_quiet=True,
        )


def test_search_with_optional_quiet_command_error_strict_propagates() -> None:
    """QuietCommandError com strict_quiet=True propaga o erro."""

    class ExplodingBridge(QuietBridge):
        def run(self, subcommand: str, args: tuple[str, ...] = (), **kwargs: object) -> QuietCommandResult:  # type: ignore[override]
            raise QuietCommandError("falha no quiet")

    bridge = ExplodingBridge()

    def local_search(q: str) -> list[str]:
        return [f"local:{q}"]

    with pytest.raises(QuietCommandError, match="falha no quiet"):
        search_with_optional_quiet(
            query="teste",
            local_search=local_search,
            bridge=bridge,
            prefer_quiet=True,
            strict_quiet=True,
        )


def test_search_with_optional_quiet_sanitizes_output() -> None:
    """Saída do quiet passa por sanitize_output (tokens são redigidos)."""

    class QuietBridgeWithSecret(QuietBridge):
        def run(self, subcommand: str, args: tuple[str, ...] = (), **kwargs: object) -> QuietCommandResult:  # type: ignore[override]
            return QuietCommandResult(
                subcommand=subcommand,
                returncode=0,
                stdout="resultado com sk-1234567890abcdef secreto",
                stderr="",
            )

    bridge = QuietBridgeWithSecret()

    def local_search(q: str) -> list[str]:
        return []

    result = search_with_optional_quiet(
        query="teste",
        local_search=local_search,
        bridge=bridge,
        prefer_quiet=True,
        strict_quiet=False,
    )
    assert result.source == "quiet"
    assert result.fallback_used is False
    assert "sk-1234567890abcdef" not in result.items[0]
    assert "[REDACTED]" in result.items[0]
