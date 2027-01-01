"""Página de status do Hermes App Server Gateway para o desktop LOTHYR.

Exibe status do gateway Hermes com estados:
- desabilitado: enabled=False (opt-in), sem rede no init
- carregando: enquanto consulta o gateway
- erro: falha na consulta (timeout, 5xx, conexão recusada, resposta inesperada)
- online: gateway responde com status ok

Integra-se ao HermesGatewayClient (opcional, fora do AgentManager ACP).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lothyr_ai.agents.hermes_gateway import (
    HermesGatewayClient,
    HermesGatewayConfig,
)
from lothyr_ai.ui.desktop.animations import fade_in_widget
from lothyr_ai.ui.desktop.state_view import StateView
from lothyr_ai.ui.desktop.theme import resolve_desktop_palette


class GatewayStatusView(QWidget):
    """Painel de status do Hermes App Server Gateway."""

    def __init__(
        self,
        client: HermesGatewayClient | None = None,
        *,
        palette: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._client = client or HermesGatewayClient(
            HermesGatewayConfig(base_url="http://localhost:8765", enabled=False)
        )
        self._palette = palette or resolve_desktop_palette()
        self._retry_count = 0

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

        self._title_lbl = QLabel("Hermes App Server Gateway")
        self._title_lbl.setObjectName("pageTitle")
        header_layout.addWidget(self._title_lbl)

        self._refresh_btn = QPushButton("↻")
        self._refresh_btn.setObjectName("iconToggleBtn")
        self._refresh_btn.setToolTip("Atualizar status do gateway")
        self._refresh_btn.clicked.connect(self._refresh)
        header_layout.addStretch(1)
        header_layout.addWidget(self._refresh_btn)

        layout.addWidget(header)

        # Status card (visível apenas quando online)
        self._status_card = QFrame()
        self._status_card.setObjectName("card")
        status_layout = QHBoxLayout(self._status_card)
        status_layout.setContentsMargins(12, 12, 12, 12)

        self._status_indicator = QLabel("●")
        self._status_indicator.setObjectName("statusDot")
        status_layout.addWidget(self._status_indicator)

        self._status_text = QLabel("Desconhecido")
        self._status_text.setObjectName("pageTitle")
        status_layout.addWidget(self._status_text)

        status_layout.addStretch(1)

        self._detail_lbl = QLabel()
        self._detail_lbl.setObjectName("muted")
        status_layout.addWidget(self._detail_lbl)

        layout.addWidget(self._status_card)

        # Estado vazio/erro/desabilitado/carregando (único visível por vez)
        self._state_view = StateView.empty(
            "Desconhecido",
            "Nenhuma consulta realizada ainda.",
            palette=self._palette,
        )
        self._state_view.hide()
        layout.addWidget(self._state_view)

        # Mensagem de habilitação
        self._enable_hint = QLabel(
            "O Hermes Gateway não está habilitado. "
            "Configure HermesGatewayConfig(enabled=True) para consultar."
        )
        self._enable_hint.setObjectName("muted")
        self._enable_hint.setWordWrap(True)
        layout.addWidget(self._enable_hint)

        # Contador de tentativas (apenas visível quando há erro)
        self._retry_lbl = QLabel()
        self._retry_lbl.setObjectName("muted")
        self._retry_lbl.setWordWrap(True)
        self._retry_lbl.hide()
        layout.addWidget(self._retry_lbl)

        # Painel de telemetria mascarada (sempre visível quando online)
        self._telemetry_card = QFrame()
        self._telemetry_card.setObjectName("card")
        telemetry_layout = QVBoxLayout(self._telemetry_card)
        telemetry_layout.setContentsMargins(12, 12, 12, 12)

        tel_header = QLabel("Telemetria (mascarada)")
        tel_header.setObjectName("pageTitle")
        telemetry_layout.addWidget(tel_header)

        self._telemetry_total_lbl = QLabel("Total: 0")
        self._telemetry_total_lbl.setObjectName("muted")
        telemetry_layout.addWidget(self._telemetry_total_lbl)

        self._telemetry_ok_lbl = QLabel("Sucesso: 0")
        self._telemetry_ok_lbl.setObjectName("muted")
        telemetry_layout.addWidget(self._telemetry_ok_lbl)

        self._telemetry_fail_lbl = QLabel("Falhas: 0")
        self._telemetry_fail_lbl.setObjectName("muted")
        telemetry_layout.addWidget(self._telemetry_fail_lbl)

        self._telemetry_latency_lbl = QLabel("Última latência: — ms")
        self._telemetry_latency_lbl.setObjectName("muted")
        telemetry_layout.addWidget(self._telemetry_latency_lbl)

        self._telemetry_status_lbl = QLabel("Status: desconhecido")
        self._telemetry_status_lbl.setObjectName("muted")
        telemetry_layout.addWidget(self._telemetry_status_lbl)

        self._telemetry_card.hide()
        layout.addWidget(self._telemetry_card)

        layout.addStretch(1)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Consulta o status do gateway Hermes.

        Respeita is_enabled(): quando desabilitado, não dispara rede.
        Quando habilitado e indisponível, incrementa o contador de retry
        para permitir nova tentativa manual via botão ↻.
        """
        self._refresh()

    def retry_count(self) -> int:
        """Retorna o número de tentativas de retry acumuladas."""
        return self._retry_count

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        """Consulta o gateway e atualiza o status."""
        self._status_indicator.setProperty("idle", "true")
        self._status_indicator.setProperty("thinking", "false")
        self._status_indicator.setProperty("error", "false")
        self._status_indicator.style().unpolish(self._status_indicator)
        self._status_indicator.style().polish(self._status_indicator)

        if not self._client.is_enabled():
            self._retry_count = 0
            self._retry_lbl.hide()
            self._status_card.hide()
            self._telemetry_card.hide()
            self._state_view.set_state(
                "disabled",
                "Desabilitado",
                "Habilite HermesGatewayConfig(enabled=True) para consultar.",
            )
            self._state_view.show()
            self._enable_hint.show()
            return

        self._enable_hint.hide()
        self._status_card.hide()
        self._state_view.set_state(
            "loading",
            "Consultando…",
        )
        self._state_view.show()
        self._status_indicator.setProperty("thinking", "true")
        self._status_indicator.setProperty("idle", "false")
        self._status_indicator.style().unpolish(self._status_indicator)
        self._status_indicator.style().polish(self._status_indicator)

        try:
            status = self._client.probe()
        except Exception:  # noqa: BLE001 - sanitizar qualquer falha inesperada
            self._retry_count += 1
            self._show_retry()
            self._state_view.set_state(
                "error",
                "Erro inesperado ao consultar gateway.",
                "Tente novamente ou verifique a conexão.",
            )
            self._state_view.show()
            return

        if status.available:
            self._retry_count = 0
            self._retry_lbl.hide()
            self._state_view.hide()
            self._status_card.show()
            self._status_text.setText("Online")
            self._status_indicator.setProperty("idle", "true")
            self._status_indicator.setProperty("thinking", "false")
            self._status_indicator.style().unpolish(self._status_indicator)
            self._status_indicator.style().polish(self._status_indicator)
            self._detail_lbl.setText(status.detail or "ok")
            self._update_telemetry_display()
        else:
            self._retry_count += 1
            self._show_retry()
            self._state_view.set_state(
                "error",
                "Offline",
                status.detail or "indisponível",
            )
            self._state_view.show()
            self._telemetry_card.hide()

    def _show_retry(self) -> None:
        """Exibe o contador de tentativas de retry."""
        self._retry_lbl.setText(
            f"Tentativa {self._retry_count} — clique em ↻ para tentar novamente."
        )
        self._retry_lbl.show()

    def _update_telemetry_display(self) -> None:
        """Atualiza o painel de telemetria mascarada com dados do cliente."""
        tel = self._client.get_telemetry()
        self._telemetry_total_lbl.setText(f"Total: {tel.total_probes}")
        self._telemetry_ok_lbl.setText(f"Sucesso: {tel.successful_probes}")
        self._telemetry_fail_lbl.setText(f"Falhas: {tel.failed_probes}")
        if tel.last_latency_ms is not None:
            self._telemetry_latency_lbl.setText(
                f"Última latência: {tel.last_latency_ms} ms"
            )
        else:
            self._telemetry_latency_lbl.setText("Última latência: — ms")
        self._telemetry_status_lbl.setText(f"Status: {tel.last_status}")
        self._telemetry_card.show()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def showEvent(self, event: Any) -> None:  # type: ignore[override]
        super().showEvent(event)
        fade_in_widget(self, duration=200, parent=self)
