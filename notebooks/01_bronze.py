# Databricks notebook source
# MAGIC %md
# MAGIC # 01 · Bronze: ingestão JDBC incremental
# MAGIC
# MAGIC **Objetivo:** copiar as 8 tabelas de origem do Supabase para o schema `ecommerce.bronze`, sem transformar os dados. A primeira execução faz carga completa; as seguintes trazem só as linhas com `updated_at` maior que a watermark da tabela Bronze correspondente.
# MAGIC
# MAGIC **Entradas:**
# MAGIC - Secret scope `supabase`, com as chaves `jdbc_url`, `usuario` e `senha`.
# MAGIC - Tabelas de origem no schema `public` do Supabase: `clientes`, `enderecos`, `categorias`, `produtos`, `pedidos`, `itens_pedido`, `pagamentos` e `entregas`.
# MAGIC
# MAGIC **Saídas:**
# MAGIC - Uma tabela Delta gerenciada por tabela de origem em `ecommerce.bronze`, com o mesmo nome, as colunas de origem e duas colunas de controle:
# MAGIC   - `_ingerido_em`: momento da carga.
# MAGIC   - `_tabela_origem`: tabela de origem no formato `public.<tabela>`.
# MAGIC - Um resumo da execução por tabela.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Configuração e credenciais
# MAGIC
# MAGIC As credenciais vêm do secret scope `supabase` e nunca aparecem no código. A ordem das tabelas segue a dos cadastros para os movimentos, embora cada tabela seja carregada de forma independente.

# COMMAND ----------

from pyspark.sql import functions as F

SECRET_SCOPE = "supabase"
SOURCE_SCHEMA = "public"
TARGET_SCHEMA = "ecommerce.bronze"
TABLES = [
    "categorias",
    "produtos",
    "clientes",
    "enderecos",
    "pedidos",
    "itens_pedido",
    "pagamentos",
    "entregas",
]

jdbc_options = {
    "url": dbutils.secrets.get(SECRET_SCOPE, "jdbc_url"),
    "user": dbutils.secrets.get(SECRET_SCOPE, "usuario"),
    "password": dbutils.secrets.get(SECRET_SCOPE, "senha"),
    "driver": "org.postgresql.Driver",
}

# COMMAND ----------

# MAGIC %md
# MAGIC ## Watermark
# MAGIC
# MAGIC A watermark de cada tabela é o `max(updated_at)` já gravado na Bronze. Quando a tabela Bronze ainda não existe, ou existe sem linhas, não há watermark e a leitura é completa.
# MAGIC
# MAGIC A watermark é formatada como texto com o fuso explícito (por exemplo, `2026-11-30 15:00:00.123456Z`). Assim, o Postgres compara o mesmo instante, qualquer que seja o fuso da sessão do Spark, e a precisão de microssegundos é preservada.

# COMMAND ----------

def read_watermark(target_table: str) -> str | None:
    if not spark.catalog.tableExists(target_table):
        return None
    return (
        spark.table(target_table)
        .agg(F.date_format(F.max("updated_at"), "yyyy-MM-dd HH:mm:ss.SSSSSSXXX").alias("watermark"))
        .first()["watermark"]
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Leitura da origem
# MAGIC
# MAGIC Sem watermark, a consulta lê a tabela inteira. Com watermark, o filtro `updated_at > watermark` roda no próprio Postgres, que usa o índice de `updated_at` criado pela migration, e só as linhas novas ou alteradas trafegam pela rede.
# MAGIC
# MAGIC Linhas com soft delete (`deleted_at` preenchido) também são lidas: a exclusão é um UPDATE na origem e precisa chegar à Silver.

# COMMAND ----------

def read_source(table: str, watermark: str | None):
    query = f"select * from {SOURCE_SCHEMA}.{table}"
    if watermark is not None:
        query += f" where updated_at > timestamptz '{watermark}'"
    return (
        spark.read.format("jdbc")
        .options(**jdbc_options)
        .option("query", query)
        .load()
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Escrita na Bronze
# MAGIC
# MAGIC Os dados são gravados como vieram, acrescidos das colunas de controle, em modo `append`. Na primeira execução, o `append` cria a tabela Delta gerenciada.
# MAGIC
# MAGIC Reexecutar sem dados novos não duplica linhas: a watermark já cobre tudo o que foi gravado, a leitura volta vazia e nada é escrito. Cada `append` é uma transação Delta, então uma falha no meio não deixa uma tabela com carga parcial, e a próxima execução retoma da watermark de cada tabela.

# COMMAND ----------

def ingest_table(table: str) -> dict:
    target_table = f"{TARGET_SCHEMA}.{table}"
    watermark = read_watermark(target_table)

    df = (
        read_source(table, watermark)
        .withColumn("_ingerido_em", F.current_timestamp())
        .withColumn("_tabela_origem", F.lit(f"{SOURCE_SCHEMA}.{table}"))
    )

    # Na carga completa a escrita sempre acontece, para criar a tabela mesmo
    # que a origem esteja vazia. Na incremental, leitura vazia não gera commit.
    rows_written = 0
    if watermark is None or not df.isEmpty():
        df.write.format("delta").mode("append").saveAsTable(target_table)
        # As linhas gravadas vêm das métricas do commit Delta, sem reler a origem.
        last_commit = spark.sql(f"describe history {target_table} limit 1").first()
        rows_written = int(last_commit["operationMetrics"]["numOutputRows"])

    return {
        "tabela": table,
        "modo": "completa" if watermark is None else "incremental",
        "watermark": watermark,
        "linhas_lidas": rows_written,
        "linhas_na_bronze": spark.table(target_table).count(),
    }

# COMMAND ----------

# MAGIC %md
# MAGIC ## Execução
# MAGIC
# MAGIC Cada tabela é carregada de forma independente. O resumo mostra, por tabela, o modo de leitura, a watermark usada, as linhas lidas nesta execução e o total acumulado na Bronze.

# COMMAND ----------

summary = [ingest_table(table) for table in TABLES]

display(
    spark.createDataFrame(
        summary,
        "tabela string, modo string, watermark string, linhas_lidas long, linhas_na_bronze long",
    )
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Conferência
# MAGIC
# MAGIC O notebook falha com erro se alguma das 8 tabelas Bronze não existir ao final da execução.

# COMMAND ----------

missing_tables = [t for t in TABLES if not spark.catalog.tableExists(f"{TARGET_SCHEMA}.{t}")]
assert not missing_tables, f"Tabelas Bronze ausentes: {missing_tables}"
print(f"OK: {len(TABLES)} tabelas em {TARGET_SCHEMA}; {sum(s['linhas_lidas'] for s in summary)} linhas lidas nesta execução.")
