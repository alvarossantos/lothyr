"""ApprovalController: conecta a UI de aprovações aos adapters de agente.

Define a fronteira entre a ``ApprovalsView`` e os adapters registrados no
``AgentManager``. Quando o usuário aprova ou rejeita uma solicitação na UI,
o controller chama ``adapter.respond_approval()`` para o adapter correto,
em vez de depender exclusivamente do ``QuietBridge`` CLI.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from lothyr_ai.agents.manager import AgentManager
from lothyr_ai.core.agent import (
    AgentId,
    ApprovalDecision,
    ApprovalResponse,
)


class ApprovalController:
    """Media decisões de aprovação entre a UI e os adapters de agente."""

    def __init__(self, manager: AgentManager) -> None:
        self._manager = manager
        # Mapeia AgentId -> adapter instance (preenchido pelo AgentManager
        # ou pelo orquestrador ao iniciar sessões).
        self._adapters: dict[AgentId, Any] = {}

    def register_adapter(self, agent_id: AgentId, adapter: Any) -> None:
        """Registra um adapter para receber decisões de aprovação."""
        self._adapters[agent_id] = adapter

    def get_adapter(self, agent_id: AgentId) -> Any | None:
        """Retorna o adapter registrado para o agent_id, se houver."""
        return self._adapters.get(agent_id)

    async def respond_approval(
        self,
        *,
        request_id: UUID,
        agent_id: AgentId,
        decision: ApprovalDecision,
        reason: str | None = None,
    ) -> None:
        """Envia a decisão de aprovação ao adapter do agente especificado.

        Raises:
            ValueError: se nenhum adapter estiver registrado para o agent_id.
        """
        adapter = self._adapters.get(agent_id)
        if adapter is None:
            raise ValueError(
                f"Nenhum adapter registrado para o agente {agent_id.value}"
            )

        response = ApprovalResponse(
            request_id=request_id,
            decision=decision,
            reason=reason,
        )
        await adapter.respond_approval(response)

    def available_agents(self) -> tuple[AgentId, ...]:
        """Retorna os agent_ids com adapter registrado."""
        return tuple(self._adapters.keys())
