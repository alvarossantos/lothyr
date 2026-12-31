"""Presets declarativos de provedores de modelo.

Perfis pré-configurados para provedores conhecidos (openai, openrouter,
litellm), desacoplados dos adapters de agente (Codex/OpenCode/Antigravity).
Cada preset é um dicionário pronto para ser injetado via
:func:`lothyr_ai.providers.config.load_providers`.

Nenhum preset habilita descoberta automática (``discovery_enabled=False`` por
padrão) e nenhum armazena credenciais brutas: apenas referências de variável de
ambiente ou secret store.
"""

from __future__ import annotations

from typing import Any


def openai_preset(env_var: str = "OPENAI_API_KEY") -> dict[str, Any]:
    """Preset para OpenAI API.

    Descobrimento desabilitado por padrão; credencial via variável de ambiente.
    """
    return {
        "id": "openai",
        "kind": "openai",
        "base_url": "https://api.openai.com/v1",
        "discovery_enabled": False,
        "env_var": env_var,
        "extra": {},
    }


def openrouter_preset(env_var: str = "OPENROUTER_API_KEY") -> dict[str, Any]:
    """Preset para OpenRouter API.

    Descobrimento desabilitado por padrão; credencial via variável de ambiente.
    """
    return {
        "id": "openrouter",
        "kind": "openrouter",
        "base_url": "https://openrouter.ai/api/v1",
        "discovery_enabled": False,
        "env_var": env_var,
        "extra": {},
    }


def litellm_preset(env_var: str = "LITELLM_API_KEY") -> dict[str, Any]:
    """Preset para LiteLLM proxy.

    Descobrimento desabilitado por padrão; credencial via variável de ambiente.
    """
    return {
        "id": "litellm",
        "kind": "litellm",
        "base_url": "http://localhost:4000",
        "discovery_enabled": False,
        "env_var": env_var,
        "extra": {},
    }


ALL_PRESETS: dict[str, dict[str, Any]] = {
    "openai": openai_preset(),
    "openrouter": openrouter_preset(),
    "litellm": litellm_preset(),
}


def available_presets() -> tuple[str, ...]:
    """Retorna os ids de todos os presets disponíveis."""
    return tuple(ALL_PRESETS.keys())
