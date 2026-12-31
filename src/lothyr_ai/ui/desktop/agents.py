"""Agent profile loader and persistence for LOTHYR desktop UI."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class AgentProfile:
    """User-configurable agent persona."""

    id: str
    name: str
    role: str
    system_prompt: str


DEFAULT_AGENTS: tuple[AgentProfile, ...] = (
    AgentProfile(
        id="arquiteto",
        name="Arquiteto",
        role="planeja e coordena soluções",
        system_prompt="Você é um arquiteto de software pragmático. Planeje com clareza antes de alterar código.",
    ),
    AgentProfile(
        id="programador",
        name="Programador",
        role="escreve e refatora código",
        system_prompt="Você é um engenheiro de software focado em código limpo, tipado e enxuto.",
    ),
    AgentProfile(
        id="revisor",
        name="Revisor",
        role="revisa código, riscos e testes",
        system_prompt="Você é um revisor técnico criterioso. Aponte bugs, edge cases e melhorias objetivas.",
    ),
)


def agents_config_path() -> Path:
    """Return the XDG path for the user's agents.json file."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "lothyr" / "agents.json"


def load_agents() -> list[AgentProfile]:
    """Load agent profiles from disk, seeding defaults if missing."""
    path = agents_config_path()
    if not path.exists():
        save_agents(list(DEFAULT_AGENTS))
        return list(DEFAULT_AGENTS)

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return list(DEFAULT_AGENTS)
        parsed: list[AgentProfile] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            aid = item.get("id")
            name = item.get("name")
            role = item.get("role", "")
            prompt = item.get("system_prompt", "")
            if isinstance(aid, str) and aid.strip() and isinstance(name, str) and name.strip():
                parsed.append(
                    AgentProfile(
                        id=aid.strip(),
                        name=name.strip(),
                        role=role if isinstance(role, str) else "",
                        system_prompt=prompt if isinstance(prompt, str) else "",
                    )
                )
        return parsed or list(DEFAULT_AGENTS)
    except (OSError, ValueError, TypeError):
        return list(DEFAULT_AGENTS)


def save_agents(agents: list[AgentProfile]) -> None:
    """Persist agent profiles to ~/.config/lothyr/agents.json."""
    path = agents_config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = [asdict(agent) for agent in agents]
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass
