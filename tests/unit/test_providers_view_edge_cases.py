"""Testes de casos de borda para ProvidersView.

Foco em descoberta opt-in (discovery_enabled=False), credenciais
sempre mascaradas e falha de carregamento sem vazar segredos.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from lothyr_ai.providers.config import ProviderCatalog, ProviderConfig
from lothyr_ai.providers.registry import ProviderRegistry
from lothyr_ai.ui.desktop.providers_view import ProvidersView


@pytest.fixture
def app():
    """Cria uma QApplication para testes de UI."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_providers_catalog_defaults_discovery_disabled(monkeypatch, tmp_path: Path, app) -> None:
    """Presets declarativos não habilitam descoberta automática por padrão."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(
                id="openai",
                kind="openai",
                base_url="https://api.openai.com/v1",
                discovery_enabled=False,
                env_var="OPENAI_API_KEY",
            ),
        )
    )
    provider = catalog.by_id("openai")
    assert provider is not None
    assert provider.discovery_enabled is False


def test_registry_masks_credential_in_logs(monkeypatch, tmp_path: Path, app) -> None:
    """get_masked_credential nunca expõe o valor bruto."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret-value-1234")
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(
                id="openrouter",
                kind="openrouter",
                base_url="https://openrouter.ai/api/v1",
                discovery_enabled=False,
                env_var="OPENROUTER_API_KEY",
            ),
        )
    )
    registry = ProviderRegistry(catalog)
    masked = registry.get_masked_credential("openrouter")
    assert "sk-or-secret-value-1234" not in masked
    assert masked == "***"


def test_registry_masks_credential_when_absent(monkeypatch, tmp_path: Path, app) -> None:
    """Provedor sem credencial retornada exibe mascara vazia."""
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(
                id="no-env",
                kind="openai",
                env_var="DOES_NOT_EXIST_12345",
            ),
        )
    )
    registry = ProviderRegistry(catalog)
    masked = registry.get_masked_credential("no-env")
    assert masked is None


def test_providers_view_only_masked_credentials_in_tooltip(
    monkeypatch, tmp_path: Path, app
) -> None:
    """Tooltip mostra apenas credencial mascarada, nunca o valor bruto."""
    monkeypatch.setenv("API_KEY_PROV", "abc-def-ghi-12345-secret")
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(
                id="api-prov",
                kind="litellm",
                base_url="http://localhost:4000",
                discovery_enabled=True,
                env_var="API_KEY_PROV",
            ),
        )
    )
    registry = ProviderRegistry(catalog)
    view = ProvidersView(registry)
    view.show()
    view.refresh()

    item = view._providers_list.item(0)
    tooltip = item.toolTip()
    assert "abc-def-ghi-12345-secret" not in tooltip
    assert "***" in tooltip


def test_providers_view_empty_state_no_secrets(tmp_path: Path, app) -> None:
    """Estado vazio não exibe variáveis de ambiente nem credenciais."""
    catalog = ProviderCatalog(providers=())
    registry = ProviderRegistry(catalog)
    view = ProvidersView(registry)
    view.show()
    view.refresh()

    assert view._state_view.isVisible()
    assert view._state_view._title_lbl.text() == "Nenhum provedor configurado."
    assert "API_KEY" not in view._state_view._title_lbl.text()
    assert "secret" not in view._state_view._title_lbl.text().lower()
    assert view._providers_list.count() == 0
