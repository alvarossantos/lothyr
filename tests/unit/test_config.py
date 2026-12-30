"""Testes para configuração XDG (usando diretórios temporários)."""

import json
import stat
from pathlib import Path

import pytest

from lothyr_ai.config import (
    CREDENTIAL_KEYS,
    AppSettings,
    LoadResult,
    XDGDirs,
    config_path,
    load_settings,
    resolve_xdg_dirs,
    save_settings,
)


@pytest.fixture
def tmp_xdg(tmp_path: Path) -> XDGDirs:
    """Diretórios XDG temporários isolados."""
    return XDGDirs(
        config=tmp_path / "config",
        data=tmp_path / "data",
        cache=tmp_path / "cache",
    )


def test_resolve_xdg_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    dirs = resolve_xdg_dirs()
    assert dirs.config == tmp_path / "home" / ".config" / "lothyr"
    assert dirs.data == tmp_path / "home" / ".local/share" / "lothyr"
    assert dirs.cache == tmp_path / "home" / ".cache" / "lothyr"


def test_resolve_xdg_respects_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "dat"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cch"))

    dirs = resolve_xdg_dirs()
    assert dirs.config == tmp_path / "cfg" / "lothyr"
    assert dirs.data == tmp_path / "dat" / "lothyr"
    assert dirs.cache == tmp_path / "cch" / "lothyr"


def test_resolve_xdg_rejects_empty_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    monkeypatch.setenv("XDG_DATA_HOME", "")
    monkeypatch.setenv("XDG_CACHE_HOME", "")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    dirs = resolve_xdg_dirs()
    assert dirs.config == tmp_path / "home" / ".config" / "lothyr"
    assert dirs.data == tmp_path / "home" / ".local/share" / "lothyr"
    assert dirs.cache == tmp_path / "home" / ".cache" / "lothyr"


def test_resolve_xdg_rejects_relative_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("XDG_CONFIG_HOME", "relativo/config")
    monkeypatch.setenv("XDG_DATA_HOME", "relativo/dat")
    monkeypatch.setenv("XDG_CACHE_HOME", "relativo/cch")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    dirs = resolve_xdg_dirs()
    assert dirs.config == tmp_path / "home" / ".config" / "lothyr"
    assert dirs.data == tmp_path / "home" / ".local/share" / "lothyr"
    assert dirs.cache == tmp_path / "home" / ".cache" / "lothyr"


def test_load_settings_missing_file_returns_defaults(tmp_xdg: XDGDirs):
    result = load_settings(tmp_xdg)
    assert isinstance(result, LoadResult)
    assert result.loaded_from_file is False
    assert result.fallback_reason == "arquivo não encontrado"
    assert result.settings.app_name == "lothyr-ai"


def test_load_settings_invalid_json_returns_defaults(tmp_xdg: XDGDirs):
    cfg_file = config_path(tmp_xdg)
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text("not valid json", encoding="utf-8")

    result = load_settings(tmp_xdg)
    assert result.loaded_from_file is False
    assert result.fallback_reason is not None
    assert "configuração inválida" in result.fallback_reason
    assert result.settings.app_name == "lothyr-ai"


def test_load_settings_non_dict_returns_defaults(tmp_xdg: XDGDirs):
    cfg_file = config_path(tmp_xdg)
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text("[1, 2, 3]", encoding="utf-8")

    result = load_settings(tmp_xdg)
    assert result.loaded_from_file is False
    assert result.fallback_reason == "conteúdo não é um objeto JSON"
    assert result.settings.app_name == "lothyr-ai"


def test_save_and_load_settings_roundtrip(tmp_xdg: XDGDirs):
    settings = AppSettings(app_name="test-app", version="2.0.0")
    save_settings(settings, tmp_xdg)

    cfg_file = config_path(tmp_xdg)
    assert cfg_file.exists()

    result = load_settings(tmp_xdg)
    assert result.loaded_from_file is True
    assert result.fallback_reason is None
    assert result.settings.app_name == "test-app"
    assert result.settings.version == "2.0.0"


def test_save_settings_creates_directory(tmp_xdg: XDGDirs):
    settings = AppSettings()
    save_settings(settings, tmp_xdg)
    assert tmp_xdg.config.is_dir()


def test_config_path_is_under_xdg_config(tmp_xdg: XDGDirs):
    path = config_path(tmp_xdg)
    assert path.parent == tmp_xdg.config
    assert path.name == "config.json"


def test_save_settings_file_permissions_0600(tmp_xdg: XDGDirs):
    settings = AppSettings()
    save_settings(settings, tmp_xdg)

    cfg_file = config_path(tmp_xdg)
    mode = stat.S_IMODE(cfg_file.stat().st_mode)
    assert mode == 0o600, f"esperado 0o600, obtido {oct(mode)}"


def test_save_settings_directory_permissions_0700(tmp_xdg: XDGDirs):
    settings = AppSettings()
    save_settings(settings, tmp_xdg)

    mode = stat.S_IMODE(tmp_xdg.config.stat().st_mode)
    assert mode == 0o700, f"esperado 0o700, obtido {oct(mode)}"


def test_credential_keys_frozenset_contains_expected():
    assert "api_key" in CREDENTIAL_KEYS
    assert "access_token" in CREDENTIAL_KEYS
    assert "password" in CREDENTIAL_KEYS
    assert "oauth_token" in CREDENTIAL_KEYS
    assert "private_key" in CREDENTIAL_KEYS


# --- Testes de endurecimento (F1-T02.1) ---

def test_from_dict_rejects_unknown_fields():
    """Campos fora do esquema explícito são rejeitados."""
    data = {
        "app_name": "test-app",
        "version": "0.1.0",
        "chave_desconhecida": "qualquer_coisa",
    }
    with pytest.raises(TypeError, match="campos não permitidos"):
        AppSettings.from_dict(data)


def test_from_dict_rejects_extra_field():
    """O campo extra não é mais permitido no esquema persistente."""
    data = {
        "app_name": "test-app",
        "version": "0.1.0",
        "extra": {"chave": "valor"},
    }
    with pytest.raises(TypeError, match="campos não permitidos"):
        AppSettings.from_dict(data)


def test_from_dict_rejects_minha_chave_secreta():
    """Chave desconhecida dentro de raiz é rejeitada (sem depender de CREDENTIAL_KEYS)."""
    data = {
        "app_name": "test-app",
        "version": "0.1.0",
        "minha_chave_secreta": "secret123",
    }
    with pytest.raises(TypeError, match="campos não permitidos"):
        AppSettings.from_dict(data)


def test_from_dict_accepts_only_app_name_and_version():
    """Apenas app_name e version são aceitos."""
    settings = AppSettings.from_dict({"app_name": "meu-app", "version": "1.2.3"})
    assert settings.app_name == "meu-app"
    assert settings.version == "1.2.3"


def test_from_dict_rejects_empty_app_name():
    """app_name vazio é rejeitado."""
    data = {
        "app_name": "",
        "version": "0.1.0",
    }
    with pytest.raises(TypeError, match="app_name.*não vazia"):
        AppSettings.from_dict(data)


def test_from_dict_rejects_empty_version():
    """version vazio é rejeitado."""
    data = {
        "app_name": "test-app",
        "version": "",
    }
    with pytest.raises(TypeError, match="version.*não vazia"):
        AppSettings.from_dict(data)


def test_load_settings_unknown_field_falls_back(tmp_xdg: XDGDirs):
    """Arquivo com campo desconhecido resulta em fallback com motivo claro."""
    cfg_file = config_path(tmp_xdg)
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(
        json.dumps({"app_name": "x", "version": "1", "invalido": 1}),
        encoding="utf-8",
    )

    result = load_settings(tmp_xdg)
    assert result.loaded_from_file is False
    assert result.fallback_reason is not None
    assert "não permitidos" in result.fallback_reason
    assert result.settings.app_name == "lothyr-ai"
