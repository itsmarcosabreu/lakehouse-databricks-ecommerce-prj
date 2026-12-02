# 07 · Auditoria de qualidade

## Contexto

A Etapa 7 (ticket #10) entrega o notebook `notebooks/04_auditoria.py`, última etapa do pipeline. Ele confere a qualidade das camadas Silver e Gold depois que elas são construídas e interrompe a execução com erro se alguma checagem falhar. Num Job, o erro marca a tarefa como falha, o que impede que dados inconsistentes sejam consumidos sem aviso pelo dashboard e pelo Genie.

O notebook só lê: não cria nem altera tabelas. Cria apenas views temporárias, que existem durante a execução. A saída é uma tabela com as colunas `tipo`, `tabela`, `regra` e `falhas`, em que `falhas` é o número de linhas que violam a regra.

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Local das checagens | Notebook separado (`04_auditoria`), independente das conferências do `02_silver` e do `03_gold` | Confiar só nas conferências de cada notebook | As conferências internas validam o que o próprio notebook acabou de construir. A auditoria não reutiliza o código que gera os dados e olha as camadas em conjunto, inclusive Bronze contra Silver e Gold |
| Exibição do resultado | Tabela inteira exibida antes do `assert_true` | Falhar direto na primeira checagem | Mostra todas as falhas de uma vez, não só a primeira |
| Mecanismo de falha | `assert_true(falhas = 0, mensagem)` na célula final | Lançar exceção em Python | SQL puro, sem lógica adicional. A mensagem traz tipo, tabela e regra |
| Linguagem | SQL puro (`%sql`) | PySpark | As checagens são contagens e junções; em SQL cada regra fica legível em uma linha |
| Persistência | Views temporárias (`create or replace temp view`) | Gravar o resultado em tabela | O notebook não grava nada. A tabela de resultado seria mais um objeto para manter, e a Gold deve conter só as tabelas das 5 perguntas |
| Organização | Uma view por tipo de checagem, reunidas na view `auditoria` | Uma única consulta com todas as checagens | Cada bloco tem markdown próprio explicando a regra |

## Implementação

### 1. Estrutura do notebook

O notebook segue o formato Databricks source, com markdown no início (objetivo, entradas e saídas) e entre os blocos de lógica. Cada bloco cria uma view temporária com as colunas `tipo`, `tabela`, `regra` e `falhas`:

| View | Tipo | Checagens | O que confere |
|---|---|---|---|
| `auditoria_chaves` | `chave_unica` | 15 | `count(*) - count(distinct chave)` nas 8 tabelas da Silver e em 7 da Gold. Na `agg_entregas` a chave é composta (`uf` + `data_entrega`) |
| `auditoria_nulos` | `nao_nulo` | 8 | `count_if(coluna is null)` em chaves e chaves estrangeiras de 6 tabelas da Silver e 2 fatos da Gold |
| `auditoria_negativos` | `nao_negativo` | 7 | Preços, quantidades e valores maiores ou iguais a zero, na Silver e na Gold |
| `auditoria_integridade` | `integridade` | 5 | `left anti join` do fato para a dimensão: cada linha sem par é uma falha |
| `auditoria_reconciliacao` | `reconciliacao` | 11 | Contagens que devem bater entre as camadas (detalhe abaixo) |

Total: 46 checagens, reunidas com `union all` na view `auditoria`.

As 5 checagens de integridade são `fato_pedidos` (`cliente_id` em `dim_cliente`, `data_pedido` em `dim_data`) e `fato_itens_pedido` (`pedido_id` em `fato_pedidos`, `produto_id` em `dim_produto`, `data_pedido` em `dim_data`).

As 11 checagens de reconciliação:

- **Bronze → Silver (8):** para cada tabela, as chaves distintas da Bronze são iguais às linhas da Silver mais as linhas da quarentena (`tabela_origem`). `falhas` é a diferença absoluta.
- **Silver → Gold (2):** `fato_pedidos` tem o mesmo número de linhas que `silver.pedidos`, e `fato_itens_pedido` tem o mesmo número de itens ativos (`deleted_at` nulo) da Silver. `falhas` é a diferença absoluta.
- **Gold (1):** o faturamento total de `agg_vendas_diarias` é igual à soma de `valor_total` dos pedidos faturados em `fato_pedidos`. `falhas` é 1 quando os valores diferem e 0 quando são iguais.

### 2. Interrupção em caso de falha

A última célula consulta a view `auditoria` com:

```sql
select assert_true(
    falhas = 0,
    concat('Auditoria falhou: ', tipo, ' em ', tabela, ' (', regra, '): ', falhas, ' falha(s)')
) as resultado
from auditoria
```

Se alguma linha tiver `falhas > 0`, `assert_true` lança `USER_RAISED_EXCEPTION` (SQLSTATE `P0001`) com a mensagem acima. O erro interrompe o notebook e, num Job, marca a tarefa como falha. Quando todas as checagens passam, a coluna `resultado` vem nula.

O mecanismo de falha foi testado separadamente com uma consulta que força a condição falsa:

```sql
select assert_true(1 = 0, 'teste')
```

A consulta gerou o erro esperado.

### 3. Envio e execução

O notebook foi enviado ao workspace e executado como execução avulsa no compute serverless:

```bash
databricks workspace import /Users/<seu-email>/galahu-store/notebooks/04_auditoria --file notebooks/04_auditoria.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
databricks jobs submit --profile ecommerce --json @submit.json
```

O arquivo `submit.json` define uma tarefa de notebook, sem cluster, o que faz a execução usar o compute serverless:

```json
{
  "run_name": "04_auditoria (execucao avulsa)",
  "tasks": [
    {
      "task_key": "auditoria",
      "notebook_task": { "notebook_path": "/Users/<seu-email>/galahu-store/notebooks/04_auditoria" }
    }
  ]
}
```

`jobs submit` aguarda o fim da execução e devolve o estado final (`TERMINATED` / `SUCCESS`).

## Resultado

- **Execução:** a execução completa no Databricks terminou com `SUCCESS`.
- **Checagens:** 46, todas com 0 falhas (15 `chave_unica`, 8 `nao_nulo`, 7 `nao_negativo`, 5 `integridade`, 11 `reconciliacao`).
- **Exemplo de reconciliação:** na tabela `pedidos`, a Bronze tem 2.300 chaves distintas, iguais a 1.792 na Silver mais 508 na quarentena.
- **Teste do mecanismo de falha:** `select assert_true(1 = 0, 'teste')` gerou o erro `USER_RAISED_EXCEPTION`.
- **Testes:** `uv run pytest` com 22 passed.

## Problemas encontrados

Nenhum.

## Referências

- Databricks, função `assert_true`: https://docs.databricks.com/aws/en/sql/language-manual/functions/assert_true
- Databricks, `CREATE VIEW` (views temporárias): https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-view
- Databricks, `JOIN` (`left anti join`): https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-qry-select-join
- Databricks, função `count_if`: https://docs.databricks.com/aws/en/sql/language-manual/functions/count_if
