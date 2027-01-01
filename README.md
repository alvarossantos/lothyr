# LOTHYR

Desktop application for orchestrating local AI coding agents and model providers.

## Project status

**v1.1.0** — pós-release v1.0.0: paridade de estados vazios, telemetria
mascarada do Hermes Gateway, isolamento de vault e acessibilidade, refinamento
de contraste e regeneração de capturas offscreen. Todas as PRs 002–041 mergadas
na `main`, árvore limpa, `ruff` sem pendências, **622 testes passando**.

Detalhe por entrega: [`CHANGELOG.md`](CHANGELOG.md) (marcos até v1.1.0).

## Desktop UI

A `MainWindow` integra **12 páginas** de governança, conhecimento e provedores, acessíveis pela chrome bar:

| View | Botão | Escopo |
|------|-------|--------|
| Workspace | `Sessão atual` | Chat com agentes, contexto do vault, automações |
| History | `◫` | Histórico de chats e projetos |
| Automations | `◷` | Regras de automação |
| KnowledgeView | `◈` | Listagem e leitura de notas Markdown do vault (KnowledgeStore), com estados vazio/carregando/erro |
| ApprovalsView | `☐` | Aprovações pendentes via QuietBridge (aprovar/rejeitar), sem rede automática |
| GatewayStatusView | `⟡` | Status do Hermes App Server Gateway com retry contador, estados online/offline/desabilitado |
| ProvidersView | `🔌` | Listagem declarativa de provedores de modelo com credenciais mascaradas e discovery opt-in |
| McpGovernanceView | `🔐` | Governança de servidores MCP: allowlist/denylist, revogar/reativar, fechar conexões |
| PermissionCard | `🔐` | Cartão de permissão para aprovações de ações de agente, com aprovar/rejeitar e timeout automático |
| MemoryGraphPanel | `🧠` | Grafo de notas do vault com layout circular para navegação visual |
| BrowserPanel | `🌐` | Navegador integrado com barra de endereço para visualização de conteúdo |
| TerminalPanel | `>_` | Terminal integrado para execução de comandos shell em background |

Todas as views respeitam **opt-in/zero-rede no `init`**: o `HermesGatewayClient` começa com `enabled=False` e nunca chama `probe()` a menos que explicitamente habilitado. A navegação entre abas não dispara rede e limpa o estado da view anterior via `reset_state()`.

## StateView (estados unificados)

Todas as páginas de governança usam o `StateView` (`src/lothyr_ai/ui/desktop/state_view.py`) para apresentar estados de forma consistente:

- **vazio**: nenhum item encontrado
- **carregando**: operação em andamento
- **erro**: falha sanitizada (sem vazar segredos ou detalhes internos)
- **desabilitado**: funcionalidade opt-in não habilitada

Cada estado exibe um ícone de ponto colorido, título e descrição centralizados.

## Hermes Gateway (ADR-0005)

O Hermes roda como serviço/gateway próprio (`hermes-gateway.service`), fora do `AgentManager` ACP. A integração é opcional e leve:

- `HermesGatewayConfig(enabled=False)` por padrão — zero rede sem opt-in explícito
- `HermesGatewayClient.probe()` com timeout curto e sanitização de erros
- `HermesGatewayClient.probe_with_retry()`: retry com backoff exponencial e contador de tentativas
- `HermesGatewayClient.get_telemetry()`: snapshot de contadores agregados (total de probes, sucesso/falha, latência, retry_count_total) sem vazar URLs, credenciais ou payloads brutos
- `GatewayStatusView` exibe estados sanitizados sem vazar URLs, cabeçalhos ou credenciais

## Providers e credenciais

Provedores de modelo são configurados declarativamente via `ProviderConfig` / `ProviderCatalog`, com `discovery_enabled=False` por padrão. Credenciais são resolvidas por referência (variável de ambiente ou secret store), nunca em argv nem em logs. `get_masked_credential()` retorna apenas um marcador (`***`) para diagnóstico.

## Testes

- Todos os testes de UI usam `tmp_path` para isolamento do vault (`vault_dir=tmp_path / "vault"`), evitando estado residual em `~/.config/lothyr/vault`
- Zero rede nos testes: transportes injetáveis (fakes) para Hermes Gateway e QuietBridge
- Executar: `pytest -q tests/` e `ruff check src/ tests/`
- Screenshots offscreen: `QT_QPA_PLATFORM=offscreen python scripts/capture_ui_screenshots.py` (gera PNGs em `docs/screenshots/`)

## Segurança

- Nunca imprime API keys, OAuth tokens ou conteúdo de arquivos de credencial
- Mantém o mecanismo de autenticação de cada agente isolado
- Não eleva silenciosamente permissões de sandbox ou aprovação
- Preserva capacidades nativas e semântica de protocolo dos agentes

## Development

Código-fonte Python sob `src/lothyr_ai/`. O pacote não inicia agentes como parte de fluxos de teste ou documentação.

Android e remote access estão fora do escopo do desktop MVP.

## CI

Pipeline em `.github/workflows/ci.yml`:
- `ruff check src/ tests/ scripts/`
- `pytest -q tests/` (com `QT_QPA_PLATFORM=offscreen`)
- Captura de screenshots offscreen + validação de integridade dos PNGs
- Varredura de chamadas de rede externas e vazamento de segredos em testes/scripts
