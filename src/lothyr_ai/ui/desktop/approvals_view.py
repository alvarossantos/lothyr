"""Página de aprovações (ServerRequest) para o desktop LOTHYR.

Exibe solicitações de aprovação pendentes do Hermes Gateway com estados:
- vazio: nenhuma aprovação pendente
- carregando: enquanto verifica aprovações
- erro: falha na consulta (mensagem sanitizada)

Integra-se ao QuietBridge (opcional) para aprovar/rejeitar comandos.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.context.quiet_bridge import (
    QuietBridge,
    QuietUnavailableError,
)
from lothyr_ai.core.agent import ApprovalDecision
from lothyr_ai.ui.desktop.animations import fade_in_widget
from lothyr_ai.ui.desktop.state_view import StateView
from lothyr_ai.ui.desktop.theme import resolve_desktop_palette

if True:
    from lothyr_ai.orchestration.approval_controller import ApprovalController


class ApprovalsView(QWidget):
    """Painel de aprovações pendentes do servidor Hermes Gateway.

    Exibe solicitações de aprovação pendentes com estados:
    - vazio: nenhuma aprovação pendente
    - carregando: enquanto verifica aprovações
    - erro: falha na consulta (mensagem sanitizada)

    Integra-se ao QuietBridge (opcional) e ao ApprovalController para
    aprovar/rejeitar comandos via adapter do agente.
    """

    def __init__(
        self,
        bridge: QuietBridge | None = None,
        *,
        approval_controller: ApprovalController | None = None,
        default_agent_id: Any = None,
        palette: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._bridge = bridge or QuietBridge()
        self._approval_controller = approval_controller
        self._default_agent_id = default_agent_id
        self._palette = palette or resolve_desktop_palette()

        self._build_ui()
        self._refresh()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Header
        header = QFrame()
        header.setObjectName("card")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 12, 12, 12)

        self._title_lbl = QLabel("Aprovações Pendentes")
        self._title_lbl.setObjectName("pageTitle")
        header_layout.addWidget(self._title_lbl)

        self._refresh_btn = QPushButton("↻")
        self._refresh_btn.setObjectName("iconToggleBtn")
        self._refresh_btn.setToolTip("Atualizar lista de aprovações")
        self._refresh_btn.clicked.connect(self._refresh)
        header_layout.addStretch(1)
        header_layout.addWidget(self._refresh_btn)

        layout.addWidget(header)

        # Lista de aprovações
        self._approvals_list = QListWidget()
        self._approvals_list.setObjectName("approvalsList")
        layout.addWidget(self._approvals_list, stretch=1)

        # Estado vazio/erro/desabilitado (único visível por vez)
        self._state_view = StateView.empty(
            "Nenhuma aprovação pendente.",
            palette=self._palette,
        )
        self._state_view.hide()
        layout.addWidget(self._state_view)

        # Ações
        actions = QFrame()
        actions.setObjectName("card")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(12, 12, 12, 12)

        self._approve_btn = QPushButton("Aprovar Selecionada")
        self._approve_btn.setObjectName("primaryBtn")
        self._approve_btn.setEnabled(False)
        self._approve_btn.clicked.connect(self._on_approve)
        actions_layout.addWidget(self._approve_btn)

        self._deny_btn = QPushButton("Rejeitar Selecionada")
        self._deny_btn.setObjectName("ghostBtn")
        self._deny_btn.setEnabled(False)
        self._deny_btn.clicked.connect(self._on_deny)
        actions_layout.addWidget(self._deny_btn)

        actions_layout.addStretch(1)
        layout.addWidget(actions)

        # Barra de status
        self._status_lbl = QLabel()
        self._status_lbl.setObjectName("muted")
        layout.addWidget(self._status_lbl)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Recarrega a lista de aprovações pendentes."""
        self._refresh()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        """Atualiza a lista de aprovações."""
        self._approvals_list.clear()
        self._status_lbl.setText("")

        if not self._bridge.is_available:
            self._state_view.set_state(
                "disabled",
                "QuietBridge não está disponível.",
            )
            self._state_view.show()
            self._approvals_list.hide()
            self._approve_btn.setEnabled(False)
            self._deny_btn.setEnabled(False)
            return

        try:
            # O QuietBridge.exp consulta o servidor para aprovações pendentes.
            # Aqui simulamos a leitura; em produção o bridge exporia
            # list_pending_approvals() ou similar.
            result = self._bridge.run("approvals/list", check=False)
        except QuietUnavailableError:
            self._state_view.set_state(
                "error",
                "Gateway Hermes não disponível.",
            )
            self._state_view.show()
            self._approvals_list.hide()
            self._approve_btn.setEnabled(False)
            self._deny_btn.setEnabled(False)
            return
        except Exception:  # noqa: BLE001 - erro de rede/protocolo
            self._state_view.set_state(
                "error",
                "Erro ao consultar aprovações.",
            )
            self._state_view.show()
            self._approvals_list.hide()
            self._approve_btn.setEnabled(False)
            self._deny_btn.setEnabled(False)
            return

        if not result.stdout.strip():
            self._state_view.set_state(
                "empty",
                "Nenhuma aprovação pendente.",
            )
            self._state_view.show()
            self._approvals_list.hide()
            self._status_lbl.setText("Nenhuma aprovação pendente.")
            return

        # Parse simples: cada linha é uma aprovação pendente
        for line in result.stdout.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            item = QListWidgetItem(line)
            item.setData(Qt.ItemDataRole.UserRole, line)  # UserRole = request id
            self._approvals_list.addItem(item)

        self._state_view.hide()
        self._approvals_list.show()
        self._status_lbl.setText(f"{self._approvals_list.count()} aprovação(ões) pendente(s).")

    def _on_approve(self) -> None:
        """Aprova a seleção atual."""
        item = self._approvals_list.currentItem()
        if not item:
            return
        request_id = item.data(Qt.ItemDataRole.UserRole)
        self._send_decision(request_id, "approve")

    def _on_deny(self) -> None:
        """Rejeita a seleção atual."""
        item = self._approvals_list.currentItem()
        if not item:
            return
        request_id = item.data(Qt.ItemDataRole.UserRole)
        self._send_decision(request_id, "deny")

    def _send_decision(self, request_id: str, decision: str) -> None:
        """Envia decisão de aprovação via ApprovalController ou QuietBridge.

        Tenta primeiro o ApprovalController (que chama adapter.respond_approval
        para o agente correto). Se não houver controller, cai de volta no
        QuietBridge CLI como fallback.
        """
        lothyr_decision = (
            ApprovalDecision.APPROVED if decision == "approve" else ApprovalDecision.REJECTED
        )

        if self._approval_controller is not None and self._default_agent_id is not None:
            try:
                import asyncio

                asyncio.run(
                    self._approval_controller.respond_approval(
                        request_id=UUID(request_id),
                        agent_id=self._default_agent_id,
                        decision=lothyr_decision,
                    )
                )
                self._status_lbl.setText(
                    f"Decisão '{decision}' enviada para {request_id} (adapter)."
                )
                self._refresh()
                return
            except Exception:  # noqa: BLE001 - erro de rede/protocolo/adapter
                self._status_lbl.setText(
                    "Erro ao enviar decisão via adapter. Tentando bridge..."
                )

        # Fallback: QuietBridge CLI
        try:
            self._bridge.run(
                "approvals/respond",
                {"requestId": request_id, "decision": decision},
                check=True,
            )
        except QuietUnavailableError:
            self._status_lbl.setText("Gateway indisponível.")
            return
        except Exception:  # noqa: BLE001 - erro de rede/protocolo
            self._status_lbl.setText("Erro ao enviar decisão.")
            return

        self._status_lbl.setText(f"Decisão '{decision}' enviada para {request_id}.")
        self._refresh()

    def record_decision(self, action_id: str, decision: str) -> None:
        """Registra uma decisão de permissão no histórico de aprovações.

        Usado para navegação cruzada (ex.: decisão tomada no PermissionCard
        reflete na tela de aprovações).
        """
        display_decision = "aprovada" if decision == "approve" else "rejeitada"
        self._status_lbl.setText(
            f"Decisão '{display_decision}' registrada para {action_id}."
        )
        # Tenta destacar o item correspondente na lista, se existir
        for i in range(self._approvals_list.count()):
            item = self._approvals_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == action_id:
                self._approvals_list.setCurrentItem(item)
                break

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def showEvent(self, event: Any) -> None:  # type: ignore[override]
        super().showEvent(event)
        fade_in_widget(self, duration=200, parent=self)
