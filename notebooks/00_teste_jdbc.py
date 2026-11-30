# Databricks notebook source
# MAGIC %md
# MAGIC # 00 · Teste de leitura JDBC
# MAGIC
# MAGIC **Objetivo:** confirmar que o compute serverless autentica no Postgres do Supabase e lê as tabelas de origem via JDBC, antes de construir a camada Bronze.
# MAGIC
# MAGIC **Entradas:**
# MAGIC - Secret scope `supabase`, com as chaves `jdbc_url`, `usuario` e `senha`.
# MAGIC - Tabelas de origem no schema `public` do Supabase.
# MAGIC
# MAGIC **Saídas:** apenas exibição. O notebook não grava nada.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Credenciais
# MAGIC
# MAGIC As credenciais vêm do secret scope. Se um valor lido com `dbutils.secrets.get` for impresso, o Databricks mostra `[REDACTED]` no lugar dele.

# COMMAND ----------

SECRET_SCOPE = "supabase"

jdbc_url = dbutils.secrets.get(SECRET_SCOPE, "jdbc_url")
jdbc_options = {
    "url": jdbc_url,
    "user": dbutils.secrets.get(SECRET_SCOPE, "usuario"),
    "password": dbutils.secrets.get(SECRET_SCOPE, "senha"),
    "driver": "org.postgresql.Driver",
}

# COMMAND ----------

# MAGIC %md
# MAGIC ## Tabelas visíveis no schema `public`
# MAGIC
# MAGIC Uma consulta ao `information_schema` confirma a autenticação e lista as tabelas criadas pela migration. O esperado são 8 tabelas.

# COMMAND ----------

query_tables = """
    select table_name
    from information_schema.tables
    where table_schema = 'public' and table_type = 'BASE TABLE'
    order by table_name
"""

df_tables = (
    spark.read.format("jdbc")
    .options(**jdbc_options)
    .option("query", query_tables)
    .load()
)
display(df_tables)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Leitura de uma tabela
# MAGIC
# MAGIC Leitura completa de `categorias`, com o esquema inferido pelo Spark a partir dos tipos do Postgres.

# COMMAND ----------

df_categorias = (
    spark.read.format("jdbc")
    .options(**jdbc_options)
    .option("dbtable", "public.categorias")
    .load()
)
df_categorias.printSchema()
display(df_categorias)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Conferência
# MAGIC
# MAGIC O notebook falha com erro se alguma das 8 tabelas não estiver visível.

# COMMAND ----------

expected_tables = {
    "categorias", "clientes", "enderecos", "entregas",
    "itens_pedido", "pagamentos", "pedidos", "produtos",
}
found_tables = {row.table_name for row in df_tables.collect()}
missing_tables = expected_tables - found_tables

assert not missing_tables, f"Tabelas ausentes no Supabase: {sorted(missing_tables)}"
print(f"OK: {len(expected_tables)} tabelas visíveis via JDBC.")
