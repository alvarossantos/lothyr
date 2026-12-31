"""Testes para registro e resolução de credenciais de provedores."""

from lothyr_ai.providers.config import ProviderCatalog, ProviderConfig
from lothyr_ai.providers.registry import ProviderRegistry


def test_registry_get_credential_from_env(monkeypatch) -> None:
    """Credencial resolvida via variável de ambiente."""
    monkeypatch.setenv("MY_PROVIDER_KEY", "secret-value")
    catalog = ProviderCatalog(
        providers=(ProviderConfig(id="p1", kind="openai", env_var="MY_PROVIDER_KEY"),)
    )
    registry = ProviderRegistry(catalog)
    assert registry.get_credential("p1") == "secret-value"
    assert registry.has_credential("p1") is True


def test_registry_get_credential_masked(monkeypatch) -> None:
    """get_masked_credential nunca expõe o valor bruto."""
    monkeypatch.setenv("MY_PROVIDER_KEY", "secret-value")
    catalog = ProviderCatalog(
        providers=(ProviderConfig(id="p1", kind="openai", env_var="MY_PROVIDER_KEY"),)
    )
    registry = ProviderRegistry(catalog)
    assert registry.get_masked_credential("p1") == "***"
    assert registry.get_credential("p1") == "secret-value"  # acesso direto só no caller


def test_registry_get_credential_missing_provider() -> None:
    """Provedor inexistente não tem credencial."""
    catalog = ProviderCatalog(providers=())
    registry = ProviderRegistry(catalog)
    assert registry.get_credential("nonexistent") is None
    assert registry.has_credential("nonexistent") is False
    assert registry.get_masked_credential("nonexistent") is None


def test_registry_secret_ref_returns_none(monkeypatch) -> None:
    """secret_ref não é lido diretamente (integração futura)."""
    catalog = ProviderCatalog(
        providers=(ProviderConfig(id="p1", kind="openai", secret_ref="vault://p1"),)
    )
    registry = ProviderRegistry(catalog)
    assert registry.get_credential("p1") is None
    assert registry.has_credential("p1") is False
    assert registry.get_masked_credential("p1") is None


def test_registry_discovery_enabled() -> None:
    """Descobrimento lista apenas provedores com discovery_enabled=True."""
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(
                id="p1", kind="openai", env_var="A", discovery_enabled=True
            ),
            ProviderConfig(id="p2", kind="openrouter", env_var="B"),
            ProviderConfig(id="p3", kind="litellm", env_var="C", discovery_enabled=True),
        )
    )
    registry = ProviderRegistry(catalog)
    assert registry.discovery_enabled() == ("p1", "p3")


def test_registry_list_providers() -> None:
    """Lista todos os provedores registrados."""
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(id="p1", kind="openai", env_var="A"),
            ProviderConfig(id="p2", kind="openrouter", env_var="B"),
        )
    )
    registry = ProviderRegistry(catalog)
    assert len(registry.list_providers()) == 2
