# 11 · Desenvolvimento com Claude Code

## Contexto

Esse projeto fo desenvolvido com o Claude Code através do "Desenvolvimento Assistido por IA". Foi realizado dentro de um fluxo orientado por especificação: decisões de design levantadas em entrevista, uma spec publicada no GitHub Issues, a spec quebrada em tickets com dependências e a implementação de um ticket por vez. Cada ticket fechou através de um ciclo pré-definido: verificação por um subagente, documentação por outro subagente, code review, aprovação e um commit.

Sendo assim, esse doc descreve todo esse processo, sendo as skills usadas em cada fase, os dois subagentes do projeto, o plugin da Databricks, as regras que orientam o assistente e os problemas reais que aconteceram durante o processo.

## Fluxo de trabalho

```mermaid
flowchart LR
    GM["/grill-me<br/>entrevista de design"] --> SP["/to-spec<br/>spec (issue #2)"]
    SP --> TK["/to-tickets<br/>12 tickets (#3 a #14)"]
    TK --> IM["/implement<br/>um ticket por vez"]
    IM --> VF["verificador<br/>(Haiku)"]
    VF --> DC["documentador<br/>(Sonnet)"]
    DC --> CR["/code-review"]
    CR --> AP["aprovação<br/>e commit"]
    AP -->|próximo ticket| IM
```

| Fase | Skill / agente | Resultado |
|---|---|---|
| Design | `/grill-me` | Entrevista em rodadas que fixou as decisões do projeto (origem, camadas, qualidade, consumo e escopo). Duas pesquisas rodaram em subagentes de fundo: os limites da Databricks Free Edition e as possibilidades dos subagents da anthropic |
| Configuração | `/setup-matt-pocock-skills` | GitHub Issues como tracker, tags de triagem e os arquivos de `docs/agents/` |
| Especificação | `/to-spec` | Spec na issue #2: problema, solução, histórias de usuário, decisões de implementação e de teste |
| Tickets | `/to-tickets` | 12 tickets (#3 a #14), sub-issues da #2, com dependências setadas do GitHub ("blocked by") |
| Implementação | `/implement <ticket>` | Realizado apenas ticket por vez, na ordem das dependências, com testes primeiro onde havia sifo feito o teste (gerador) |
| Verificação | subagente `verificador` | Testes e conferências objetivas do que foi entregue |
| Documentação | subagente `documentador` | Criação do doc da etapa em `docs/aprendizado/` e adição de termos novos no glossário |
| Revisão | `/code-review` | Tópicos importantes classificados como *important* ou *nit*, são corrigidos ou mantidos com justificativa registrada |
| Fechamento | `gh` | Critérios de aceite marcados e a issue fechada com um comentário de resumo da execução |

### Labels dos tickets

Cada ticket recebeu uma tag de triagem: `ready-for-agent` (o assistente faz a implementação) ou `ready-for-human` (a implementação é manual, e conferido pelo agente verificador). Ficaram com `ready-for-human` os tickets #9 (`agg_vendas_diarias`), #10 (auditoria) e #13 (Genie). A label é conferida antes de iniciar cada ticket.

## Subagentes

Os subagentes utilizados no projeto ficam em `.claude/agents/`. Cada um tem um modelo e um conjunto de ferramentas que foram escritas para serem restritos ao seu papel na execução da tarefa.

| Subagente | Modelo | Ferramentas | Papel |
|---|---|---|---|
| `verificador` | Haiku | Bash, Read, Grep, Glob | Roda `uv run pytest`, confere contagens, esquemas e configurações no Databricks e no Supabase, e reporta o que passou e o que falhou. Não edita arquivos nem cria recursos |
| `documentador` | Sonnet | Read, Write, Edit, Grep, Glob | Escreve `docs/aprendizado/NN-tema.md` e atualiza o glossário a partir do que foi executado. Escreve só em `docs/` |

A escolha do modelo segue a ideia do que foi solicitado na tarefa: a verificação é mecânica (rodar comandos e comparar números), e o Haiku é o modelo mais barato de acordo com a documentação oficial da anthropic (https://platform.claude.com/docs/pt-BR/about-claude/pricing); a documentação exige redação específica técnica, e o Sonnet a faz com custo menor que o modelo da sessão principal. A separação também dá independência: quem verifica não é quem implementou, e o relatório do verificador é a base do que o documentador registra.

### O que o verificador conferiu

| Ticket | Conferências |
|---|---|
| #4 Gerador | pytest, compilação dos módulos, `--help`, ausência de `DELETE` no código, `.env` fora do Git |
| #5 Catálogo | Catálogo gerenciado, schemas com comentário, pytest, apenas o script novo no `git status` |
| #6 Bronze | 8 tabelas gerenciadas, colunas de controle, formato do notebook, credenciais só por secret scope |
| #7 Silver | Reconciliação nas 8 tabelas, 0 ids duplicados, 0 órfãos, motivos de quarentena válidos |
| #8 Gold | 6 tabelas, grãos, integridade com as dimensões, `agg_entregas` igual ao fato, sem dados pessoais em `dim_cliente` |
| #10 Auditoria | 46 checagens por tipo, 3 checagens refeitas à mão, `assert_true` gerando erro, nenhuma escrita permanente |
| #11 Job | Definição no Databricks igual ao JSON versionado, notebooks em `/Shared`, estados das execuções, reconciliação Bronze = Silver + quarentena |
| #12 Dashboard | Dashboard ativo, 5 datasets executando sobre a Gold, campos dos widgets, filtros, publicação com credenciais embutidas |
| #13 Genie | 7 tabelas iguais à Gold, instrução com as regras de negócio, 6 consultas de exemplo executando, 5 perguntas sugeridas |

### O que o code review encontrou

Exemplos de achados e do destino de cada um:

| Ticket | Achado | Destino |
|---|---|---|
| #6 Bronze | Coluna nova na origem quebraria o append (sem `mergeSchema`) | Mantido de propósito e registrado como decisão |
| #7 Silver | View criada no workspace sem estar no código | View removida |
| #8 Gold | Estorno sem entrega classificado como cancelamento na etapa `pago` (3 pedidos) | Corrigido para `nao_identificada` |
| #13 Genie | Termos novos fora da ordem alfabética no glossário | Corrigido |

## Plugin e ferramentas

- **Plugin oficial da Databricks** (`databricks aitools install`), habilitado em `.claude/settings.json`. As skills do plugin trazem a documentação atual de cada produto, em vez de depender do conhecimento do modelo. Foram usadas `databricks-core` (CLI, profiles e exploração de dados), `databricks-aibi-dashboards` (estrutura do JSON do dashboard) e `databricks-genie-agents` (formato do `serialized_space` e API de conversa).
- **MCP do Supabase**, para conferir dados e o trigger de `updated_at` diretamente no banco de origem.
- **Pesquisa em documentação** por subagente, por exemplo para diagnosticar a falha do `catalogs create` (ver [03 · Catálogo](03-catalogo.md)).
- **CLIs:** Databricks CLI (sempre com `--profile ecommerce`), Supabase CLI (`npx supabase`) e GitHub CLI (`gh`) para issues e fechamento de tickets.

## Regras para o assistente

O `CLAUDE.md` versionado registra o contexto do projeto, as decisões de arquitetura, as convenções (idioma, `uv`, formato dos notebooks), as regras de segurança e o fluxo de trabalho. O `.claude/settings.json` define permissões:

- **allow:** só comandos de leitura e de teste (`uv run pytest`, `git status`/`diff`/`log`, listagens da Databricks CLI e da Supabase CLI).
- **deny:** leitura de `.env` e `.env.*`.

Logins (`databricks auth login`, `npx supabase login`) e senhas ficam fora do assistente; segredos ficam no `.env` local e no secret scope do Databricks.

## Problemas encontrados

### Ticket `ready-for-human` implementado pelo assistente

- **Erro:** o ticket #9 tinha a label `ready-for-human`, mas foi iniciado a implementação pelo assistente.
- **Causa:** a label não foi conferida antes de iniciar o ticket.
- **Solução:** a implementação foi mantida e explicada em detalhe, e a conferência da label passou a ser o primeiro passo de cada ticket.

### Pendências deixadas pelo documentador

- **Erro:** em alguns tickets, a doc veio com marcações `TODO: confirmar`, sem a seção "Problemas encontrados" ou com termos fora da ordem alfabética no glossário.
- **Causa:** o documentador recebe um resumo da etapa e não tem acesso ao Databricks para confirmar valores.
- **Solução:** a doc passa por conferência antes do code review; os valores pendentes foram preenchidos a partir de execuções reais.

### Arquivo de trabalho sobrescrito pelo verificador

- **Erro:** ao restaurar o dashboard (#12), uma versão inválida ficou publicada por cerca de 20 segundos.
- **Causa:** o verificador gravou um arquivo temporário com o mesmo nome de um arquivo de trabalho da sessão principal, substituindo a definição do dashboard pela saída de outro comando.
- **Solução:** a definição correta foi extraída e republicada, e o formato do arquivo passou a ser conferido antes de publicar.

## Resultado

- 12 tickets (#3 a #14), cada um fechado com os critérios de aceite marcados e um comentário de resumo.
- Um commit por etapa no histórico do repositório.
- Uma doc por etapa em `docs/aprendizado/` e o glossário em `docs/glossario.md`.
- `uv run pytest`: 22 passed.

## Formação relacionada

Base teórica que foi utilizada para a execução do projeto:

| Curso | Instituição | Aplicação no projeto |
|---|---|---|
| Databricks Fundamentals | Databricks Academy | Arquitetura medalhão, Unity Catalog, Jobs, AI/BI Dashboards e Genie |
| Claude Code 101 | Anthropic Academy | `CLAUDE.md`, skills e fluxo de trabalho com o Claude Code |
| Introduction to subagents | Anthropic Academy | Criação e uso dos subagentes `verificador` e `documentador` |

## Referências

- Claude Code, subagentes: https://code.claude.com/docs/en/sub-agents
- Claude Code, configurações e permissões: https://code.claude.com/docs/en/settings
- Claude Code, memória e `CLAUDE.md`: https://code.claude.com/docs/en/memory
- Databricks CLI, comando `aitools` (plugin e skills para assistentes): https://docs.databricks.com/aws/en/dev-tools/cli/reference/aitools-commands
