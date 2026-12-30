# Plano de implementação — Nexus AI (desktop MVP)

**Repositório:** `/home/alvaro/nexus-ai`
**Pacote:** `lothyr-ai` (0.1.0), ponto de entrada `lothyr = "lothyr_ai.__main__:main"`
**Escopo do MVP (do README):** aplicação desktop Linux para orquestrar agentes de IA locais e provedores de modelo. Adapters nativos para Codex App Server, OpenCode ACP, Antigravity ACP e Hermes; provedores OpenRouter, NVIDIA NIM e MiniMax. Metadados unificados de sessão e navegação de conversas sem substituir sessão/history nativas dos agentes. **Android e remote access estão fora de escopo do MVP.**

Princípios de segurança (manter em todas as fases):
- Nunca imprimir API keys, OAuth tokens ou conteúdos de arquivos de credenciais.
- Isolamento lógico das credenciais por agente/provedor, conforme os contratos de cada integração. Esse isolamento não representa uma barreira técnica entre adapters executados no mesmo processo e usuário do sistema operacional.
- Não elevar silenciosamente permissões de sandbox ou aprovação.
- Preservar capacidades e semântica dos protocolos nativos.
- Nenhum dado operacional gravado dentro do repositório.

---

## Ordem de trabalho

| Etapa | Objetivo | Status |
|-------|----------|--------|
| F0-T10.1 | Concluir migração do workspace | **Bloqueada** (auditoria R1, separada deste plano) |
| F0-T10.2 | Integrar o logo aprovado | Pendente |
| F1-T00 | Consolidação do plano | Concluída |
| F1-T01 | CLI funcional | Concluída | --help, --version, run, sem agentes |
| F1-T02 | Configuração e diretórios XDG | Concluída | Diretórios XDG, leitura/escrita |
| F1-T02.1 | Segurança | Concluída | Esquema restrito, sem `extra` |
| F1-T03 | Bootstrap da aplicação desktop | Concluída | `lothyr gui` explícito, PySide6 sob demanda |
| F1-T04 | Testes, documentação e auditoria | Concluída | 166 testes, ruff limpo, segurança OK |
| F2-T01 | Diagnóstico arquitetural | Concluída | Relatório de análise dos 9 entregáveis |
| F2-T01.1 | Consolidação das decisões | Concluída | `docs/decisions/F2-T01.1-decisoes-arquiteturas.md` |
| F2-T01.2 | Revisão final e consolidação | Concluída | Decisões A–F revisadas e corrigidas |
| F2-T01.3 | Correções finais de consistência | Concluída | Decisões A, D e E corrigidas; formatação das tabelas |
| F2-T01.4 | Auditoria final de consistência documental | Concluída | Correções finais nas decisões A, D, E, F; formatação das tabelas |
| F2-T01.5 | Consolidação das interfaces | Concluída | Interface Manager–Adapter formalizada; contradições resolvidas |
| F2-T01.6 | Fechamento do contrato operacional | Concluída | Interface de transporte Manager–Adapter, notificações bidirecionais, sequência disconnect/stop, critérios de isolamento lógico atualizados |
| F2-T01.7 | Fechamento e consistência final | Concluída | Contrato operacional de transporte, ciclo de encerramento disconnect/stop, critérios de isolamento lógico revisados |
| F2-T02 | Codex App Server | **Bloqueada** | Aguardando revisão e aprovação explícita do usuário |
| F2-T03 | OpenCode ACP | Pendente | Dependente de F2-T02 |
| F2-T04 | Antigravity ACP | Pendente | Dependente de F2-T02 |
| F2-T05 | Hermes Agent | Pendente | Dependente de F2-T02 |
| F2-T06 | Homologação | Pendente | Dependente de F2-T02 a F2-T05 |

**Regras de separação:**
- A migração para `~/lothyr` (F0-T10.1) é **totalmente separada e bloqueada** pela auditoria R1. Não toca o desenvolvimento do Nexus AI em `/home/alvaro/nexus-ai`, não modifica venv nem configuração do Codex.
- A Fase 1 é implementada inteiramente em `/home/alvaro/nexus-ai`.
- CLI e GUI são separados: `lothyr` funciona sem PySide6; a interface desktop é iniciada explicitamente.
- A Fase 1 não inicia agentes, não realiza autenticação e não faz comunicação de rede.

---

## Fase 0 — Infraestrutura (fora do desenvolvimento do app)

### F0-T10.1 — Concluir migração do workspace

**Bloqueada.** Aguarda revisão e aprovação do script de migração R1 (auditoria P01–P06). Não executar, não mover o repositório, não modificar venv nem configuração do Codex.

### F0-T10.2 — Integrar o logo aprovado

Adicionar o arquivo do logo oficial ao repositório e referenciá-lo na documentação. Sem alteração de código funcional.

---

## Fase 1 — Fundação executável

Objetivo: o comando `lothyr` (e `python -m lothyr_ai`) deixar de levantar `SystemExit` e se tornar um ponto de entrada real, sem ainda integrar nenhum agente, provedor, autenticação ou rede.

### F1-T00 — Consolidação do plano

Atualizar este documento com os acordos de arquitetura antes de escrever código. Sem alteração de código existente.

### F1-T01 — CLI funcional

Entregáveis:
1. `src/lothyr_ai/__main__.py` → CLI mínimo com `--version`, `--help`, `run` e `gui`.
2. `lothyr --version` → imprime `lothyr-ai 0.1.0`, saída 0.
3. `lothyr --help` → imprime ajuda, saída 0.
4. `lothyr run` → carrega configuração XDG, inicializa aplicação, encerra saída 0.
5. `lothyr gui` → inicia PySide6 sob demanda, saída 1 com mensagem clara se ausente.

Critério de aceitação:
- `lothyr --help`, `lothyr --version`, `lothyr run`, `lothyr gui` executam com código de saída apropriado.
- Nenhum agente é iniciado durante testes ou fluxos de documentação.
- `ruff check` e o suíte de pytest existente (139 testes) passam.
- Status: **Aprovada**.

### F1-T02 — Configuração e diretórios XDG

Entregáveis:
1. `src/lothyr_ai/config/` → carregamento de configuração usando diretórios XDG do Linux, respeitando `XDG_CONFIG_HOME`, `XDG_DATA_HOME` e `XDG_CACHE_HOME` quando configuradas, com padrões:
   - `$XDG_CONFIG_HOME/lothyr` (padrão: `~/.config/lothyr`)
   - `$XDG_DATA_HOME/lothyr` (padrão: `~/.local/share/lothyr`)
   - `$XDG_CACHE_HOME/lothyr` (padrão: `~/.cache/lothyr`)
2. Rejeita variáveis vazias e caminhos relativos.
3. Permissões: arquivo `0o600`, diretório `0o700`.
4. Gravação atômica (`tempfile.mkstemp` + `os.replace`).
5. Nenhum dado operacional gravado dentro do repositório (`nexus-ai`).

Critério de aceitação:
- A aplicação lê e grava configuração apenas nos diretórios XDG acima.
- O repositório permanece livre de dados de runtime do usuário.
- `ruff check` e pytest passam.
- Status: **Aprovada**.

### F1-T02.1 — Segurança

Entregáveis:
1. Esquema explícito: apenas `app_name` e `version` são campos persistentes.
2. Campo `extra` removido (não permite credenciais desconhecidas).
3. Campos desconhecidos rejeitados com `TypeError`.
4. `CREDENTIAL_KEYS` mantido como camada adicional de filtros heurísticos.
5. 3 TRY004 corrigidos (ValueError → TypeError).

Critério de aceitação:
- `ruff check` limpo.
- Campos desconhecidos na raiz rejeitados sem depender de `CREDENTIAL_KEYS`.
- Status: **Aprovada**.

### F1-T03 — Bootstrap da aplicação desktop

Entregáveis:
1. `lothyr run` carrega configuração XDG via `load_settings()`, sem abrir GUI.
2. `lothyr gui` inicia PySide6 sob demanda.
3. PySide6 ausente → mensagem clara + código 1, sem traceback.
4. `initialize_application()` é placeholder (sem agentes, auth ou rede).

Critério de aceitação:
- `lothyr` funciona sem PySide6 instalado.
- A GUI só é aberta quando o usuário solicita explicitamente.
- `ruff check` e pytest passam.
- Status: **Aprovada**.

### F1-T04 — Testes, documentação e auditoria

Entregáveis:
1. Testes da Fase 1 adicionados ao suíte existente como testes adicionais, sem reescrever ou enfraquecer os contratos e testes existentes (139 testes preservados).
2. Atualização de `README.md` com status da Fase 1 e instruções de execução.
3. Auditoria de segurança: nenhum token/credencial impresso ou logado; `.env` ignorado, apenas `.env.example`.
4. `ruff check` limpo e suíte de testes completo passando.

Critério de aceitação:
- Suíte completo (unit + contratos + Fase 1) passa: **166 testes**.
- `ruff check` limpo.
- Documentação atualizada condizente com o código entregue.
- Status: **Concluída**.

---

## Fase 2 — Adapters nativos de agente

Objetivo: conectar, gerenciar sessões e trocar mensagens com cada agente, respeitando o contrato já definido em `tests/contracts/agent_adapter_contract.py`.

Entregáveis (um por agente, com fake correspondente em `tests/fakes/` para testes sem rede):
1. Adapter Codex App Server.
2. Adapter OpenCode ACP.
3. Adapter Antigravity ACP.
4. Adapter Hermes.

Por adapter:
- Conectar/desconectar com máquina de estados (`AgentLifecycleState`).
- Descobrir capacidades (`AgentCapabilities`).
- Criar, listar, resumir sessões.
- Enviar mensagens e consumir stream de eventos (`AgentEvent`).
- Cancelar sessão e responder aprovações.
- Erros tipados (autenticação, timeout, capacidade, sessão, protocolo) com causa nativa preservada, sem vazar tokens.

Critério de aceitação:
- O contrato de agent adapter passa para cada adapter real usando seu fake (sem rede).
- Cada adapter utiliza exclusivamente as credenciais designadas para sua integração, respeitando o isolamento lógico por contrato e sem exposição de credenciais de outros adapters. Esse isolamento é por contrato, não representa uma barreira técnica entre adapters executados no mesmo processo e usuário do sistema operacional.
- `ruff check` e pytest passam.

---

## Fase 3 — Provedores de modelo

Objetivo: integração independente dos adapters de agente, para listagem de modelos e geração (com/sem stream).

Entregáveis (com fakes/mocks sem rede nos testes):
1. Interface de provedor (listar modelos, completar, stream de completion).
2. OpenRouter.
3. NVIDIA NIM.
4. MiniMax.

Regras:
- Credenciais isoladas por provedor; nunca impressas nem logadas.
- Nenhuma chamada de rede em testes unitários.

Critério de aceitação:
- Cada provedor tem testes com fake/mock passando sem acesso à rede.
- `ruff check` e pytest passam.

---

## Fase 4 — Sessões unificadas e navegação de conversas

Objetivo: metadados unificados de sessão (agente, provedor, modelo, timestamps) e navegação local de conversas sem substituir sessão/history nativas dos agentes.

Entregáveis:
1. Modelo de sessão unificada (referência ao agente nativo + ID de sessão nativa + metadados).
2. Persistência local de sessões e conversas (arquivos JSON ou SQLite local, fora do repo).
3. Operações: listar sessões, abrir conversa, buscar, marcar como arquivada.
4. Exposição via CLI (e depois via GUI na Fase 5).

Critério de aceitação:
- CRUD de sessões unificadas funciona localmente.
- Navegação de conversas via CLI funciona.
- Nenhum dado de sessão nativa é sobrescrito ou substituído.

---

## Fase 5 — Interface desktop (PySide6)

Objetivo: janela principal da aplicação integrando adapters, provedores e sessões.

Entregáveis:
1. Janela principal: lista de agentes/provedores disponíveis, lista de sessões, painel de chat com stream de eventos.
2. Conexão/desconexão de agentes a partir da GUI.
3. Envio de mensagens e exibição de eventos em tempo real.
4. Início da aplicação sem falhar quando nenhum agente está configurado.

Critério de aceitação:
- Aplicação inicia, exibe sessões, envia uma mensagem e exibe eventos recebidos.
- Falha de um agente não derruba a janela principal.
- `ruff check` e pytest passam.

---

## Fase 6 — Polimento, segurança e documentação

Entregáveis:
1. Revisão de segurança: nenhum token/credencial em logs ou saídas; `.env` ignorado, apenas `.env.example`.
2. `docs/architecture/` atualizado com visão de componentes e fluxos.
3. `docs/decisões/` com decisões de arquitetura (ADRs curtas) tomadas durante as fases.
4. Suíte de testes completa passando (unit + contratos + integração leve local).
5. `ruff check` limpo.

Critério de aceitação:
- Build e instalação do pacote em venv limpo funcionam.
- `lothyr` instalável via `pip install --no-deps --no-build-isolation --editable .` (sem rede).
- Testes e lint passam.

---

## Critérios gerais (todas as fases)

- Sem commits automáticos: cada entrega é revisada antes de commitar.
- Sem credenciais no repositório.
- Sem iniciar agentes durante testes ou documentação.
- Android e remote access permanecem fora do escopo do MVP.
- Se uma fase exigir rede (baixar dependências), requer autorização separada e explícita.

---

## Preservação de contratos existentes

Qualquer evolução deve manter os 139 testes anteriores (`tests/unit/`, `tests/contracts/`, `tests/fakes/`) passando. Nenhuma alteração no contrato de agent adapter existente sem revisão explícita.

---

## Limitações conhecidas da Fase 1

1. `initialize_application()` é um placeholder: carrega configuração mas não realiza nenhuma ação funcional além da validação.
2. `lothyr gui` inicializa QApplication mas não exibe janela principal (pendente para Fase 5).
3. `CREDENTIAL_KEYS` é uma camada adicional de filtros heurísticos; a proteção primária é o esquema explícito de campos permitidos (`app_name`, `version`).
4. Nenhuma limpeza de arquivos temporários órfãos de execuções anteriores (se o processo for interrompido entre `mkstemp` e `os.replace`, o arquivo `.config.*.tmp` permanece).
5. A GUI com PySide6 simulado foi testada com mock; execução real requer PySide6 instalado.
