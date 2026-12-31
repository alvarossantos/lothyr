# Decisão ADR-0005: Hermes como modo separado (não AgentDefinition ACP)

## Contexto

O Hermes Agent (`command -v hermes` →
`/home/alvaro/.hermes/installs/.../venv/bin/hermes`, v2026.9.24) roda como
serviço/gateway do usuário (`systemctl --user`:
`hermes-gateway.service`, `app-com.nousresearch.hermes-*.scope`), não como um
subprocesso ACP/stdio simples como Codex (`codex app-server --stdio`),
OpenCode (`opencode acp`) ou Antigravity (`agy acp`).

O Hermes expõe:
- `gateway` — mensaging gateway management
- `proxy` — proxy OpenAI-compatible para provedores OAuth
- `codex-runtime` — gerenciamento de runtime do codex app-server
- `chat`, `model`, `moa`, `fallback`, `worktree`, `browser`, `secrets`,
  `egress`, `migrate`, `browser`, `whatsapp`, `slack`, `send`, `logout`
- Binários relacionados: `hermes-acp`, `hermes-agent`, `browser-harness-mcp`,
  `uvicorn`, `fastapi`

## Decisão

O Hermes **não** será registrado como `AgentDefinition` em
`src/lothyr_ai/agents/defaults.py`. Não é um subprocesso ACP gerenciado
pelo `AgentManager` (ciclo de vida: iniciar/parar subprocesso, conectar
JSON-RPC, encerrar). É um ecossistema independente com gateway, desktop
(Electron) e proxy próprios.

Se `hermes-acp` se tornar relevante sob demanda, deve entrar como um
**bridge/cliente dedicado**, não como um `AgentManager`-managed subprocess.

## Consequências

- `defaults.py` registra apenas `Codex`, `OpenCode` e `Antigravity` como
  adaptadores nativos ACP.
- O Hermes permanece como integração externa/gateway, fora do ciclo de
  vida do `AgentManager`.
- Não há `AgentId.HERMES` nem `launch_args` para Hermes no momento.

## Data

2026-12-31
