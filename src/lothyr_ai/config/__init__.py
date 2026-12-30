"""Resolução de diretórios XDG e carregamento/gravação de configuração segura."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Chaves que nunca devem ser armazenadas na configuração da aplicação.
# A gestão de autenticação e credenciais fica isolada para fases posteriores.
CREDENTIAL_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "api-secret",
        "api_secret",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "password",
        "passwd",
        "oauth_token",
        "client_secret",
        "private_key",
        "credentials",
    }
)


# Esquema explícito de campos permitidos em AppSettings.
# Qualquer campo fora desta lista é rejeitado ao carregar/persistir.
PERMITTED_FIELDS = frozenset({"app_name", "version"})


@dataclass(frozen=True)
class XDGDirs:
    """Diretórios XDG resolvidos para a aplicação lothyr."""

    config: Path
    data: Path
    cache: Path


def resolve_xdg_dirs(app_name: str = "lothyr") -> XDGDirs:
    """Resolve os diretórios XDG respeitando variáveis de ambiente.

    Padrões:
      - $XDG_CONFIG_HOME/lothyr  (~/.config/lothyr)
      - $XDG_DATA_HOME/lothyr    (~/.local/share/lothyr)
      - $XDG_CACHE_HOME/lothyr   (~/.cache/lothyr)

    Variáveis vazias ou caminhos relativos são rejeitadas em favor do padrão,
    evitando gravação acidental no diretório de trabalho corrente.
    """
    def _resolve(env_var: str, default_base: Path) -> Path:
        raw = os.environ.get(env_var, "")
        if not raw or not raw.strip():
            return default_base / app_name
        path = Path(raw)
        if not path.is_absolute():
            return default_base / app_name
        return path / app_name

    return XDGDirs(
        config=_resolve("XDG_CONFIG_HOME", Path.home() / ".config"),
        data=_resolve("XDG_DATA_HOME", Path.home() / ".local/share"),
        cache=_resolve("XDG_CACHE_HOME", Path.home() / ".cache"),
    )


CONFIG_FILE_NAME = "config.json"
DIR_MODE = 0o700
FILE_MODE = 0o600


def config_path(xdg: XDGDirs | None = None) -> Path:
    """Retorna o caminho completo do arquivo de configuração."""
    dirs = xdg or resolve_xdg_dirs()
    return dirs.config / CONFIG_FILE_NAME


@dataclass
class AppSettings:
    """Configurações da aplicação (sem credenciais).

    Campos permitidos: app_name, version.
    Campos desconhecidos são rejeitados ao carregar/persistir.
    """

    app_name: str = "lothyr-ai"
    version: str = "0.1.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "app_name": self.app_name,
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        """Constrói AppSettings a partir de um dicionário, aplicando esquema explícito.

        Regras:
        - Apenas campos em PERMITTED_FIELDS são aceitos.
        - app_name e version devem ser strings não vazias.
        - Campos desconhecidos causam exceção TypeError.
        """
        if not isinstance(data, dict):
            raise TypeError("dados de configuração devem ser um objeto JSON")

        unknown = set(data.keys()) - PERMITTED_FIELDS
        if unknown:
            raise TypeError(
                f"campos não permitidos na configuração: {sorted(unknown)}"
            )

        app_name = data.get("app_name", "lothyr-ai")
        if not isinstance(app_name, str) or not app_name.strip():
            raise TypeError("campo 'app_name' deve ser uma string não vazia")

        version = data.get("version", "0.1.0")
        if not isinstance(version, str) or not version.strip():
            raise TypeError("campo 'version' deve ser uma string não vazia")

        return cls(
            app_name=app_name.strip(),
            version=version.strip(),
        )


@dataclass
class LoadResult:
    """Resultado do carregamento de configurações.

    Atributos:
        settings: Configurações carregadas (padrões se houver falha).
        loaded_from_file: True se foi lido de um arquivo válido.
        fallback_reason: Motivo do fallback para padrões (None se carregado com sucesso).
    """

    settings: AppSettings
    loaded_from_file: bool
    fallback_reason: str | None


def load_settings(xdg: XDGDirs | None = None) -> LoadResult:
    """Carrega configurações do arquivo XDG.

    Retorna configurações padrão se o arquivo não existir ou for inválido,
    com indicação clara do motivo do fallback.
    Nunca levanta exceção por arquivo ausente ou malformado.
    """
    path = config_path(xdg)
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return LoadResult(
                settings=AppSettings(),
                loaded_from_file=False,
                fallback_reason="conteúdo não é um objeto JSON",
            )
        return LoadResult(
            settings=AppSettings.from_dict(data),
            loaded_from_file=True,
            fallback_reason=None,
        )
    except FileNotFoundError:
        return LoadResult(
            settings=AppSettings(),
            loaded_from_file=False,
            fallback_reason="arquivo não encontrado",
        )
    except (json.JSONDecodeError, TypeError) as exc:
        return LoadResult(
            settings=AppSettings(),
            loaded_from_file=False,
            fallback_reason=f"configuração inválida: {exc}",
        )
    except OSError as exc:
        return LoadResult(
            settings=AppSettings(),
            loaded_from_file=False,
            fallback_reason=f"erro de E/S: {exc}",
        )


def _restrict_permissions(path: Path, mode: int) -> None:
    """Aplica permissões restritas a um caminho do sistema de arquivos."""
    try:
        os.chmod(path, mode)
    except OSError:
        # Em sistemas de arquivos que não suportam chmod, ignorar silenciosamente.
        pass


def save_settings(settings: AppSettings, xdg: XDGDirs | None = None) -> None:
    """Grava configurações no arquivo XDG de forma atômica e com permissões restritas.

    - Cria o diretório de configuração com modo 0o700 se não existir.
    - Grava em arquivo temporário no mesmo diretório e renomeia (atomicidade).
    - Aplica modo 0o600 ao arquivo final.
    - Nunca grava credenciais (o esquema explícito não permite campos arbitrários).
    """
    dirs = xdg or resolve_xdg_dirs()
    dirs.config.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    _restrict_permissions(dirs.config, DIR_MODE)

    path = config_path(dirs)
    cleaned = AppSettings.from_dict(settings.to_dict())

    # Gravação atômica: arquivo temporário no mesmo diretório, depois replace.
    fd, tmp_name = tempfile.mkstemp(
        dir=dirs.config, prefix=".config.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cleaned.to_dict(), f, indent=2, ensure_ascii=False)
        _restrict_permissions(Path(tmp_name), FILE_MODE)
        os.replace(tmp_name, path)
    except BaseException:
        # Limpa o temporário se algo der errado antes do replace.
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    _restrict_permissions(path, FILE_MODE)
