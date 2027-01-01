# Checklist E2E — LOTHYR v1.1.0

## Execução de smoke com agente real

Este documento registra o checklist de validação E2E para a release v1.1.0.
**Não incluir credenciais literais** — usar variáveis de ambiente.

---

## 1. Qualidade de código

```bash
cd /home/alvaro/lothyr
ruff check src/ tests/ scripts/
# Esperado: All checks passed
```

```bash
QT_QPA_PLATFORM=offscreen pytest -q tests/
# Esperado: 633 passed, 0 failures, 0 skips
```

---

## 2. Screenshots offscreen

```bash
QT_QPA_PLATFORM=offscreen python scripts/capture_ui_screenshots.py
# Esperado: 5 PNGs válidos em docs/screenshots/
```

Validar integridade dos PNGs:
- knowledge_view.png
- approvals_view.png
- gateway_status_view.png
- providers_view.png
- mcp_governance_view.png

---

## 3. Smoke com agente real (fora do offscreen)

Requer: `HERMES_GATEWAY_ENABLED=1` e credenciais via variáveis de ambiente.

```bash
# Validar sessão persistente
# Validar cwd sincronizado
# Validar fluxo de aprovação (ApprovalController / QuietBridge)
# Validar cancelamento de turno
```

### Itens a verificar

| Item | Critério de aceite |
|------|-------------------|
| Sessão persistente | Worker mantém sessão entre turnos |
| cwd | Caminho do projeto sincronizado ao trocar de aba |
| Aprovação | ApprovalController responde via adapter ou QuietBridge |
| Cancelamento | Turno pode ser cancelado sem tarefas órfãs |
| Sem rede no init | enabled=False não dispara chamadas de rede |
| Sem vazamento | URLs, tokens e payloads brutos não aparecem em UI/logs |

---

## 4. Release

```bash
cd /home/alvaro/lothyr
git remote -v
git tag -a v1.1.0 -m "Release v1.1.0 — pós-v1.0.0 parity, telemetry and hardening"
git push origin main --follow-tags
gh release create v1.1.0 --repo alvarossantos/lothyr \
  --title "v1.1.0" --notes-file /tmp/release-v1.1.0.md
```

---

## 5. CI no GitHub Actions

Verificar run mais recente:
```bash
gh run list --repo alvarossantos/lothyr --limit 5
```

Critérios:
- Instalação limpa (sem PIP_NO_INDEX, sem `|| true`)
- ruff verde
- pytest offscreen verde
- Captura de screenshots sem artefatos residuais
- Varredura de rede/segredos sem achados

---

## Registro de execução

| Data | Executado por | Resultado | Observações |
|------|---------------|-----------|-------------|
|      |               |           |             |
