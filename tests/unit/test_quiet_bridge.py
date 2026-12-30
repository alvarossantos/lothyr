"""Unit tests for QuietBridge."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from lothyr_ai.context.quiet_bridge import (
    QuietBridge,
    QuietCommandError,
    QuietUnavailableError,
    sanitize_output,
)


def test_is_available_respects_which(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    bridge = QuietBridge()
    assert bridge.is_available is False

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/quiet")
    assert bridge.is_available is True


def test_run_raises_when_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    bridge = QuietBridge()
    with pytest.raises(QuietUnavailableError):
        bridge.run("list")


def test_rejects_disallowed_subcommand() -> None:
    called = False

    def fake_runner(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal called
        called = True
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    bridge = QuietBridge(executable="/usr/bin/quiet", runner=fake_runner)
    with pytest.raises(QuietCommandError):
        bridge.run("rm", ("-rf", "/"))
    assert called is False


def test_rejects_null_byte_in_argument() -> None:
    bridge = QuietBridge(executable="/usr/bin/quiet")
    with pytest.raises(QuietCommandError):
        bridge.run("read", ("note\x00.md",))


def test_rejects_non_positive_timeout() -> None:
    with pytest.raises(ValueError):
        QuietBridge(timeout_seconds=0)


def test_run_executes_without_shell_and_sanitizes_output() -> None:
    recorded: dict[str, Any] = {}

    def fake_runner(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        recorded["cmd"] = cmd
        recorded["kwargs"] = kwargs
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout="ok Bearer super-secret-token\n",
            stderr="token=mysecretvalue\n",
        )

    bridge = QuietBridge(
        executable="/usr/bin/quiet",
        timeout_seconds=3.0,
        runner=fake_runner,
    )
    result = bridge.run("read", ("adrs/0001.md",))

    assert recorded["cmd"] == ["/usr/bin/quiet", "read", "adrs/0001.md"]
    assert recorded["kwargs"]["shell"] is False
    assert recorded["kwargs"]["timeout"] == 3.0
    assert recorded["kwargs"]["capture_output"] is True
    assert result.returncode == 0
    assert "super-secret-token" not in result.stdout
    assert "mysecretvalue" not in result.stderr
    assert "[REDACTED]" in result.stdout
    assert "[REDACTED]" in result.stderr


def test_run_check_raises_on_nonzero_returncode() -> None:
    def fake_runner(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=2,
            stdout="",
            stderr="note missing api_key=12345",
        )

    bridge = QuietBridge(executable="/usr/bin/quiet", runner=fake_runner)
    with pytest.raises(QuietCommandError) as exc_info:
        bridge.run("read", ("missing.md",), check=True)
    assert "12345" not in str(exc_info.value)


def test_run_wraps_timeout() -> None:
    def fake_runner(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=2.0)

    bridge = QuietBridge(executable="/usr/bin/quiet", timeout_seconds=2.0, runner=fake_runner)
    with pytest.raises(QuietCommandError, match="timed out"):
        bridge.run("list")


def test_run_wraps_file_not_found() -> None:
    def fake_runner(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("quiet not found")

    bridge = QuietBridge(executable="/usr/bin/quiet", runner=fake_runner)
    with pytest.raises(QuietUnavailableError):
        bridge.run("version")


def test_sanitize_output_truncates_and_redacts_sk_key() -> None:
    raw = "key=sk-1234567890abcdef " + ("x" * 100)
    cleaned = sanitize_output(raw, max_chars=40)
    assert "sk-1234567890abcdef" not in cleaned
    assert cleaned.endswith("...[truncated]")
