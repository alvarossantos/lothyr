# LOTHYR

Desktop application for orchestrating local AI coding agents and model providers.

## Project status

**v1.0.0** — ciclo completo de estabilização da base do LOTHYR. Todas as PRs 002–018 mergadas na `main`, árvore limpa, `ruff` sem pendências, **541 testes passando**.

Detalhe por entrega: [`CHANGELOG.md`](CHANGELOG.md) (marcos até v1.0.0).

## Desktop UI

A `MainWindow` integra três páginas de governança e conhecimento, acessíveis pela chrome bar:

| View | Botão | Escopo |
|------|-------|--------|
| `KnowledgeView` | `◈` | Listagem e leitura de notas Markdown do vault (KnowledgeStore), com estados vazio/carregando/erro |
| `ApprovalsView` | `☐` | Aprovações pendentes via QuietBridge (aprovar/rejeitar), sem rede automática |
| `GatewayStatusView` | `⟡` | Status do Hermes App Server Gateway com retry contador, estados online/offline/desabilitado |

Todas as views respeitam **opt-in/zero-rede no `init`**: o `HermesGatewayClient` começa com `enabled=False` e nunca chama `probe()` a menos que explicitamente habilitado. A navegação entre abas não dispara rede.

## Hermes Gateway (ADR-0005)

O Hermes roda como serviço/gateway próprio (`hermes-gateway.service`), fora do `AgentManager` ACP. A integração é opcional e leve:

- `HermesGatewayConfig(enabled=False)` por padrão — zero rede sem opt-in explícito
- `HermesGatewayClient.probe()` com timeout curto e sanitização de erros
- `GatewayStatusView` exibe estados sanitizados sem vazar URLs, cabeçalhos ou credenciais

## Providers e credenciais

Provedores de modelo são configurados declarativamente via `ProviderConfig` / `ProviderCatalog`, com `discovery_enabled=False` por padrão. Credenciais são resolvidas por referência (variável de ambiente ou secret store), nunca em argv nem em logs. `get_masked_credential()` retorna apenas um marcador (`***`) para diagnóstico.

## Testes

- Todos os testes de UI usam `tmp_path` para isolamento do vault (`vault_dir=tmp_path / "vault"`), evitando estado residual em `~/.config/lothyr/vault`
- Zero rede nos testes: transportes injetáveis (fakes) para Hermes Gateway e QuietBridge
- Executar: `pytest -q tests/` e `ruff check src/ tests/`

## Segurança

- Nunca imprime API keys, OAuth tokens ou conteúdo de arquivos de credencial
- Mantém o mecanismo de autenticação de cada agente isolado
- Não eleva silenciosamente permissões de sandbox ou aprovação
- Preserva capacidades nativas e semântica de protocolo dos agentes

## Development

Código-fonte Python sob `src/lothyr_ai/`. O pacote não inicia agentes como parte de fluxos de teste ou documentação.

Android e remote access estão fora do escopo do desktop MVP.
