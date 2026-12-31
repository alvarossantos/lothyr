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


def test_registry_cache_invalidation(monkeypatch) -> None:
    """Cache de credencial é invalidado e re-lido do ambiente."""
    monkeypatch.setenv("MY_KEY", "valor-1")
    catalog = ProviderCatalog(
        providers=(ProviderConfig(id="p1", kind="openai", env_var="MY_KEY"),)
    )
    registry = ProviderRegistry(catalog)

    # Primeira leitura vem do ambiente
    assert registry.get_credential("p1") == "valor-1"

    # Altera o ambiente e invalida o cache
    monkeypatch.setenv("MY_KEY", "valor-2")
    assert registry.invalidate_credential("p1") is True

    # Após invalidação, re-lê o novo valor
    assert registry.get_credential("p1") == "valor-2"


def test_registry_cache_ttl_expires(monkeypatch) -> None:
    """Cache expira após o TTL."""
    monkeypatch.setenv("MY_KEY", "valor-1")
    catalog = ProviderCatalog(
        providers=(ProviderConfig(id="p1", kind="openai", env_var="MY_KEY"),)
    )
    registry = ProviderRegistry(catalog)

    # Primeira leitura vem do ambiente
    assert registry.get_credential("p1") == "valor-1"

    # Altera o ambiente SEM invalidar cache
    monkeypatch.setenv("MY_KEY", "valor-2")

    # Dentro do TTL (300s), ainda retorna o valor antigo
    assert registry.get_credential("p1") == "valor-1"


def test_registry_clear_all_credential_cache(monkeypatch) -> None:
    """clear_all_credential_cache remove todas as entradas."""
    monkeypatch.setenv("KEY_A", "val-a")
    monkeypatch.setenv("KEY_B", "val-b")
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(id="p1", kind="openai", env_var="KEY_A"),
            ProviderConfig(id="p2", kind="openrouter", env_var="KEY_B"),
        )
    )
    registry = ProviderRegistry(catalog)

    # Preenche o cache
    registry.get_credential("p1")
    registry.get_credential("p2")

    assert registry.clear_all_credential_cache() == 2

    # Após limpar, re-lê do ambiente
    monkeypatch.setenv("KEY_A", "val-a-novo")
    assert registry.get_credential("p1") == "val-a-novo"


def test_registry_invalidate_nonexistent_returns_false() -> None:
    """Invalidar credencial de provedor inexistente retorna False."""
    registry = ProviderRegistry(ProviderCatalog(providers=()))
    assert registry.invalidate_credential("nonexistent") is False
