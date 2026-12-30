"""Optional, allowlisted CLI bridge for quiet-md."""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass

ALLOWED_SUBCOMMANDS: frozenset[str] = frozenset(
    {
        "list",
        "ls",
        "read",
        "cat",
        "write",
        "create",
        "update",
        "search",
        "version",
    }
)

DEFAULT_TIMEOUT_SECONDS = 5.0
MAX_OUTPUT_CHARS = 16_384

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._\-]+"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"(?i)\b(api[_-]?key|token|password|secret)\s*[:=]\s*[^\s\"']+"),
)


class QuietBridgeError(Exception):
    """Base error raised by QuietBridge operations."""


class QuietUnavailableError(QuietBridgeError):
    """Raised when the quiet CLI executable is not available."""


class QuietCommandError(QuietBridgeError):
    """Raised when a requested command is disallowed or fails."""


@dataclass(frozen=True, slots=True)
class QuietCommandResult:
    """Sanitized result returned by an allowlisted quiet CLI invocation."""

    subcommand: str
    returncode: int
    stdout: str
    stderr: str


def sanitize_output(text: str, *, max_chars: int = MAX_OUTPUT_CHARS) -> str:
    """Redact obvious secret patterns and truncate excessively long output."""
    cleaned = text
    cleaned = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", cleaned)
    cleaned = _SECRET_PATTERNS[1].sub("[REDACTED]", cleaned)
    cleaned = _SECRET_PATTERNS[2].sub(r"\1=[REDACTED]", cleaned)
    if len(cleaned) > max_chars:
        return f"{cleaned[:max_chars]}\n...[truncated]"
    return cleaned


RunnerFunc = Callable[..., subprocess.CompletedProcess[str]]


class QuietBridge:
    """Safe wrapper around the optional quiet-md CLI binary."""

    def __init__(
        self,
        *,
        executable: str | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        allowed_subcommands: frozenset[str] = ALLOWED_SUBCOMMANDS,
        runner: RunnerFunc = subprocess.run,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._explicit_executable = executable
        self._timeout_seconds = timeout_seconds
        self._allowed_subcommands = frozenset(allowed_subcommands)
        self._runner = runner

    def resolve_executable(self) -> str | None:
        """Return the resolved path to the quiet CLI binary, or None."""
        if self._explicit_executable is not None:
            return self._explicit_executable or None
        return shutil.which("quiet")

    @property
    def is_available(self) -> bool:
        """Return True when the quiet CLI executable can be resolved."""
        return self.resolve_executable() is not None

    def _validate_args(self, subcommand: str, args: Sequence[str]) -> list[str]:
        normalized = subcommand.strip()
        if not normalized or normalized not in self._allowed_subcommands:
            raise QuietCommandError(f"Disallowed quiet subcommand: {subcommand!r}")

        validated: list[str] = []
        for item in args:
            if "\x00" in item:
                raise QuietCommandError("Argument contains null byte")
            validated.append(item)
        return [normalized, *validated]

    def run(
        self,
        subcommand: str,
        args: Sequence[str] = (),
        *,
        input_text: str | None = None,
        check: bool = False,
    ) -> QuietCommandResult:
        """Execute an allowlisted quiet subcommand without invoking a shell."""
        exe = self.resolve_executable()
        if not exe:
            raise QuietUnavailableError("quiet CLI executable not found on PATH")

        cmd = [exe, *self._validate_args(subcommand, args)]
        try:
            proc = self._runner(
                cmd,
                input=input_text,
                capture_output=True,
                text=True,
                shell=False,
                timeout=self._timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise QuietUnavailableError("quiet CLI executable not found") from exc
        except subprocess.TimeoutExpired as exc:
            raise QuietCommandError(
                f"quiet {subcommand!r} timed out after {self._timeout_seconds}s"
            ) from exc

        result = QuietCommandResult(
            subcommand=subcommand.strip(),
            returncode=proc.returncode,
            stdout=sanitize_output(proc.stdout or ""),
            stderr=sanitize_output(proc.stderr or ""),
        )
        if check and result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip() or f"rc={result.returncode}"
            raise QuietCommandError(f"quiet {result.subcommand!r} failed: {detail}")
        return result
