"""Testes para configuração declarativa de provedores."""

from lothyr_ai.providers.config import ProviderCatalog, ProviderConfig, load_providers


def test_provider_config_requires_env_or_secret() -> None:
    """Provedor sem env_var nem secret_ref deve falhar."""
    try:
        ProviderConfig(id="x", kind="openai")
    except ValueError as exc:
        assert "env_var or secret_ref" in str(exc)
    else:
        raise AssertionError("esperava ValueError")


def test_provider_config_rejects_both_env_and_secret() -> None:
    """Provedor com ambos env_var e secret_ref deve falhar."""
    try:
        ProviderConfig(
            id="x", kind="openai", env_var="FOO_KEY", secret_ref="vault://x"
        )
    except ValueError as exc:
        assert "only one of env_var or secret_ref" in str(exc)
    else:
        raise AssertionError("esperava ValueError")


def test_provider_config_valid_with_env() -> None:
    """Provedor válido com apenas env_var."""
    p = ProviderConfig(id="p1", kind="openai", env_var="FOO_KEY")
    assert p.id == "p1"
    assert p.kind == "openai"
    assert p.discovery_enabled is False


def test_provider_config_rejects_sensitive_extra_key() -> None:
    """extra com chave de credencial sensível deve ser rejeitado."""
    try:
        ProviderConfig(id="p1", kind="openai", env_var="FOO_KEY", extra={"api_key": "secret"})
    except ValueError as exc:
        assert "api_key" in str(exc)
        assert "env_var or secret_ref" in str(exc)
    else:
        raise AssertionError("esperava ValueError")


def test_provider_config_rejects_apikey_extra_key() -> None:
    """extra com 'apikey' deve ser rejeitado (case-insensitive)."""
    try:
        ProviderConfig(id="p1", kind="openai", env_var="FOO_KEY", extra={"apikey": "secret"})
    except ValueError as exc:
        assert "apikey" in str(exc)
    else:
        raise AssertionError("esperava ValueError")


def test_provider_config_extra_non_secret_ok() -> None:
    """extra com chaves não-sensíveis deve ser aceito."""
    p = ProviderConfig(id="p1", kind="openai", env_var="FOO_KEY", extra={"timeout": 30})
    assert p.extra == {"timeout": 30}


def test_provider_catalog_by_id_and_kind() -> None:
    """Catálogo busca por id e kind."""
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(id="p1", kind="openai", env_var="A"),
            ProviderConfig(id="p2", kind="openrouter", env_var="B"),
            ProviderConfig(id="p3", kind="openai", env_var="C"),
        )
    )
    assert catalog.by_id("p2") is not None
    assert catalog.by_id("p2").kind == "openrouter"
    assert catalog.by_id("nonexistent") is None
    openai_providers = catalog.by_kind("openai")
    assert len(openai_providers) == 2
    assert catalog.discovery_enabled_ids() == ()


def test_provider_catalog_discovery_enabled() -> None:
    """Catálogo filtra provedores com discovery_enabled=True."""
    catalog = ProviderCatalog(
        providers=(
            ProviderConfig(id="p1", kind="openai", env_var="A", discovery_enabled=True),
            ProviderConfig(id="p2", kind="openrouter", env_var="B"),
            ProviderConfig(id="p3", kind="litellm", env_var="C", discovery_enabled=True),
        )
    )
    assert catalog.discovery_enabled_ids() == ("p1", "p3")


def test_load_providers_builds_catalog() -> None:
    """load_providers constrói catálogo a partir de dicionários."""
    catalog = load_providers(
        [
            {"id": "p1", "kind": "openai", "env_var": "A"},
            {"id": "p2", "kind": "openrouter", "env_var": "B", "discovery_enabled": True},
        ]
    )
    assert len(catalog.providers) == 2
    assert catalog.by_id("p1").kind == "openai"
    assert catalog.by_id("p2").discovery_enabled is True


def test_load_providers_rejects_sensitive_extra() -> None:
    """load_providers rejeita configs com credenciais em extra."""
    try:
        load_providers(
            [
                {
                    "id": "p1",
                    "kind": "openai",
                    "env_var": "A",
                    "extra": {"api_key": "sk-123"},
                }
            ]
        )
    except ValueError as exc:
        assert "api_key" in str(exc)
    else:
        raise AssertionError("esperava ValueError")
