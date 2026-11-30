# Issue tracker: GitHub

A spec e os tickets deste repositório ficam no GitHub Issues de `itsmarcosabreu/lakehouse-databricks-ecommerce-prj`. Todas as operações usam a `gh` CLI.

## Convenções

- **Criar issue:** `gh issue create --title "..." --body "..."`. Para corpo com várias linhas, use heredoc.
- **Ler issue:** `gh issue view <número> --json number,title,body,labels,comments`.
- **Listar issues:** `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'`, com filtros `--label` e `--state` quando necessário.
- **Sub-issue:** `gh issue create --parent <pai> ...` ou `gh issue edit <pai> --add-sub-issue <filho>` (gh 2.94+). Sem sub-issues, comece o corpo do filho com `Parte de #<pai>`.
- **Bloqueio:** dependências nativas do GitHub. `gh issue create --blocked-by <n>,<n> ...` ou `gh issue edit <filho> --add-blocked-by <bloqueador>` (gh 2.94+). Sem dependências, use a linha `Bloqueado por: #<n>` no topo do corpo. Um ticket está liberado quando todos os bloqueadores estão fechados.
- **Contar bloqueadores abertos:** `gh api repos/<owner>/<repo>/issues/<n> --jq .issue_dependencies_summary.blocked_by` (0 = pode começar).
- **Comentar:** `gh issue comment <número> --body "..."`.
- **Labels:** `gh issue edit <número> --add-label "..."` / `--remove-label "..."`.
- **Fechar:** comente a explicação com `gh issue comment`, depois `gh issue close <número>`.

O repositório é inferido de `git remote -v`. Issues são abertas apenas neste repositório.

## Pull requests como entrada de triagem

**PRs como entrada de pedidos: não.** _(Mude para `sim` se PRs externos devem passar pela triagem; o `/triage` lê esta flag.)_

## Quando uma skill disser "publicar no issue tracker"

Crie uma issue no GitHub.

## Quando uma skill disser "buscar o ticket"

Leia como em **Ler issue** acima.
