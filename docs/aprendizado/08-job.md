# 08 · Job `pipeline_ecommerce`

## Contexto

A Etapa 8 (ticket #11) entrega a orquestração do pipeline: um Databricks Job, definido em `jobs/pipeline_ecommerce.json`, que executa em sequência os quatro notebooks (Bronze, Silver, Gold e auditoria). Até aqui cada notebook rodava isolado. O Job passa a ser o ponto único de execução e garante a ordem e a parada em caso de falha: se uma etapa falha, as seguintes não rodam. Em particular, uma falha da auditoria marca o Job como falho.

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Definição | JSON versionado em `jobs/pipeline_ecommerce.json`, criado pela Databricks CLI | Criar o Job pela interface do workspace | A definição fica no repositório e pode ser comparada com o que existe no Databricks |
| Estrutura | 4 tarefas de notebook encadeadas por `depends_on` (bronze → silver → gold → auditoria) | Um único notebook que chama os demais | Cada camada aparece como tarefa própria, com estado e log individuais |
| Condição de execução | `run_if` padrão (`ALL_SUCCESS`): a tarefa só roda se a anterior teve sucesso | Executar sempre (`ALL_DONE`) | Evita construir a Silver sobre uma Bronze incompleta, por exemplo |
| Compute | Nenhum cluster declarado, o que usa o compute serverless | Cluster de Job dedicado | Alinhado à Free Edition, sem provisionar nada |
| Concorrência | `max_concurrent_runs: 1` | Permitir execuções simultâneas | Evita dois `MERGE` simultâneos sobre as mesmas tabelas |
| Timeout | `timeout_seconds: 3600` | Sem limite | Limita uma execução travada a 1 hora |
| Local dos notebooks | `/Shared/galahu-store/notebooks` | Pasta do usuário (`/Users/<seu-email>/...`) | O caminho do Job fica no JSON versionado; a pasta do usuário incluiria o e-mail no arquivo |

Nas etapas anteriores, os notebooks eram enviados à pasta do usuário no workspace. A partir desta etapa, a cópia usada pelo Job fica em `/Shared/galahu-store/notebooks`. Os envios feitos nas etapas anteriores não foram alterados.

## Implementação

### 1. Envio dos notebooks

```bash
databricks workspace mkdirs /Shared/galahu-store/notebooks
databricks workspace import /Shared/galahu-store/notebooks/01_bronze --file notebooks/01_bronze.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
databricks workspace import /Shared/galahu-store/notebooks/02_silver --file notebooks/02_silver.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
databricks workspace import /Shared/galahu-store/notebooks/03_gold --file notebooks/03_gold.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
databricks workspace import /Shared/galahu-store/notebooks/04_auditoria --file notebooks/04_auditoria.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
```

### 2. Definição do Job

O arquivo `jobs/pipeline_ecommerce.json` declara as quatro tarefas. Cada uma, exceto a primeira, tem `depends_on` apontando para a anterior:

```json
{
  "task_key": "silver",
  "depends_on": [{ "task_key": "bronze" }],
  "notebook_task": { "notebook_path": "/Shared/galahu-store/notebooks/02_silver", "source": "WORKSPACE" }
}
```

### 3. Criação

No PowerShell, o argumento que começa com `@` precisa estar entre aspas, porque o PowerShell trata `@` como operador:

```powershell
databricks jobs create --json "@jobs/pipeline_ecommerce.json" --profile ecommerce -o json
```

O comando foi executado uma única vez: cada `jobs create` gera um Job novo, mesmo com o mesmo nome.

### 4. Execução

```bash
databricks jobs run-now <job_id> --profile ecommerce -o json
```

O comando espera o fim da execução (timeout padrão de 20 minutos).

### 5. Validação

Foram feitas três execuções em 02/12/2026.

**Execução após carga incremental.** Depois de `uv run python -m generator incremental`, o Job rodou com as 4 tarefas em `SUCCESS`.

**Teste de falha.** Uma linha de falha proposital foi acrescentada temporariamente à view `auditoria`, na cópia do notebook no workspace (não no arquivo local):

```sql
union all select 'teste', 'teste', 'falha proposital', 1
```

Bronze, Silver e Gold terminaram com `SUCCESS` e a tarefa `auditoria` falhou com a mensagem abaixo, o que marcou o Job como falho:

```
[USER_RAISED_EXCEPTION] Auditoria falhou: teste em teste (falha proposital): 1 falha(s)
```

**Restauração.** O notebook original foi reenviado com `workspace import --overwrite` e o Job foi executado de novo, com as 4 tarefas em `SUCCESS`. A cópia do workspace foi conferida contra o arquivo local e são iguais, exceto pela quebra de linha final.

## Resultado

- **Job:** 1 único Job com o nome `pipeline_ecommerce`; a definição no Databricks é igual ao arquivo `jobs/pipeline_ecommerce.json`.
- **Execução após carga incremental:** `SUCCESS`, com as 4 tarefas em `SUCCESS`.

  | Medida | Antes | Depois |
  |---|---|---|
  | Pedidos, chaves na Bronze | 2.300 | 2.450 |
  | Pedidos na Silver | 1.792 | 1.918 |
  | Pedidos na quarentena | 508 | 532 |
  | Faturamento | R$ 5.626.446,39 | R$ 5.880.559,96 |

  `fato_pedidos` ficou com 1.918 linhas, igual à Silver, e `agg_vendas_diarias` passou a ir até 2026-12-02.
- **Teste de falha:** Bronze, Silver e Gold em `SUCCESS`; `auditoria` em `FAILED` com `USER_RAISED_EXCEPTION`; Job marcado como falho.
- **Execução final, após restaurar o notebook:** `SUCCESS`, com as 4 tarefas em `SUCCESS`.
- **Testes:** `uv run pytest` com 22 passed.

Observação sobre o teste de falha: a tarefa `auditoria` registrou duas tentativas na execução (`attempt` 0 e 1), ambas `FAILED`, sem reparo manual. Na listagem, o estado de ciclo de vida da execução apareceu como `INTERNAL_ERROR`, com a tarefa em `TERMINATED` / `FAILED`. A causa desse estado e da segunda tentativa não foi investigada.

## Problemas encontrados

Nenhum.

## Referências

- Databricks, Jobs: https://docs.databricks.com/aws/en/jobs/
- Databricks, configurar tarefas e dependências (`depends_on`, `run_if`): https://docs.databricks.com/aws/en/jobs/configure-task
- Databricks, tarefa de notebook em Jobs: https://docs.databricks.com/aws/en/jobs/notebook
- Databricks CLI, comando `jobs`: https://docs.databricks.com/aws/en/dev-tools/cli/reference/jobs-commands
- Databricks CLI, comando `workspace`: https://docs.databricks.com/aws/en/dev-tools/cli/reference/workspace-commands
