# Galahu Store · Lakehouse de E-commerce

Projeto para criação de pipeline de dados de ponta a ponta para um e-commerce fictício de peças de computador. Os dados saem do sistema transacional (Supabase/Postgres), passam pela arquitetura medalhão no Databricks e chegam ao negócio num AI/BI Dashboard e no Genie.

## O Problema

A Galahu Store tem um sistema que registra os clientes, pedidos, pagamentos e entregas num banco transacional sem chaves estrangeiras nem restrições de integridade (limitação condicionada). Dessaa forma, os dados chegam com vários erros como: CPF inválido, preço negativo, pedidos duplicados, datas impossíveis (AC), e referências sem origem, e não há um lugar confiável para fazer essa análise. Dessa forma, a gestão não consegue responder com segurança algumas perguntas básicas do negócio.

## Perguntas de negócio

1. Quanto faturamos por dia e por mês?
2. Qual o ticket médio, e como ele varia por estado?
3. Quais categorias e produtos mais vendem?
4. Quantos pedidos atrasam, e em quais estados?
5. Quantos pedidos são cancelados, e em que etapa?

### Respostas

Obtidas em 02/12/2026 por SQL sobre a camada Gold. Os recortes por mês, UF, produto e etapa também foram conferidos no Genie:

| Pergunta | Resposta |
|---|---|
| 1 · Quanto faturamos por dia e por mês? | **R$ 5.880.559,96** em 1.354 pedidos faturados, de 04/06 a 02/12/2026: média de **R$ 32.310,77 por dia**. Por mês: jun R$ 372,6 mil · jul R$ 374,7 mil · ago R$ 564,7 mil · set R$ 700,3 mil · out R$ 1,28 mi · **nov R$ 2,56 mi** (maior mês; melhor dia 30/11, com R$ 436.910,33) · dez R$ 24,6 mil (2 dias) |
| 2 · Qual o ticket médio, e como varia por estado? | **R$ 4.343,10** no geral. Por UF, vai de R$ 2.661,25 (AC) a R$ 11.520,67 (RR, só 3 pedidos); depois de RR vêm TO (R$ 6.417,24) e MS (R$ 5.679,98) |
| 3 · Quais categorias e produtos mais vendem? | Categorias, por faturamento: **Placas de vídeo** (R$ 2.001.824,70), Processadores (R$ 652.632,42) e Placas-mãe (R$ 483.202,50). Produtos, por unidades: **Crucial P3 800** (41), Kingston Fury Beast 580 (37) e Noctua NH 570 (36) |
| 4 · Quantos pedidos atrasam, e em quais estados? | **149 de 1.076** entregas concluídas atrasaram (**13,8%**), com média de 4,0 dias de atraso. Entre as UFs com 20 entregas ou mais, as maiores taxas são PA (41,0%), PI (36,7%) e CE (31,1%) |
| 5 · Quantos pedidos são cancelados, e em que etapa? | **335 de 1.918** pedidos (**17,5%**). Por etapa: aguardando pagamento 218 (65,1%), pago 60 (17,9%), não identificada 30 (9,0%) e enviado 27 (8,1%) |

![Painel comercial da Galahu Store no AI/BI Dashboard](dashboards/painel_comercial.png)

*AI/BI Dashboard "Galahu Store · Painel comercial": KPIs com tendência mensal, faturamento por mês, etapa do cancelamento e ticket médio por UF, com filtros de período e UF.*

## Arquitetura

```mermaid
flowchart LR
    G["Gerador Python<br/>(Faker pt_BR, ~8% inválidos)"] -->|seed / incremental| S[("Supabase<br/>Postgres, 8 tabelas")]
    S -->|JDBC incremental<br/>por updated_at| B

    subgraph DBX["Databricks Free Edition · catálogo ecommerce"]
        direction LR
        B["Bronze<br/>cópia fiel, append"] --> SV["Silver<br/>tipagem, limpeza,<br/>dedup, MERGE"]
        SV --> Q["Quarentena<br/>registro + motivo"]
        SV --> GD["Gold<br/>modelo estrela<br/>+ agregadas"]
        GD --> A["Auditoria<br/>46 checagens SQL"]
    end

    GD --> D["AI/BI Dashboard"]
    GD --> GN["Genie"]
```

| Camada | Notebook | O que faz |
|---|---|---|
| Origem | — | Supabase com 8 tabelas (`clientes`, `enderecos`, `categorias`, `produtos`, `pedidos`, `itens_pedido`, `pagamentos`, `entregas`), criadas por migration, sem foreign keys FKs e nenhum CHECKs, de propósito. Um trigger mantém `updated_at` |
| Bronze | `01_bronze` | Leitura JDBC incremental de cada tabela (`updated_at` maior que o maior valor já ingerido), gravada utilizando o append com colunas de controle |
| Silver | `02_silver` | Tipagem, padronização, deduplicação pela versão mais recente e `MERGE` por chave id. Registros reprovados vão para a tabela `quarentena`, com o motivo. Uma reconciliação é executada e falha o notebook se a camada Bronze for diferente da Silver + quarentena |
| Gold | `03_gold` | Modelo estrela (Star Schema): `dim_cliente`, `dim_produto`, `dim_data`, `fato_pedidos`, `fato_itens_pedido`, mais as tabelas agregadas `agg_vendas_diarias` e `agg_entregas`. Só as tabelas que respondem as 5 perguntas do negócio |
| Auditoria | `04_auditoria` | 46 checagens em SQL (chave única, não nulo, não negativo, integridade e reconciliação entre camadas). Qualquer falha irá interromper a execução com erro |
| Orquestração | — | Databricks Job `pipeline_ecommerce` ([`jobs/pipeline_ecommerce.json`](jobs/pipeline_ecommerce.json)): bronze → silver → gold → auditoria, compute serverless, cada tarefa é dependente uma da outra e só roda se a anterior teve sucesso |
| Consumo | — | AI/BI Dashboard "Galahu Store · Painel comercial" ([`dashboards/painel_comercial.lvdash.json`](dashboards/painel_comercial.lvdash.json)), com filtros de período e UF, e um espaço do agente Genie com regras de negócio e consultas de exemplo que já foram validadas |

### Onde cada pergunta é respondida

| Pergunta | Tabela da Gold |
|---|---|
| 1 · Faturamento por dia e mês | `agg_vendas_diarias` (+ `dim_data`) |
| 2 · Ticket médio por UF | `fato_pedidos` |
| 3 · Categorias e produtos | `fato_itens_pedido` (+ `dim_produto`) |
| 4 · Atrasos por UF | `agg_entregas` |
| 5 · Etapa do cancelamento | `fato_pedidos` (`etapa_cancelamento`) |

## Stack

Databricks Free Edition (Unity Catalog, notebooks, Jobs, AI/BI Dashboard, Genie) · Supabase (Postgres) · Python 3.12 + Faker · Databricks CLI · Supabase CLI · Claude Code

## Desenvolvimento com Claude Code e agentes

O projeto foi construído com o Claude Code dentro de fluxo orientado por especificações seguindo as boas práticas de um projeto como em um time de engenharia de dados: decisões levantadas em uma entrevista, spec e tickets no GitHub Issues (para ter o backlog), um ticket implementado por vez e cada entrega conferida por agentes antes do commit.

```mermaid
flowchart LR
    GM["/grill-me<br/>decisões"] --> SP["/to-spec<br/>spec #2"]
    SP --> TK["/to-tickets<br/>tickets #3 a #14"]
    TK --> IM["/implement<br/>1 ticket"]
    IM --> VF["🔎 verificador<br/>Haiku"]
    VF --> DC["📝 documentador<br/>Sonnet"]
    DC --> CR["/code-review"]
    CR --> CM["aprovação<br/>+ commit"]
    CM -->|próximo ticket| IM
```

| Agente | Modelo | Papel |
|---|---|---|
| Sessão principal | Opus | Planeja, implementa o ticket, testa as consultas antes de gravar e revisa o código |
| [`verificador`](.claude/agents/verificador.md) | Haiku | Roda os testes e confere contagens, esquemas e configurações no Databricks e no Supabase; só lê, não edita nem cria recursos |
| [`documentador`](.claude/agents/documentador.md) | Sonnet | Escreve a doc da etapa em `docs/aprendizado/` e atualiza o glossário a partir do que foi executado |

- **Modelo certo para cada tarefa:** verificação é mecânica e roda no modelo mais barato; documentação exige redação e roda num modelo intermediário.
- **Independência:** quem verifica não é quem implementou, e a doc parte do relatório de verificação.
- **Plugin oficial da Databricks:** as skills `databricks-core`, `databricks-aibi-dashboards` e `databricks-genie-agents` trazem a documentação atual de cada produto para o assistente.
- **Configs do Projeto:** o [`CLAUDE.md`](CLAUDE.md) define convenções e escopo; o [`.claude/settings.json`](.claude/settings.json) libera só comandos de leitura e teste e bloqueia a leitura do `.env`.

O processo completo, com o que cada agente conferiu e os problemas reais do fluxo, está em [11 · Desenvolvimento com Claude Code](docs/aprendizado/11-desenvolvimento-com-claude-code.md).

## Formação / Certificações

| Curso | Instituição | Onde aparece no projeto |
|---|---|---|
| Databricks Fundamentals | Databricks Academy | Medalhão, Unity Catalog, Jobs, AI/BI Dashboard e Genie |
| Claude Code 101 | Anthropic Academy | `CLAUDE.md`, skills e fluxo spec → tickets → implementação |
| Introduction to subagents | Anthropic Academy | Subagentes `verificador` e `documentador` |

## Estrutura do repositório

```
generator/        gerador de dados (seed e incremental)
tests/            testes do gerador (pytest, sem banco)
supabase/         migrations da origem
scripts/          criação do catálogo e dos schemas
notebooks/        01_bronze, 02_silver, 03_gold, 04_auditoria (+ testes de conexão)
jobs/             definição do Job
dashboards/       definição do AI/BI Dashboard
docs/aprendizado/ documentação técnica por etapa
docs/glossario.md glossário
```

## Como executar

Os comandos abaixo são para PowerShell, no Windows. Os valores entre `<>` são do seu ambiente. No PowerShell, a Supabase CLI é chamada como `npx.cmd`, porque a política de execução padrão bloqueia o `npx.ps1`.

### Pré-requisitos

- Workspace do Databricks Free Edition e projeto no Supabase.
- Python 3.12 com [uv](https://docs.astral.sh/uv/), Node.js (para o `npx`) e Databricks CLI.

### 1. Dependências e logins

```powershell
uv sync
npm install
databricks auth login --host <workspace-url> --profile ecommerce
npx.cmd supabase login
```

### 2. Origem no Supabase

```powershell
npx.cmd supabase link --project-ref <project-ref>
npx.cmd supabase db push
```

### 3. Gerador de dados

Copie `.env.example` para `.env` e preencha `SUPABASE_DB_URL` (session pooler, porta 5432). O `.env` fica fora do Git.

```powershell
uv run pytest
uv run python -m generator seed
```

### 4. Segredos e catálogo no Databricks

O secret scope `supabase` guarda `jdbc_url`, `usuario` e `senha`. Cada `put-secret` pede o valor no terminal:

```powershell
databricks secrets create-scope supabase --profile ecommerce
databricks secrets put-secret supabase jdbc_url --profile ecommerce
databricks secrets put-secret supabase usuario --profile ecommerce
databricks secrets put-secret supabase senha --profile ecommerce
powershell -ExecutionPolicy Bypass -File scripts\criar_catalogo.ps1
```

### 5. Notebooks e Job

```powershell
databricks workspace mkdirs /Shared/galahu-store/notebooks --profile ecommerce
foreach ($n in "01_bronze", "02_silver", "03_gold", "04_auditoria") {
    databricks workspace import "/Shared/galahu-store/notebooks/$n" --file "notebooks/$n.py" --language PYTHON --format SOURCE --overwrite --profile ecommerce
}
databricks jobs create --json "@jobs/pipeline_ecommerce.json" --profile ecommerce -o json
databricks jobs run-now <job_id> --profile ecommerce
```

### 6. Dashboard e Genie

- **Dashboard:** criado a partir de `dashboards/painel_comercial.lvdash.json` e publicado com credenciais embutidas. Os comandos estão em [09-dashboard.md](docs/aprendizado/09-dashboard.md#3-definição-versionada).
- **Genie:** espaço sobre as 7 tabelas de `ecommerce.gold`, com as regras de negócio, as consultas de exemplo e as perguntas sugeridas descritas em [10-genie.md](docs/aprendizado/10-genie.md).

### 7. Novas cargas

```powershell
uv run python -m generator incremental
databricks jobs run-now <job_id> --profile ecommerce
```

O notebook Bronze irá ler só o que mudou, e a Silver aplica as mudanças através do `MERGE`.

## Documentação

| Doc | Conteúdo |
|---|---|
| [00 · Fundação](docs/aprendizado/00-fundacao.md) | Ferramentas, autenticação e estrutura do repositório |
| [01 · Origem no Supabase](docs/aprendizado/01-origem-supabase.md) | Migration, secret scope e teste JDBC |
| [02 · Gerador](docs/aprendizado/02-gerador.md) | Modos `seed` e `incremental`, sujeira injetada e testes |
| [03 · Catálogo](docs/aprendizado/03-catalogo.md) | Catálogo `ecommerce` e schemas do medalhão |
| [04 · Bronze](docs/aprendizado/04-bronze.md) | Ingestão JDBC incremental |
| [05 · Silver](docs/aprendizado/05-silver.md) | Limpeza, deduplicação, MERGE e quarentena |
| [06 · Gold](docs/aprendizado/06-gold.md) | Modelo estrela e tabelas agregadas |
| [07 · Auditoria](docs/aprendizado/07-auditoria.md) | Checagens de qualidade em SQL |
| [08 · Job](docs/aprendizado/08-job.md) | Orquestração do pipeline |
| [09 · Dashboard](docs/aprendizado/09-dashboard.md) | AI/BI Dashboard |
| [10 · Genie](docs/aprendizado/10-genie.md) | Espaço Genie e validação das perguntas |
| [11 · Desenvolvimento com Claude Code](docs/aprendizado/11-desenvolvimento-com-claude-code.md) | Spec, tickets, subagentes e revisão |
| [Glossário](docs/glossario.md) | Termos técnicos do projeto |
