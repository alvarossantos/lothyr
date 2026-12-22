from __future__ import annotations

from typing import Protocol, runtime_checkable

from nexus_ai.core.agent import AgentCapabilities, AgentId


@runtime_checkable
class AgentAdapter(Protocol):
    @property
    def agent_id(self) -> AgentId: ...

    async def connect(self) -> AgentCapabilities:
        """Negotiate the native protocol and return discovered capabilities."""
        ...

    async def disconnect(self) -> None:
        """Close protocol resources without changing native session history."""
        ...
