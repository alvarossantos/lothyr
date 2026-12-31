"""Testes para presets de provedores."""

from lothyr_ai.providers.presets import (
    ALL_PRESETS,
    available_presets,
    litellm_preset,
    openai_preset,
    openrouter_preset,
)


def test_openai_preset_defaults() -> None:
    """Preset OpenAI usa schema e defaults esperados."""
    p = openai_preset()
    assert p["id"] == "openai"
    assert p["kind"] == "openai"
    assert p["base_url"] == "https://api.openai.com/v1"
    assert p["discovery_enabled"] is False
    assert p["env_var"] == "OPENAI_API_KEY"
    assert p["extra"] == {}


def test_openrouter_preset_defaults() -> None:
    """Preset OpenRouter usa schema e defaults esperados."""
    p = openrouter_preset()
    assert p["id"] == "openrouter"
    assert p["kind"] == "openrouter"
    assert p["base_url"] == "https://openrouter.ai/api/v1"
    assert p["discovery_enabled"] is False
    assert p["env_var"] == "OPENROUTER_API_KEY"
    assert p["extra"] == {}


def test_litellm_preset_defaults() -> None:
    """Preset LiteLLM usa schema e defaults esperados."""
    p = litellm_preset()
    assert p["id"] == "litellm"
    assert p["kind"] == "litellm"
    assert p["base_url"] == "http://localhost:4000"
    assert p["discovery_enabled"] is False
    assert p["env_var"] == "LITELLM_API_KEY"
    assert p["extra"] == {}


def test_all_presets_has_expected_keys() -> None:
    """ALL_PRESETS contém os três presets esperados."""
    assert set(ALL_PRESETS.keys()) == {"openai", "openrouter", "litellm"}
    assert ALL_PRESETS["openai"]["id"] == "openai"
    assert ALL_PRESETS["openrouter"]["id"] == "openrouter"
    assert ALL_PRESETS["litellm"]["id"] == "litellm"


def test_available_presets_returns_tuple() -> None:
    """available_presets retorna tuple de ids."""
    ids = available_presets()
    assert isinstance(ids, tuple)
    assert set(ids) == {"openai", "openrouter", "litellm"}


def test_presets_have_no_discovery_enabled() -> None:
    """Nenhum preset habilita descoberta automática por padrão."""
    for p in ALL_PRESETS.values():
        assert p["discovery_enabled"] is False


def test_presets_have_no_secret_in_extra() -> None:
    """Nenhum preset armazena credencial em extra."""
    for p in ALL_PRESETS.values():
        assert p["extra"] == {}
        assert "api_key" not in p.get("extra", {})
        assert "secret" not in p.get("extra", {})
        assert "token" not in p.get("extra", {})
