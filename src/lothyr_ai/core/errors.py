from __future__ import annotations

import re
from collections.abc import Mapping
from enum import Enum
from types import MappingProxyType

from lothyr_ai.core._immutable import freeze


class AgentErrorCode(str, Enum):
    GENERAL = "agent_error"
    CONNECTION = "agent_connection_error"
    CAPABILITY = "agent_capability_error"
    SESSION = "agent_session_error"
    AUTHENTICATION = "agent_authentication_error"
    PROTOCOL = "agent_protocol_error"
    TIMEOUT = "agent_timeout_error"
    PROCESS = "agent_process_error"
    OPERATION_CANCELLED = "agent_operation_cancelled_error"


_SENSITIVE_KEY = re.compile(
    r"(token|secret|password|credential|api[_-]?key|authorization)", re.IGNORECASE
)
_AUTHORIZATION_HEADER = re.compile(
    r"(?im)(\bauthorization\s*:\s*)(?:[A-Za-z][A-Za-z0-9_-]*\s+)?"
    r"(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^,;\r\n]+)"
)
_AUTH_SCHEME_CREDENTIAL = re.compile(r"(?i)\b(?:Bearer|Basic|Token)\s+[^\s,;]+")
_QUOTED_SECRET = re.compile(
    r"(?i)([\"']?(?:api[_-]?key|token|secret|password|authorization)[\"']?\s*[:=]\s*)"
    r"([\"'])(.*?)\2"
)
_UNQUOTED_SECRET = re.compile(
    r"(?i)([\"']?(?:api[_-]?key|token|secret|password|authorization)[\"']?\s*[:=]\s*)"
    r"([^\s,;}\"']+)"
)


def _safe_text(value: str) -> str:
    """Redact recognizable credential formats; pattern matching is defense in depth.

    Arbitrary unidentified secrets cannot be reliably detected, so native message
    text is never copied into public adapter diagnostics.
    """
    value = _AUTHORIZATION_HEADER.sub(r"\1[REDACTED]", value)
    value = _AUTH_SCHEME_CREDENTIAL.sub("[REDACTED]", value)
    value = _QUOTED_SECRET.sub(r"\1\2[REDACTED]\2", value)
    return _UNQUOTED_SECRET.sub(r"\1[REDACTED]", value)


def _freeze(
    value: object,
    key: object = "",
    active: set[int] | None = None,
) -> object:
    if isinstance(key, str) and _SENSITIVE_KEY.search(key):
        return "[REDACTED]"
    active = set() if active is None else active
    if isinstance(value, Enum):
        return _freeze(value.value, active=active)
    if isinstance(value, Mapping):
        identity = id(value)
        if identity in active:
            raise ValueError("context contains a cyclic reference")
        active.add(identity)
        try:
            result = {}
            for item_key, item in value.items():
                if not isinstance(item_key, str):
                    raise TypeError("context mapping keys must be strings")
                result[item_key] = _freeze(item, item_key, active)
            return MappingProxyType(result)
        finally:
            active.remove(identity)
    if isinstance(value, (list, tuple)):
        identity = id(value)
        if identity in active:
            raise ValueError("context contains a cyclic reference")
        active.add(identity)
        try:
            return tuple(_freeze(item, active=active) for item in value)
        finally:
            active.remove(identity)
    if isinstance(value, str):
        return _safe_text(value)
    return freeze(value, path="context")


class AgentNativeCause(Exception):
    """Redacted native failure summary that never retains the original exception."""

    def __init__(self, native_types: tuple[str, ...], native_codes: tuple[int, ...]) -> None:
        self.native_types = native_types
        self.native_codes = native_codes
        summary = " -> ".join(native_types) or "unknown native failure"
        if native_codes:
            summary = f"{summary} (numeric codes: {', '.join(map(str, native_codes))})"
        super().__init__(summary)

    @classmethod
    def from_exception(cls, error: BaseException) -> AgentNativeCause:
        native_types: list[str] = []
        native_codes: list[int] = []
        pending: list[BaseException] = [error]
        seen: set[int] = set()
        while pending:
            current = pending.pop(0)
            if id(current) in seen:
                continue
            seen.add(id(current))
            native_types.append(f"{type(current).__module__}.{type(current).__qualname__}")
            try:
                code = getattr(current, "errno", None)
            except Exception:  # noqa: BLE001 - native exception attributes are untrusted
                code = None
            if isinstance(code, int) and not isinstance(code, bool):
                native_codes.append(code)
            if current.__cause__ is not None:
                pending.append(current.__cause__)
            if current.__context__ is not None:
                pending.append(current.__context__)
        return cls(tuple(native_types), tuple(native_codes))


class AgentError(RuntimeError):
    """Safe, structured base error shared by agent contracts."""

    default_code = AgentErrorCode.GENERAL
    default_retryable = False

    def __init__(
        self,
        message: str,
        *,
        code: AgentErrorCode | str | None = None,
        context: Mapping[str, object] | None = None,
        retryable: bool | None = None,
        native_code: str | None = None,
    ) -> None:
        if not isinstance(message, str) or not message.strip():
            raise ValueError("message must be a non-empty string")
        if code is not None and not isinstance(code, (AgentErrorCode, str)):
            raise TypeError("code must be a string or AgentErrorCode")
        if isinstance(code, str) and not code.strip():
            raise ValueError("code must be non-empty")
        if retryable is not None and not isinstance(retryable, bool):
            raise TypeError("retryable must be a bool")
        if native_code is not None and not isinstance(native_code, str):
            raise TypeError("native_code must be a string")
        if isinstance(native_code, str) and not native_code.strip():
            raise ValueError("native_code must be a non-empty string")
        if context is not None and not isinstance(context, Mapping):
            raise TypeError("context must be a mapping")
        super().__init__(_safe_text(message))
        self.code = self.default_code if code is None else code
        self.context = _freeze({} if context is None else context)
        self.retryable = self.default_retryable if retryable is None else retryable
        self.native_code = _safe_text(native_code) if native_code is not None else None


def reconstruct_agent_error(error: AgentError) -> AgentError:
    """Rebuild a recognized error without retaining untrusted exception fields."""
    known_types = (
        AgentError,
        AgentConnectionError,
        AgentCapabilityError,
        AgentSessionError,
        AgentAuthenticationError,
        AgentProtocolError,
        AgentTimeoutError,
        AgentProcessError,
        AgentOperationCancelledError,
    )
    if type(error) not in known_types:
        return AgentError("Unrecognized typed failure from native adapter")
    error_type = type(error)
    code = error.code
    if not (
        isinstance(code, AgentErrorCode)
        or type(code) is str and code.strip() and len(code) <= 128
    ):
        code = error_type.default_code
    retryable = error.retryable
    if type(retryable) is not bool:
        retryable = error_type.default_retryable
    context = error.context
    if not isinstance(context, Mapping):
        context = {}
    native_code = error.native_code
    if type(native_code) is not str or not native_code.strip() or len(native_code) > 128:
        native_code = None
    try:
        return error_type(
            f"{error_type.__name__} reported by native adapter",
            code=code,
            context=context,
            retryable=retryable,
            native_code=native_code,
        )
    except Exception:  # noqa: BLE001 - discard unsafe custom context fields
        return error_type(f"{error_type.__name__} reported by native adapter")


class AgentConnectionError(AgentError):
    default_code = AgentErrorCode.CONNECTION
    default_retryable = True


class AgentCapabilityError(AgentError):
    default_code = AgentErrorCode.CAPABILITY


class AgentSessionError(AgentError):
    default_code = AgentErrorCode.SESSION


class AgentAuthenticationError(AgentError):
    default_code = AgentErrorCode.AUTHENTICATION


class AgentProtocolError(AgentError):
    default_code = AgentErrorCode.PROTOCOL


class AgentTimeoutError(AgentError):
    default_code = AgentErrorCode.TIMEOUT
    default_retryable = True


class AgentProcessError(AgentError):
    default_code = AgentErrorCode.PROCESS


class AgentOperationCancelledError(AgentError):
    default_code = AgentErrorCode.OPERATION_CANCELLED
