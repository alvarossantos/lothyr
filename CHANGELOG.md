# Changelog — LOTHYR

## [v1.1.0] — 2027-01-01

Pós-release v1.0.0: paridade de estados vazios, telemetria mascarada do
Hermes Gateway, isolamento de vault e acessibilidade, refinamento de
contraste e regeneração de capturas offscreen.

### HEAD: `b91c169` — Merge style/039-contrast-and-empty-states

### Validação final
- **Testes:** 622 passing, 0 failures, 0 skips
- **Ruff:** All checks passed
- **Branches:** apenas `main`
- **Árvore:** limpa
- **CI:** `.github/workflows/ci.yml` ativo (ruff + pytest + screenshot automation + secret scan)
- **Tags:** `v1.1.0` publicada

---

## PR 039 — style/039-contrast-and-empty-states (`02fa089`)

Refinamento de contraste e estados vazios.

### Mudanças
- Logo LOTHYR: cor de `border_strong` para `accent` (maior contraste)
- Screenshots regenerados em `docs/screenshots/` com `QT_QPA_PLATFORM=offscreen`

---

## PR 038 — feat/038-vault-isolation-and-a11y (`aad2d13`)

Isolamento de vault e acessibilidade na UI.

### Mudanças
- `KnowledgeView.open_note()`: valida isolamento do `vault_dir`, bloqueia
  caminhos fora do diretório permitido (zero-vaza para XDG real)
- `KnowledgeView.reset_state()`: limpa estado ao sair da aba
- `MainWindow`: `setFocusPolicy(StrongFocus)` + `accessibleName`/
  `accessibleDescription` nos botões da barra lateral
- `MainWindow`: atalhos `Alt+1`..`Alt+N` para navegar entre views
- `MainWindow`: ordem de tabulação sequencial (`setTabOrder`)

### Novos testes (10)
- `open_note` bloqueia caminhos fora do vault
- `MemoryGraphPanel` usa `vault_dir` injetado, não XDG real
- `TerminalPanel` aceita `cwd` isolado em `tmp_path`
- `BrowserPanel` não faz chamadas de rede
- Botões da sidebar têm `StrongFocus` e nomes acessíveis
- Ordem de tabulação sequencial
- Atalhos `Alt+1`..`Alt+N` registrados
- `reset_state` preserva estado limpo na troca de abas
- Zero rede na troca de abas (opt-in respeitado)

---

## PR 037 — feat/037-cross-panel-navigation (`83e2cc6`)

Navegação cruzada entre telas do Figma.

### Mudanças
- `MemoryGraphPanel`: signal `note_selected(str)` + método `select_note()`
- `PermissionCard`: signal `decision_recorded(str, str)` emitido em
  approve/reject/timeout
- `TerminalPanel`: signal `cwd_changed(Path)` + propriedade pública `cwd`
- `KnowledgeView`: método `open_note(path)` para abrir nota específica
- `ApprovalsView`: método `record_decision(action_id, decision)` para
  histórico
- `MainWindow`: conecta os 3 sinais aos handlers de navegação cruzada
  * MemoryGraph → KnowledgeView (foca view e tenta abrir nota)
  * PermissionCard → ApprovalsView (registra decisão no histórico)
  * TerminalPanel → MainWindow (sincroniza cwd do workspace)

### Novos testes (10)
- MemoryGraphPanel emite `note_selected`
- PermissionCard emite `decision_recorded`
- ApprovalsView `record_decision` atualiza status
- TerminalPanel emite `cwd_changed`
- MainWindow: seleção de nó foca KnowledgeView
- MainWindow: decisão de permissão reflete em ApprovalsView
- MainWindow: mudança de cwd sincroniza workspace
- Navegação cruzada não dispara chamadas de rede

---

## PR 036 — feat/036-wire-figma-panels-and-vault-isolation (`1f1c010`)

Conectar painéis do Figma aos motores reais + isolamento de vault.

### Mudanças
- `PermissionCard`: conecta ao `ApprovalController` (aprovar/rejeitar via
  `adapter.respond_approval()`) com fallback para callbacks diretos
- `MemoryGraphPanel`: aceita `vault_dir` para isolamento em testes
- `TerminalPanel`: aceita `cwd`, executa via `ShellWorker` em background
- `MainWindow`: cria `ApprovalController`, passa `vault_dir`/`cwd` para
  os painéis

### Novos testes (8)
- `ApprovalController`: registro e recuperação de adapters por `agent_id`
- `ApprovalController.available_agents()`
- `PermissionCard` fallback para callback direto sem controller
- `MemoryGraphPanel` aceita `vault_dir`
- `TerminalPanel` aceita `cwd`
- `BrowserPanel.load_url()`
- `MemoryGraphPanel` default `vault_dir=None`
- `TerminalPanel` default `cwd=None`

---

## PR 035 — feat/035-figma-screens (`0b5fcdd`)

Telas do Figma: cartão de permissão, grafo de memória, navegador e
terminal.

### Módulos criados
- `src/lothyr_ai/ui/desktop/permission_card.py`: cartão de permissão com
  aprovar/rejeitar, timeout automático
- `src/lothyr_ai/ui/desktop/memory_graph.py`: grafo de notas do vault com
  layout circular
- `src/lothyr_ai/ui/desktop/browser_panel.py`: navegador integrado com
  barra de endereço
- `src/lothyr_ai/ui/desktop/terminal_panel.py`: terminal integrado com
  histórico de comandos

### Wiring na MainWindow
- As 4 telas adicionadas ao `QStackedWidget` (12 views totais)
- Botões na barra lateral nomeada
- Teste de wiring atualizado para 12 views

---

## PR 034 — refactor/034-mainwindow-visual-polish (`3b15b49`)

Barra lateral nomeada, contraste do logo e estado vazio do chat.

### Mudanças
- Substituir barra superior de 8 ícones por barra lateral nomeada
  (vertical) com rótulos: Sessão atual, Histórico, Pesquisar,
  Automações, Base de Conhecimento, Aprovações, Gateway, Provedores,
  Governança MCP, Permissão, Memória, Navegador, Terminal
- Melhorar contraste do logo LOTHYR (branco, negrito, 32px)
- Adicionar estado vazio do chat com ícone, título e subtítulo
- Mostrar/esconder estado vazio ao enviar/remover mensagens

---

## PR 033 — refactor/033-mainwindow-module-wiring (`b5f3af3`)

Conectar módulos extraídos na MainWindow.

### Mudanças
- Substituir construção inline do compositor com `ChatComposer.build()`
- Substituir construção inline da sidebar com `build_sidebar(self)`
- Substituir construção inline do painel direito com
  `build_right_panel(self)`
- Delegar `_send_message`, `_on_prompt_changed`,
  `_populate_slash_completions`, `_populate_at_completions`,
  `_apply_completion_item`, `_run_shell_command`,
  `_on_shell_output_ready`, `_on_sources_ready`, `_on_delta`,
  `_on_finished`, `_on_cancelled`, `_on_failed`, `_cancel_turn`,
  `_copy_raw_text`, `_insert_message_bubble`, `_clear_message_bubbles`
  para `ChatComposer`
- Preservar isolamento `vault_dir`/`tmp_path` e comportamento
  opt-in/zero-rede

---

## PR 032 — refactor/032-mainwindow-modularization-and-ui (`872fe4f`)

Extrair diálogos, compositor e painéis do `main_window.py`.

### Módulos criados
- `dialogs.py`: `ModelPickerPopup`, `ProjectPickerDialog`,
  `SearchSessionsDialog`, `CreateAutomationDialog`
- `compositor.py`: `ChatComposer` com prompt handling, send/cancel,
  shell command, renderização de bolhas de mensagem
- `panels.py`: `build_sidebar()` e `build_right_panel()` helpers

---

## PR 031 — fix/031-approvals-and-agents (`4b9a6a8`)

Conectar aprovações da UI aos adapters de agente via `ApprovalController`.

### Mudanças
- `ApprovalController`: media decisões de aprovação entre `ApprovalsView`
  e adapters de agente (Codex/OpenCode/Antigravity) via
  `respond_approval()`
- `ApprovalsView`: aceita `approval_controller` + `default_agent_id`;
  chama `adapter.respond_approval()` primeiro, cai de volta para
  `QuietBridge` CLI

### Novos testes (7)
- Adapter `respond_approval` exposto com signature correta
- `ApprovalResponse` tipado
- Sanitização de decisão
- Todos os adapters têm `approval_handling` capability

---

## PR 030 — refactor/030-mainwindow-modularization-and-ui (`d2e3574`)

Extrair `MessageBubble` para módulo próprio.

### Mudanças
- Extrair classe `MessageBubble` de `main_window.py` para
  `message_bubble.py`
- Atualizar imports para usar o novo módulo
- Sem mudanças comportamentais; pura organização de código

---

## PR 029 — fix/029-approvals-and-agent-wiring (`9173838`)

Sessão do agente mantida viva entre turnos + `cwd` passado para
`open_agent_session`.

### Mudanças
- `TurnWorker`: aceita parâmetro `cwd` e passa para `open_agent_session`
- `TurnWorker`: mantém `ConnectedAgentSession` vivo entre turnos via
  `self._connected`
- `TurnWorker`: adiciona `update_query()` para reusar worker em novas
  queries
- `TurnWorker`: substitui `len(prompt)/160` por estimativa real de
  tokens
- `TurnWorker`: adiciona `ShellWorker` para execução de shell em
  background
- `MainWindow`: passa `self._workspace_dir` como `cwd` para `TurnWorker`
- `MainWindow`: passa `reasoning=self._current_reasoning` para
  `TurnWorker`
- `MainWindow`: persiste `ConnectedAgentSession` entre mensagens via
  `_connected_session`
- `MainWindow`: move execução de comando shell para `ShellWorker`
  thread
- `MainWindow`: persiste sessão do worker via `_persist_worker_session`
  no finish

---

## PR 028 — fix/028-session-and-cwd (`5d843f1`)

Mesmo escopo da PR 029 (consolidado).

---

## PR 027 — fix/027-deps-and-ci (`e4ff2a9`)

Dependências, CI e arquivos base.

### Mudanças
- `pyproject.toml`: adicionar `textual>=0.80` e `rich>=13.0` às
  dependências principais
- `.github/workflows/ci.yml`: remover `PIP_NO_INDEX`/`PIP_NO_BUILD_ISOLATION`
  do `env`, remover `|| true` que mascarava falha de download, corrigir
  `TypeError` do `rglob` com `list(...) + list(...)`
- `LICENSE`: adicionar licença MIT na raiz
- `AGENTS.md`: adicionar padrão de Issues/PRs do repositório

---

## [v1.0.0] — 2026-12-31

Ciclo completo de estabilização da base do LOTHYR. Todas as PRs 002–025 mergadas na `main`, árvore limpa, `ruff` sem pendências.

### HEAD: `4ec94a4` — Merge feat/025-post-release-hardening

### Validação final
- **Testes:** 568 passing, 0 failures, 0 skips
- **Ruff:** All checks passed
- **Branches:** apenas `main`
- **Árvore:** limpa
- **CI:** `.github/workflows/ci.yml` ativo (ruff + pytest + screenshot automation + secret scan)
- **Tags:** `v1.0.0` pendente de publicação

---

## PR 025 — feat/025-post-release-hardening (`3016059`)

Retry com backoff exponencial no Hermes Gateway + isolamento de estado ao trocar de aba.

### Mudanças
- `HermesGatewayClient.probe_with_retry()`: retry com backoff exponencial (`base_delay_s * 2^attempt`), `retry_count` rastreado em `HermesGatewayStatus`
- `ProviderRegistry.discovery_enabled()`: retorna ids de provedores com descoberta habilitada
- `ProvidersView.reset_state()` e `McpGovernanceView.reset_state()`: limpam lista/estado ao sair da aba
- `MainWindow._set_nav_active()`: chama `reset_state()` na view que está saindo, evitando vazamento de informações entre abas

### Novos testes (6)
- Gateway: transient error + tab switch (retry acumula e reseta)
- ProvidersView: reset de estado ao trocar de aba
- McpGovernanceView: reset de estado ao trocar de aba
- ProvidersView: discovery_enabled=False por padrão
- McpGovernanceView: allow/deny UI com conexão ativa

---

## PR 024 — feat/024-post-release-hardening (`0b5c147`)

Testes de edge case pós-release.

### Novos testes (10)
**ProvidersView:**
- `discovery_enabled=False` por padrão
- Credenciais mascaradas (`***`) no tooltip, nunca valor bruto
- Estado vazio não exibe variáveis de ambiente nem credenciais

**McpGovernanceView:**
- deny → reject → reload → reconnect ciclo completo
- close_all_connections limpa estado ativo
- UI isola falhas de ação sem vazar stacktrace

**CI:**
- Workflow existe com ruff + pytest + offscreen
- Screenshots dir contém todos os 5 PNGs esperados

---

## PR 023 — feat/023-ci-pipeline (`88321b7`)

Pipeline de CI/CD no GitHub Actions.

### Mudanças
- `.github/workflows/ci.yml`: ruff check, pytest (QT_QPA_PLATFORM=offscreen), captura de screenshots, validação de integridade dos PNGs, varredura de rede/secrets
- `requirements.txt`: pytest, ruff, PySide6

---

## PR 022 — feat/022-ui-visual-polish (`bf4d372`)

Padronização de estados da UI com `StateView` unificado.

### Mudanças
- `src/lothyr_ai/ui/desktop/state_view.py`: novo componente `StateView` com estados vazio/carregando/erro/desabilitado, ícone colorido, título e descrição
- Refatoração de `KnowledgeView`, `ApprovalsView`, `GatewayStatusView`, `ProvidersView`, `McpGovernanceView` para usar `StateView`
- Estados de erro sanitizados sem vazar segredos ou detalhes internos
- Opt-in/zero-rede no init preservado

### Novos testes
- Atualização de todos os testes existentes para usar `_state_view` em vez de `_empty_state`/`_status_lbl`

---

## PR 021 — feat/021-remaining-ui-views (`e9cb0e7` / `0723489`)

Novas páginas de governança na MainWindow.

### Módulos criados
- `src/lothyr_ai/ui/desktop/providers_view.py`: listagem declarativa de provedores com credenciais mascaradas e discovery opt-in
- `src/lothyr_ai/ui/desktop/mcp_governance_view.py`: allowlist/denylist, revogar/reativar, close_all_connections com erro isolado

### Wiring na MainWindow
- Constantes `_VIEW_PROVIDERS = 6`, `_VIEW_MCP_GOVERNANCE = 7`
- Botões `🔌` (Provedores) e `🔐` (Governança MCP) na chrome bar
- Métodos `_show_providers_view()` e `_show_mcp_governance_view()`
- `_set_nav_active()` atualiza 7 botões de navegação

### Novos testes (8)
- ProvidersView: empty, with providers (masked credentials), discovery count
- McpGovernanceView: empty, with servers (allow/deny/connected), revoke, reactivate, close all connections
- tmp_path isolation (não toca no HOME do usuário)

### Screenshots atualizadas
- 5 PNGs: knowledge_view, approvals_view, gateway_status_view, providers_view, mcp_governance_view

---

## PR 020 — feat/020-ui-screenshot-automation (`ccbdc67`)

Automação de screenshots para as views da UI.

### Mudanças
- `scripts/capture_ui_screenshots.py`: captura KnowledgeView, ApprovalsView, GatewayStatusView, ProvidersView, McpGovernanceView em modo offscreen (QT_QPA_PLATFORM=offscreen)
- `tests/unit/test_ui_screenshot_automation.py`: valida que 3→5 PNGs válidos são gerados
- Screenshots salvas em `docs/screenshots/`

---

## PR 019 — feat/019-ui-docs-and-integration (`12b20c6`)

Documentação e testes de integração da UI.

### Mudanças
- `README.md`: referência ao CHANGELOG.md, documentação das 3 views iniciais + 2 novas, comportamento opt-in do Hermes Gateway (ADR-0005), uso de vault_dir/tmp_path, checklist de consistência (sem rede automática, config com referência de segredo)
- `tests/unit/test_main_window_integration.py`: cenários combinados de fluxo e regressão

### Novos testes (5)
- Gateway + retry_count + tmp_path: enabled=False sem rede; enabled=True com falha transitória acumulando retry_count e resetando após sucesso; estado preservado ao alternar abas
- ApprovalsView na janela: falha de bridge isolada sem quebrar navegação
- KnowledgeView na janela: leitura/listagem isolada em tmp_path sem vazar para ~/.config/lothyr/vault

---

## PR 018 — feat/018-ui-error-edge-cases (`cedc5b7`)

Casos de borda (error/timeout/payload malformado) para `ApprovalsView` e `KnowledgeView`.

### Novos testes (10)
**ApprovalsView:**
- `QuietUnavailableError` → exibe "Gateway Hermes não disponível" sem derrubar a janela
- Exceção genérica → exibe "Erro ao consultar aprovações" sanitizado (não vaza detalhes internos)
- `stdout` vazio → exibe "Nenhuma aprovação pendente"
- `stdout` com apenas linhas em branco → tratado como vazio
- Exceção ao enviar decisão (`_send_decision`) → exibe "Erro ao enviar decisão" sanitizado

**KnowledgeView:**
- `list_notes` lançando exceção → exibe erro sanitizado sem derrubar a janela
- `read_note` com nota inexistente → não derruba a janela
- Nota com conteúdo vazio → exibida corretamente sem erro
- Caminho inválido (escapa da raiz / absoluto) → não derruba a janela
- Leitura de nota existente → exibe conteúdo corretamente

### Critérios atendidos
- Sem rede automática (opt-in respeitado)
- Estados de erro isolados na view ativa
- Nenhum vazamento de segredos ou detalhes internos

---

## PR 017 — feat/017-mainwindow-vault-test-isolation (`ab6cae8`)

Isolamento do diretório do vault nos testes de wiring da `MainWindow`.

### Mudanças
- Parâmetro `vault_dir: Path | None = None` adicionado a `LothyrMainWindow.__init__` (PR 014) e usado na criação do `KnowledgeStore` (`self._vault_dir or (_config_dir() / "vault")`)
- Todos os testes de wiring agora passam `vault_dir=tmp_path / "vault"`, isolando completamente o vault entre execuções
- 2 novos testes de isolamento:
  - `test_vault_dir_isolated_from_user_home`: confirma que o store escreve no `tmp_path/vault`, não no `~/.config/lothyr/vault`
  - `test_no_vault_files_outside_tmp_path`: confirma que nenhum arquivo de nota vaza para fora do `tmp_path`

### Critérios atendidos
- Zero estado residual em disco (`_config_dir() / "vault"` do usuário não é tocado)
- Vault isolado por teste via `tmp_path`
- Base de 529 testes mantida (+2 novos = 531)

---

## PR 016 — feat/016-mainwindow-gateway-retry-coverage (`8353ad2`)

Cobertura do `retry_count()` do `GatewayStatusView` no fluxo da `MainWindow`.

### Novos testes (3)
- `test_gateway_retry_count_enabled_false`: cliente desabilitado mantém `retry_count() == 0` e nunca chama `probe()`
- `test_gateway_retry_count_accumulates_on_failures`: falhas consecutivas incrementam o contador (1 → 2 → 3)
- `test_gateway_retry_count_resets_on_success`: refresh bem-sucedido após falha reseta `retry_count()` para 0 e status volta para `Online`

### Critérios atendidos
- Falhas consecutivas de probe incrementam o contador
- Volta a `online` zera o contador
- `enabled=False` continua sem disparar rede ao abrir ou atualizar a view

---

## PR 015 — feat/015-ui-e2e-gateway-refresh (`b05be6e`)

Contador de retry e estados de erro no `GatewayStatusView`.

### Mudanças
- `GatewayStatusView.retry_count()`: incrementado em toda falha de probe (timeout, 5xx, conexão recusada, resposta inesperada, exceção inesperada)
- Resetado para 0 quando o gateway retorna online
- Label de retry hint exibido quando há erro ("Tentativa N — clique em ↻ para tentar novamente")
- Botão de refresh (`↻`) permite nova tentativa manual
- Mantido o opt-in: cliente desabilitado nunca chama `probe()` (zero rede no init)

### Novos testes (7)
- Disabled: não chama probe, `retry_count() == 0`
- Timeout, conexão recusada, JSON inválido: todos incrementam retry
- Exceção inesperada no probe: incrementa retry
- Retry reseta ao voltar para online
- Retry acumula em erros consecutivos

---

## PR 014 — feat/014-ui-vault-test-isolation (`f953476`)

Parâmetro `vault_dir` opcional na `MainWindow` para isolamento de testes.

### Mudanças
- `LothyrMainWindow.__init__(*, theme_name=None, vault_dir=None)` — `vault_dir` é opcional, fallback para `_config_dir() / "vault"` em produção
- Armazenado como `self._vault_dir` e usado na criação do `KnowledgeStore`

---

## PR 013 — feat/013-ui-e2e-and-gateway-refresh (`e08c1fb`)

Testes de fumaça para wiring das 3 views na `MainWindow`.

### Novos testes (2)
- `test_gateway_refresh_does_not_call_probe_when_disabled`: guarda explícita de zero rede quando `enabled=False`
- `test_e2e_navigate_three_views_preserves_state`: navegação entre Knowledge/Approvals/Gateway com preservação de estado

### Ajustes
- Testes existentes reescritos para verificar presença de notas em vez de contagem exata (o `KnowledgeStore` da `MainWindow` usa caminho real no disco, notas persistem entre testes)

---

## PR 012 — feat/012-mainwindow-views-wiring (`c17f487`)

Wiring das 3 novas views na `MainWindow`.

### Mudanças
- `KnowledgeView`, `ApprovalsView`, `GatewayStatusView` adicionadas ao `QStackedWidget` (índices 3, 4, 5)
- 3 botões de navegação na chrome bar: `◈` (Vault), `☐` (Aprovações), `⟡` (Gateway)
- Métodos `_show_knowledge_view()`, `_show_approvals_view()`, `_show_gateway_view()` chamam `refresh()` na view alvo
- `_set_nav_active()` atualiza a propriedade `active` dos 5 botões de navegação
- Zero rede no init: cliente do gateway começa `enabled=False`; `probe()` só chamado quando o usuário clica

### Novos testes (6)
- Views wireadas no stack nos índices esperados
- Navegação muda o índice corrente do stack
- Nenhuma rede no init (`is_enabled() is False`)
- Estado da `KnowledgeView` preservado ao navegar para fora e voltar
- `ApprovalsView` não derruba a janela quando bridge não disponível
- `GatewayStatusView` exibe "Desabilitado" por padrão

---

## PR 011 — feat/011-ui-pages (`564d840`)

Novas páginas de interface desktop.

### Módulos criados
- `src/lothyr_ai/ui/desktop/knowledge_view.py`: listagem/leitura de notas Markdown do vault com estados vazio/carregando/erro
- `src/lothyr_ai/ui/desktop/approvals_view.py`: aprovações pendentes via QuietBridge (approve/deny)
- `src/lothyr_ai/ui/desktop/gateway_status_view.py`: status do Hermes App Server Gateway com estados online/offline/desabilitado

### Características
- Reuso das animações e temas existentes (`ui/desktop/animations.py`, `ui/desktop/theme.py`)
- Nenhum vazamento de segredos
- Nenhuma descoberta/rede automática
- Testes de renderização/estado para cada view

### Novos testes (14)
- KnowledgeView: empty vault, write/read note, invalid path, store error
- ApprovalsView: disabled, no pending, with pending, approve, deny
- GatewayStatusView: disabled, online, offline, refresh updates

---

## PR 010 — feat/010-provider-plugins (`be9218b`)

Presets de provedores, client de descoberta e cache de credenciais.

### Mudanças
- `src/lothyr_ai/providers/presets.py`: presets para openai, openrouter, litellm (`discovery_enabled=False` por padrão, `env_var` para credenciais)
- `src/lothyr_ai/providers/config.py`: `ProviderConfig` validação rejeitando chaves sensíveis em `extra` (reusa `CREDENTIAL_KEYS`); `load_providers()` parser
- `src/lothyr_ai/providers/registry.py`: `ProviderRegistry` com cache TTL-based de credenciais, `invalidate_credential()`, `clear_all_credential_cache()`, `get_masked_credential()`
- `src/lothyr_ai/providers/discovery.py`: `ProviderDiscoveryClient` com opener injetável (zero rede em testes), cobertura de sucesso, erro de conexão, JSON inválido, resposta não-dict/non-list, HTTP 4xx/5xx, modelos vazios

### Novos testes (24)
- Presets: defaults, discovery_enabled=False, nenhum segredo em extra
- Config validation: rejeita chaves sensíveis, load_providers parser
- Registry: credential from env, masked credential, missing provider, secret_ref returns None, cache invalidation, TTL expiry, clear all cache
- Discovery: success, timeout, connection error, invalid JSON, unexpected exception, non-dict, non-list models, empty models, 401, missing secret ref

---

## PR 009 — feat/009-hermes-gateway-bridge-v2 (`d5df54f`)

Expansão da bridge Hermes Gateway além do `probe()`.

### Mudanças
- `HermesGatewayPayload`: contrato tipado para resposta do gateway
- `GatewayProtocolError`: erro para resposta malformada
- `HermesGatewayClient.call_gateway()`: chamadas POST para endpoints além do healthcheck
- Validação de resposta: 5xx, non-dict, non-list models, malformed JSON retornam `HermesGatewayStatus` sanitizado sem levantar exceção
- `enabled=False` opt-in (zero rede a menos que explicitamente habilitado)

### Novos testes (13)
- Disabled client never touches transport
- Healthy gateway returns available
- Timeout returns sanitized error
- Connection error returns sanitized error
- Invalid JSON returns sanitized error
- Unexpected exception returns sanitized error
- Status not ok returns unavailable
- Non-dict response returns unavailable
- 5xx returns unavailable
- Empty models returns available
- POST call parses and sends payload
- Disabled call_gateway returns unavailable
- Gateway error is sanitized

---

## PR 008 — feat/008-mcp-governance-lifecycle (`51df13a`)

Ciclo completo de governança MCP: allowlist/denylist, revogação, reativação, fechamento de conexões.

### Mudanças
- `MCPServerError`: erro explícito para servidor negado ou removido
- `MCPGovernance.call_server()`: rejeita servidores negados/unregistered com `MCPServerError`
- `MCPGovernance.revoke_server()`: coloca na denylist, remove do catálogo, fecha conexão ativa
- `MCPGovernance.reactivate_server()`: remove da denylist, re-adiciona à allowlist, opcionalmente (re)registra config
- `MCPGovernance.close_all_connections()`: fecha todas as conexões ativas de uma vez

### Ciclo completo coberto por testes
deny → reject → allow → reload → reconnect, com falhas isoladas e testes de chamada negada.

---

## PR 007 — feat/007-provider-discovery-identities (`7536fcd`)

Providers: configuração, registro e descoberta.

### Mudanças
- `ProviderConfig`: validação rejeitando segredos literais, `discovery_enabled=False` por padrão
- `ProviderCatalog` / `ProviderRegistry`: resolução de credenciais por referência, `get_masked_credential()`
- `ProviderDiscoveryClient`: transporte injetável (zero rede nos testes), sucesso, 401/recusa, cache/invalidação
- Reuso de `CREDENTIAL_KEYS` de `lothyr_ai.config` para validação de segredos

---

## PR 006 — feat/006-hermes-gateway-bridge (`a6f4d43`)

Hermes Gateway Bridge opt-in (fora do AgentManager ACP, ADR-0005).

### Mudanças
- `HermesGatewayClient`: `probe()` com transporte injetável, timeout curto, `GatewayUnavailableError` com saída sanitizada
- `enabled=False` por padrão (não toca na rede sem opt-in)
- Modo degradado explícito sem derrubar CLI/GUI

---

## PR 005 — feat/005-providers-plugins-mcp (`5514ac2`)

Consolidação de providers, plugins e MCP.

### Mudanças
- Hermes documentado como modo separado (ADR-0005, `defaults.py`)
- `ProviderConfig` / `ProviderCatalog` com `discovery_enabled=False`
- `PluginManifest` / `PluginManager`: carregamento explícito, ativação em lote, isolamento de falhas
- `MCPGovernance`: allowlist/denylist, ciclo de conexão, rejeição explícita para servidores negados

---

## PR 004 — feat/004-opencode-agy-adapters (`a6ed35f`)

Adapters ACP para OpenCode e Antigravity.

### Mudanças
- `OpenCodeAdapter` e `AntigravityAdapter` alinhados ao padrão do `CodexAdapter`
- Contratos 33/33 cada, timeouts, sanitização, backpressure
- `defaults.py` com registros de `AgentDefinition`

---

## PR 003 — feat/003-codex-session-integration (`fae7194`)

Sessão e streaming do Codex.

### Mudanças
- `KeyboardInterrupt` fora/durante turno sem vazamento
- Cancelamento mid-flight, EOF e notificações inválidas sem tarefas órfãs
- Testes de contrato e concorrência

---

## PR 002 — feature/002-lothyr-rebrand (`d4e8bc8`)

Rebrand e higiene de contexto.

### Mudanças
- XDG cache/vault, fallback e sync incremental
- `QuietBridge` opt-in em `notes search`
- Bordas de orquestração/sessão, isolamento de alterações prévias de UI/lockfile
- Homologação do `CodexAdapter` (R1–R5)

---

## Como publicar

```bash
cd /home/alvaro/lothyr
git remote -v
git remote add origin <URL_DO_REMOTO>  # se ainda não houver remote
git tag -a v1.0.0 -m "Release v1.0.0 — ciclo completo de estabilização"
git push origin main --follow-tags
```

---

*Este changelog cobre todas as PRs 002–025 entregas na `main`. Cada PR foi validada com suíte verde e `ruff` limpo antes do merge.*
