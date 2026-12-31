"""Lifecycle helper for connecting an AgentAdapter managed by AgentManager."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from lothyr_ai.agents.adapters.codex import CodexAdapter
from lothyr_ai.agents.base import AgentAdapter
from lothyr_ai.agents.defaults import DEFAULT_AGENT_DEFINITIONS
from lothyr_ai.agents.manager import AgentManager
from lothyr_ai.core.agent import AgentId
from lothyr_ai.core.errors import AgentError

LOGGER = logging.getLogger(__name__)
AdapterFactory = Callable[[AgentId, Any], AgentAdapter]


@dataclass(frozen=True, slots=True)
class ConnectedAgentSession:
    """Active adapter and session managed by an AgentManager."""

    agent_id: AgentId
    adapter: AgentAdapter
    session_id: UUID


def default_adapter_factory(agent_id: AgentId, transport: Any) -> AgentAdapter:
    """Instantiate the concrete AgentAdapter for a supported AgentId."""
    if agent_id is AgentId.CODEX:
        return CodexAdapter(transport)
    raise ValueError(f"Unsupported interactive agent: {agent_id.value!r}")


@asynccontextmanager
async def open_agent_session(
    agent_id: AgentId,
    *,
    manager: AgentManager | None = None,
    adapter_factory: AdapterFactory = default_adapter_factory,
    cwd: str | Path | None = None,
    stop_timeout: float = 5.0,
) -> AsyncIterator[ConnectedAgentSession]:
    """Start an agent subprocess, connect its adapter, create a session, and clean up."""
    mgr = manager or AgentManager(DEFAULT_AGENT_DEFINITIONS)
    transport = await mgr.start(agent_id, cwd=cwd)
    adapter: AgentAdapter | None = None
    try:
        adapter = adapter_factory(agent_id, transport)
        await adapter.connect()
        await adapter.discover_capabilities()
        session = await adapter.create_session()
        yield ConnectedAgentSession(
            agent_id=agent_id,
            adapter=adapter,
            session_id=session.session_id,
        )
    finally:
        if adapter is not None:
            try:
                await adapter.disconnect()
            except (AgentError, OSError, RuntimeError) as exc:
                LOGGER.warning("Failed to disconnect %s cleanly: %s", agent_id.value, exc)
        await mgr.stop(agent_id, timeout=stop_timeout)
