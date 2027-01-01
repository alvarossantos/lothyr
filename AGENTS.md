# AGENTS.md — Padrão de Issues e PRs (LOTHYR)

Este documento define o padrão de abertura de Issues e Pull Requests no repositório LOTHYR.

## Issues

### Quando abrir uma Issue

- Bug: comportamento inesperado, falha de tela, erro de validação, vazamento de credenciais, problema de rede inesperado.
- Feature: nova página da UI, novo provider, novo servidor MCP, nova funcionalidade de sessão.
- Refactor: divisão de `main_window.py`, mudança de tema, melhoria de acessibilidade.
- Chore: atualização de dependências, correção de CI, limpeza de stashes/worktrees.

### Modelo de Issue

```markdown
## Título

Descrição curta e objetiva do problema ou funcionalidade.

### Contexto

Onde acontece, em que arquivo, versão do Python, versão do PySide6.

### Passos para reproduzir (se for bug)

1. ...
2. ...
3. ...

### Resultado esperado

...

### Resultado atual

...

### Critérios de aceite

- [ ] ...
- [ ] ...
```

## Pull Requests

### Quando abrir uma PR

Sempre que houver alteração de código, teste, documentação ou configuração. Cada PR deve cobrir **um escopo curto e bem definido** — não misture assuntos distintos na mesma PR.

### Modelo de PR

```markdown
## Resumo

O que esta PR faz e por que.

### Mudanças

- Arquivo X: ...
- Arquivo Y: ...

### Testes

- [ ] `pytest -q tests/` passa
- [ ] `ruff check src/ tests/` passa
- [ ] Testes novos adicionados/cobrem o escopo

### Checklist de segurança

- [ ] Nenhuma credencial bruta em argv ou logs
- [ ] Credenciais usam `env_var` / `secret_ref` (nunca literais em `extra`)
- [ ] `discovery_enabled=False` por padrão
- [ ] Zero rede nos testes (`enabled=False` no `HermesGatewayClient`)
```

### Regras de merge

1. A `main` deve estar limpa (`git status --short` vazio).
2. Todos os testes devem passar: `pytest -q tests/` (0 falhas, 0 skips).
3. `ruff check src/ tests/ scripts/` deve passar sem erros.
4. A PR deve ser mergeada com `git merge --no-ff` para preservar o histórico.
5. Nenhum push direto na `main` — sempre via PR e merge.

### Convenções de commit

- `feat(ui): ...` — nova funcionalidade de interface
- `feat(providers): ...` — novo provider ou mudança de configuração
- `feat(mcp): ...` — mudança de governança MCP
- `fix(ui): ...` — correção de bug na UI
- `fix(integrations): ...` — correção de integração externa
- `docs(...): ...` — mudança de documentação
- `test(...): ...` — apenas testes
- `chore(...): ...` — manutenção, dependências, CI

### Padrões de código

- Python 3.11+
- `ruff` com `line-length = 100`, `target-version = "py311"`
- Testes usam `tmp_path` para isolamento de vault (nunca grava em `~/.config/lothyr/vault`)
- Zero rede nos testes: transportes injetáveis (fakes) para Hermes Gateway e QuietBridge
- `HermesGatewayConfig(enabled=False)` por padrão — zero rede sem opt-in explícito
