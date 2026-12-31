from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import Enum
from types import MappingProxyType
from uuid import UUID


def freeze(value: object, *, path: str = "value", active: set[int] | None = None) -> object:
    """Copy supported immutable scalars and recursively freeze string-keyed data."""
    if isinstance(value, Enum):
        return freeze(value.value, path=f"{path}.value", active=active)
    if value is None or type(value) is bool:
        return value
    if isinstance(value, str):
        return str(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} must not contain a non-finite float")
        return float(value)
    if isinstance(value, UUID):
        return UUID(hex=value.hex)
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{path} must not contain a naive datetime")
        return datetime.fromtimestamp(value.timestamp(), UTC)
    if not isinstance(value, (Mapping, list, tuple)):
        raise TypeError(f"{path} contains unsupported type {type(value).__name__}")

    active = set() if active is None else active
    identity = id(value)
    if identity in active:
        raise ValueError(f"{path} contains a cyclic reference")
    active.add(identity)
    try:
        if isinstance(value, Mapping):
            frozen: dict[str, object] = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TypeError(f"{path} mapping keys must be strings")
                safe_key = str(key)
                if safe_key in frozen:
                    raise ValueError(f"{path} contains colliding normalized mapping keys")
                frozen[safe_key] = freeze(item, path=f"{path}.{safe_key}", active=active)
            return MappingProxyType(frozen)
        return tuple(
            freeze(item, path=f"{path}[{index}]", active=active)
            for index, item in enumerate(value)
        )
    finally:
        active.remove(identity)


def json_value(value: object, *, path: str = "value") -> object:
    """Convert supported frozen values to strict JSON primitives or reject them."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} must not contain a non-finite float")
        return value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return json_value(value.value, path=path)
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{path} must not contain a naive datetime")
        return value.astimezone(UTC).isoformat()
    if isinstance(value, Mapping):
        result: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"{path} mapping keys must be strings")
            result[key] = json_value(item, path=f"{path}.{key}")
        return result
    if isinstance(value, (list, tuple)):
        return [json_value(item, path=f"{path}[{index}]") for index, item in enumerate(value)]
    raise TypeError(f"{path} contains unsupported type {type(value).__name__}")
