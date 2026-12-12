# Protocolo de monitoramento / Quality protocol

## Escopo e arquitetura
A lista de destinos vem exclusivamente de `catalog.json`: subpáginas do GitHub Pages de Gabriel e seus repositórios públicos. A checagem por HTTP não executa o HTML. O teste de navegador carrega páginas públicas em sessão temporária, sem autenticação, e executa interações locais de demonstração quando especificadas. Não pesquisa todos os links nem inspeciona o computador do usuário. O painel não coleta dados pessoais nem chama APIs em seu navegador; lê três arquivos JSON da própria publicação.

`catalog.json → monitor.py + smoke.cjs → latest.json → publish.py → history.json + dashboard → GitHub Pages`.

## Estados e alertas
- **Aprovado:** a checagem rodou e cumpriu a expectativa publicada.
- **Falha:** uma expectativa verificável falhou (ex.: recurso essencial ausente ou marcador confirmado ausente). A conclusão é restrita à checagem, não à aplicação inteira.
- **Indisponível:** rede, bloqueio, condição transitória ou falta de evidência suficiente. Não equivale a zero, falha real ou aprovação.
- **Não executado:** o teste não rodou, por exemplo Chromium indisponível.
- Uma regressão exige uma checagem identificável ter passado antes e agora falhar. Uma mudança de hash sem pin é informativa, não alerta. As avaliações históricas não disparam alertas estatísticos. O dashboard sugere prioridade a partir das regressões efetivamente confirmadas, não pela ausência de evidência.

## Cobertura
HTTP, marcador da página e arquivos essenciais são verificações de borda. O catálogo declara os arquivos/links escolhidos; não há crawler. Chromium verifica interação onde configurada, carregamento e larguras distintas; acessibilidade é triagem automatizada, não WCAG integral. Headless, DNS, rede, fontes externas e caches podem produzir resultados diferentes dos de um visitante. A avaliação rigorosa de agentes, qualidade da redação, cobertura legal e medições de usuários requerem protocolos próprios. Nenhum modelo é reexecutado. Registros históricos preservam método, data, fonte e limites.

## Histórico, periodicidade e artefatos
Uma execução semanal (segunda-feira, 13h23 UTC) é proporcional a um portfólio pessoal; há também acionamento manual e no push do repo do pipeline. PR valida código e não publica. O job lê histórico do próprio Pages e publica até 16 observações recentes, sem commits automáticos. Um erro não-404 ao buscar o histórico impede uma substituição que apagaria registros. Artefatos JSON no Actions têm retenção de 7 dias, e os links do dashboard apontam ao run quando existe. Uma agenda do GitHub pode atrasar ou ser suspensa por inatividade; o painel não implica vigilância em tempo real.

## Esquema
- `catalog.json`: lista de projetos com ID, fonte, método, limitações e dono, mais avaliações históricas.
- `latest.json`: `schema_version`, `source=live`, `ran_at` em UTC, URL do run quando aplicável, projetos, checagens e regressões. HTTP, tentativas e identificadores aparecem conforme o método.
- `history.json`: objeto com `runs` (observações, mais recentes primeiro). Fixtures de testes unitários não entram no histórico.
- As URLs e IDs de checagem tornam a comparação rastreável. O relatório nem tenta publicar credenciais, cabeçalhos sensíveis ou HTML coletado.

Referências: [GitHub Pages com workflow](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages) · [Agendas no GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
