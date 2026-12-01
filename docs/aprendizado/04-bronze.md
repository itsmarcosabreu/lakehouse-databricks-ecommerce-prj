# 04 · Bronze: ingestão JDBC incremental

## Contexto

A Etapa 4 (ticket #6) entrega a primeira camada do medalhão: a Bronze, que copia as 8 tabelas de origem do Supabase para `ecommerce.bronze` sem transformar os dados. Ela existe para desacoplar a origem OLTP das camadas seguintes: a Silver passa a ler do lakehouse, e não do Postgres, e a Bronze guarda o histórico das versões de cada linha como chegou.

Entregas da etapa:

- Notebook `notebooks/01_bronze.py`, em formato Databricks source.
- 8 tabelas Delta gerenciadas em `ecommerce.bronze`, com o mesmo nome das tabelas de origem: `categorias`, `produtos`, `clientes`, `enderecos`, `pedidos`, `itens_pedido`, `pagamentos` e `entregas`.
- Duas colunas de controle em cada tabela: `_ingerido_em` (momento da carga) e `_tabela_origem` (origem no formato `public.<tabela>`).
- Resumo da execução por tabela (modo, watermark, linhas gravadas e total acumulado) e uma conferência que falha o notebook se alguma tabela Bronze não existir.

A primeira execução faz carga completa. As seguintes leem somente as linhas com `updated_at` maior que a watermark da tabela Bronze correspondente. A limitação de `now()` no início da transação, que afeta essa estratégia, está descrita em [01 · Origem no Supabase](01-origem-supabase.md#limitação-conhecida-transações-concorrentes-com-a-ingestão).

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Armazenamento da watermark | `max(updated_at)` da própria tabela Bronze | Tabela de controle de watermark separada | Não há estado extra para manter. É consistente porque cada append é atômico: a watermark só avança junto com os dados gravados |
| Onde filtrar | No Postgres, pela opção `query` do JDBC (`select * from public.<tabela> where updated_at > timestamptz '<watermark>'`) | Ler a tabela inteira e filtrar no Spark | O filtro usa o índice de `updated_at` criado pela migration e reduz o tráfego: só linhas novas ou alteradas atravessam a rede |
| Formato da watermark | Texto com fuso e microssegundos (`yyyy-MM-dd HH:mm:ss.SSSSSSXXX`), comparado como `timestamptz` | Passar o timestamp sem fuso | A comparação independe do fuso da sessão Spark e preserva a precisão do Postgres |
| Modo de escrita | `append` | `MERGE` na Bronze | A Bronze guarda as versões como vieram; a deduplicação pela versão mais recente é responsabilidade do MERGE da Silver, conforme a spec |
| Mudança de esquema na origem | Sem `mergeSchema`: uma coluna nova na origem faz o `append` falhar | `.option("mergeSchema", "true")`, que incorpora colunas novas automaticamente | Uma mudança de esquema no Supabase é tratada como evento a revisar (ajuste da Bronze e da Silver), e não absorvida em silêncio |
| Colunas de controle | Prefixo `_` (`_ingerido_em`, `_tabela_origem`) | Sem prefixo | Separa visualmente os metadados de ingestão das colunas de origem |
| Leitura vazia | Não grava commit | Gravar sempre | Reexecutar sem dados novos não polui o histórico Delta |
| Carga completa com origem vazia | A escrita sempre acontece | Pular a escrita quando não há linhas | Garante que a tabela seja criada mesmo que a origem esteja vazia |
| Contagem de linhas gravadas | Métricas do último commit (`describe history <tabela> limit 1`, `operationMetrics.numOutputRows`) | Contar o DataFrame antes de gravar ou reler a origem | Evita uma segunda leitura da origem, que poderia divergir da primeira |
| Resumo e conferência | Resumo por tabela e `assert` que as 8 tabelas existem | Sem conferência final | O notebook falha com erro se alguma tabela estiver ausente |

Nota sobre a contagem de linhas: o rascunho inicial usava `df.cache()` para contar e depois gravar. O ponto foi identificado na revisão do código, antes da primeira execução (não houve erro em execução), e a chamada foi substituída pelas métricas do commit Delta, porque o compute serverless não suporta a API de cache do Spark.

## Implementação

### 1. Estrutura do notebook

O notebook segue o formato Databricks source, com markdown no início e entre os blocos de lógica:

1. **Configuração e credenciais:** lê `jdbc_url`, `usuario` e `senha` do secret scope `supabase` com `dbutils.secrets.get` e monta as opções do conector (`url`, `user`, `password` e `driver = org.postgresql.Driver`).
2. **Watermark** (`read_watermark`): se a tabela Bronze não existe, retorna `None`; caso contrário, retorna `max(updated_at)` formatado como texto com fuso e microssegundos. Uma tabela existente sem linhas também resulta em leitura completa.
3. **Leitura da origem** (`read_source`): monta `select * from public.<tabela>`, com `where updated_at > timestamptz '<watermark>'` quando há watermark, e lê com `spark.read.format("jdbc")` e a opção `query`. Linhas com `deleted_at` preenchido também são lidas, porque o soft delete é um UPDATE na origem e precisa chegar à Silver.
4. **Escrita** (`ingest_table`): acrescenta `_ingerido_em` (`current_timestamp()`) e `_tabela_origem`, e grava com `format("delta")`, `mode("append")` e `saveAsTable`. Na carga completa, grava sempre; na incremental, só se `df.isEmpty()` for falso. Depois lê o número de linhas gravadas nas métricas do último commit.
5. **Execução e conferência:** carrega as 8 tabelas de forma independente, exibe o resumo e executa o `assert`.

Como cada `append` é uma transação Delta, uma falha no meio de uma tabela não deixa carga parcial, e a próxima execução retoma da watermark de cada tabela.

### 2. Envio ao workspace

```bash
databricks workspace import /Users/<seu-email>/galahu-store/notebooks/01_bronze --file notebooks/01_bronze.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
```

O notebook foi executado com Run all no compute serverless.

### 3. Sequência de teste

1. Run all com a Bronze vazia: carga completa.
2. Run all de novo, sem dados novos.
3. Geração de dados novos na origem:

   ```bash
   uv run python -m generator incremental
   ```

   O gerador usou a semente 1945192008.
4. Run all de novo.

### 4. Conferência por lote

A distribuição das linhas por lote foi consultada no SQL warehouse, agrupando por `_tabela_origem` e `_ingerido_em`, e comparada com o número de linhas inseridas e atualizadas que o gerador informou.

## Problemas encontrados

Nenhum erro ocorreu durante as execuções. O único ajuste de implementação está registrado na nota da seção Decisões (substituição de `df.cache()`, identificada na revisão do código antes da primeira execução).

## Resultado

Evidências coletadas em 01/12/2026.

**Linhas por lote de `_ingerido_em`:**

| Tabela | Carga completa | Incremental (passo 4) | Esperado pelo gerador (inseridas + atualizadas) |
|---|---|---|---|
| `categorias` | 10 | sem lote | 0 + 0 |
| `produtos` | 150 | 7 | 0 + 7 |
| `clientes` | 520 | 20 | 20 + 0 |
| `enderecos` | 625 | 25 | 25 + 0 |
| `pedidos` | 2150 | 296 | 150 + 146 |
| `itens_pedido` | 3765 | 275 | 275 + 0 |
| `pagamentos` | 2150 | 238 | 150 + 88 |
| `entregas` | 1675 | 136 | 76 + 60 |

- Em cada lote, o número de linhas é igual ao de ids distintos.
- O passo 2 (reexecução sem dados novos) não gerou lote nenhum. O histórico Delta de `ecommerce.bronze.pedidos` tem 2 commits: a criação na carga completa e um `WRITE` do incremental. A reexecução sem dados novos não gravou nada.

**Ids distintos na Bronze após o passo 4**, iguais às contagens do Supabase impressas pelo gerador:

| Tabela | Ids distintos |
|---|---|
| `categorias` | 10 |
| `produtos` | 150 |
| `clientes` | 540 |
| `enderecos` | 650 |
| `pedidos` | 2300 |
| `itens_pedido` | 4040 |
| `pagamentos` | 2300 |
| `entregas` | 1751 |

**Esquema de `ecommerce.bronze.pedidos`:** `id` LONG, `cliente_id` LONG, `endereco_id` LONG, `status` STRING, `data_pedido` TIMESTAMP, `valor_frete` DECIMAL, `valor_total` DECIMAL, `created_at`, `updated_at` e `deleted_at` TIMESTAMP, `_ingerido_em` TIMESTAMP e `_tabela_origem` STRING.

**Acúmulo de versões:** a Bronze acumula versões. Uma linha alterada na origem aparece de novo no lote incremental (por exemplo, os 146 pedidos atualizados), de modo que o total de linhas pode superar o de ids distintos. A deduplicação pela versão mais recente fica para o MERGE da Silver.

Conclusão: a Bronze replica as 8 tabelas de origem, lê de forma incremental e idempotente, e conserva o histórico de versões, o que habilita a construção da Silver.

## Referências

- Databricks, leitura de bancos externos via JDBC: https://docs.databricks.com/aws/en/connect/external-systems/jdbc
- Databricks, limitações do compute serverless: https://docs.databricks.com/aws/en/compute/serverless/limitations
- Databricks, histórico de tabelas Delta: https://docs.databricks.com/aws/en/delta/history
- Apache Spark, fontes de dados JDBC: https://spark.apache.org/docs/latest/sql-data-sources-jdbc.html
