# Continuous Quality Pipeline
Gabriel Santa Rosa · Applied AI Portfolio · Fase 11

[Dashboard / Painel](https://gsasr.github.io/continuous-quality-pipeline/) · [GitHub Actions](https://github.com/gsasr/continuous-quality-pipeline/actions)

## Português
Acompanha **dez projetos públicos** sem entrar em contas, enviar formulários ou alterar os repositórios monitorados. O painel distingue resposta HTTP, presença do conteúdo esperado, recursos selecionados, links e testes de navegador quando executados. Uma execução bem-sucedida do workflow não significa que todos os projetos passaram. O relatório registra falhas, indisponibilidade e testes não executados.

**No navegador:** selecione uma execução; filtre projetos pelo estado; consulte verificações, evidências, regressões e avaliações históricas. Os resultados de IA são transcritos das fontes e datados; este pipeline não reexecuta modelos nem compara métricas de tarefas diferentes.

## English
Monitor ten public portfolio projects without account access, form submissions or modifications to the monitored repositories. The dashboard separates HTTP availability, expected content, selected resources/links, and browser smoke tests when available. Workflow success is not an all-green portfolio signal. Failures, unavailable observations and checks that did not run are distinct. Dated model evaluations are historical, not fresh inference or cross-task performance comparisons.

## Execução local / Local run

```sh
python3 -m unittest discover -v
python3 publish.py prepare
# Optional: with npm / Chromium available locally:
# npm install --no-save playwright@1.56.1
# npx --no-install playwright install chromium
# node smoke.cjs --catalog catalog.json --out browser-report.json
python3 monitor.py --catalog catalog.json --browser browser-report.json --previous previous.json --out latest.json
python3 publish.py assemble
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist
```

No navegador, abra `http://127.0.0.1:8000`. Sem Chromium, os testes de navegador ficam **não executados**; isso não conta como aprovação nem como falha das demos. Use `PROTOCOL.md` para cobertura, limites, formato e critérios.

| Arquivo / File | Responsabilidade / Responsibility |
|---|---|
| `catalog.json` | Inventário, escopo e avaliações históricas com fontes / Inventory, scope and sourced history |
| `monitor.py` | Verificações HTTPS passivas e comparação de execuções / Passive checks and run comparison |
| `smoke.cjs` | Testes Chromium, quando disponível / Chromium checks when available |
| `publish.py` e `index.html` | Montagem de artefatos, histórico e dashboard / Artifacts, rolling history and dashboard |
| `bootstrap.json` | Observação inicial real, rotulada e versionada / First versioned, real observation |
| `.github/workflows/quality.yml` | Validação em PR, observação e deploy independentes / PR validation, monitoring and deployment |

Sem assinatura nova, servidor permanente ou cobrança habilitada. A automação usa apenas o GitHub Actions/Pages do repositório público, conforme o fluxo publicado. Não é monitoramento de disponibilidade contratual, certificação de acessibilidade ou auditoria de segurança. Não há novos alertas por e-mail ou redes sociais.
