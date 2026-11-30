# CLAUDE.md

Instruções do projeto para o Claude Code.

## Projeto

Lakehouse da **Galahu Store**, um e-commerce fictício de peças de computador.

- **Origem (OLTP):** Supabase (Postgres) com 8 tabelas: `clientes`, `enderecos`, `categorias`, `produtos`, `pedidos`, `itens_pedido`, `pagamentos`, `entregas`. Não há FKs nem CHECKs, de propósito: a validação acontece no lakehouse.
- **Gerador:** `generator/`, um script Python local (Faker `pt_BR`) com os modos `seed` e `incremental`. Injeta ~8% de registros inválidos.
- **Lakehouse:** Databricks Free Edition (serverless), catálogo `ecommerce` com os schemas `bronze`, `silver` e `gold`.
- **Notebooks:** `notebooks/01_bronze` (JDBC incremental por `updated_at`) → `02_silver` (tipagem, limpeza, dedup, MERGE, quarentena) → `03_gold` (modelo estrela + agregadas) → `04_auditoria` (checagens SQL que falham com erro).
- **Orquestração:** Databricks Job definido em `jobs/pipeline_ecommerce.json`, criado pela CLI.
- **Consumo:** AI/BI Dashboard e Genie sobre a camada Gold.

## Decisões de arquitetura

O projeto usa apenas recursos nativos do Databricks Free Edition e do Supabase, operados pelas CLIs:

- **Orquestração:** Databricks Job. Não há pipeline de CI externo.
- **Provisionamento:** recursos criados pela Databricks CLI e por migrations do Supabase.
- **Ambiente único:** catálogo `ecommerce`, alinhado ao workspace único da Free Edition.
- **Processamento:** notebooks por camada, que dão visibilidade e controle de execução de cada etapa do medalhão.
- **Dimensões:** guardam o valor atual de cada registro (SCD Tipo 1), o que basta para as perguntas de negócio.

Mudanças nessas decisões devem ser discutidas antes da implementação.

## Convenções

- **Idioma:** tabelas, colunas, notebooks, comentários e docs em português. Funções, variáveis e módulos Python em inglês.
- **Python:** 3.12, gerenciado com `uv` (`uv sync`, `uv run ...`). Testes com `uv run pytest`.
- **Supabase CLI:** sempre via `npx supabase ...` (versão fixada no `package.json`). Schema só por migrations em `supabase/migrations/`.
- **Databricks CLI:** sempre com `--profile ecommerce`.
- **Notebooks:** formato *Databricks source* (`.py` com `# Databricks notebook source` e `# COMMAND ----------`). Cada notebook abre com uma célula markdown (objetivo, entradas, saídas) e tem markdown entre os blocos de lógica.
- **Gold:** responde às 5 perguntas de negócio do README, sem tabelas além delas.

## Segurança

- Nunca digite, imprima ou commite credenciais. Logins (`databricks auth login`, `npx supabase login`) e senhas ficam com o usuário.
- Segredos locais ficam em `.env` (ignorado pelo Git). No Databricks, ficam em secret scope e são lidos com `dbutils.secrets.get`.
- Antes de cada commit, confira com `git status` que nenhum arquivo ignorado ou sensível foi incluído.

## Fluxo de trabalho

1. O backlog fica no GitHub Issues (spec gerada com `/to-spec`, tickets com `/to-tickets`).
2. Um ticket por vez, com `/implement`. Não use `/implement-spec`, porque o trabalho é sequencial.
3. Ao final de cada ticket:
   - o subagente `verificador` roda os testes e as conferências
   - o `documentador` atualiza `docs/aprendizado/`
   - roda `/code-review`
   - o usuário aprova
   - **um commit por etapa**
4. A seção "Problemas encontrados" das docs registra apenas problemas que realmente ocorreram.

## Subagentes (`.claude/agents/`)

| Agente | Modelo | Uso |
|---|---|---|
| `verificador` | haiku | Rodar testes, conferir contagens e esquemas, e reportar o que passou ou falhou |
| `documentador` | sonnet | Escrever e atualizar `docs/aprendizado/` a partir do que foi executado |

## Plugin

O plugin oficial da Databricks (`databricks aitools install`) está habilitado em `.claude/settings.json`. Para tarefas de Databricks, carregue primeiro a skill `databricks-core` e depois a skill do produto (Unity Catalog, Jobs, Dashboards, Genie).

## Agent skills

### Issue tracker

Spec e tickets no GitHub Issues deste repositório, via `gh`. Ver `docs/agents/issue-tracker.md`.

### Triage labels

As cinco labels padrão (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). Ver `docs/agents/triage-labels.md`.

### Domain docs

Contexto único: glossário em `docs/glossario.md` e ADRs em `docs/adr/`. Ver `docs/agents/domain.md`.
