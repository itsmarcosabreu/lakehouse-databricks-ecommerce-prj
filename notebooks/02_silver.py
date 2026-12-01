# Databricks notebook source
# MAGIC %md
# MAGIC # 02 · Silver: limpeza, deduplicação, MERGE e quarentena
# MAGIC
# MAGIC **Objetivo:** transformar a Bronze em tabelas tipadas, padronizadas e deduplicadas no schema `ecommerce.silver`, atualizadas por MERGE pela chave primária. Registros que violam as regras de validação vão para a tabela única `ecommerce.silver.quarentena`, com o motivo da rejeição.
# MAGIC
# MAGIC **Entradas:** as 8 tabelas de `ecommerce.bronze`, que acumulam todas as versões de cada linha.
# MAGIC
# MAGIC **Saídas:**
# MAGIC - Uma tabela Delta por entidade em `ecommerce.silver` (`categorias`, `produtos`, `clientes`, `enderecos`, `pedidos`, `itens_pedido`, `pagamentos`, `entregas`), com a versão mais recente de cada chave válida.
# MAGIC - `ecommerce.silver.quarentena`, com a versão mais recente de cada chave rejeitada: tabela de origem, chave, motivo, registro e momento da rejeição.
# MAGIC - Uma reconciliação que falha o notebook se `chaves na Bronze ≠ Silver + quarentena` em alguma tabela.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Contrato das tabelas
# MAGIC
# MAGIC Cada tabela Silver tem as colunas e os tipos abaixo, na ordem de processamento: os cadastros vêm antes dos movimentos, porque a validação de uma tabela depende do resultado das tabelas que ela referencia.
# MAGIC
# MAGIC `PARENTS` lista as chaves estrangeiras lógicas. A origem não tem FKs; a integridade é verificada aqui.

# COMMAND ----------

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

BRONZE_SCHEMA = "ecommerce.bronze"
SILVER_SCHEMA = "ecommerce.silver"
QUARANTINE_TABLE = f"{SILVER_SCHEMA}.quarentena"

CONTROL_COLUMNS = {"created_at": "timestamp", "updated_at": "timestamp", "deleted_at": "timestamp"}

COLUMNS = {
    "categorias": {"id": "bigint", "nome": "string"},
    "produtos": {
        "id": "bigint", "categoria_id": "bigint", "nome": "string", "marca": "string",
        "preco": "decimal(12,2)", "estoque": "int",
    },
    "clientes": {
        "id": "bigint", "nome": "string", "cpf": "string", "email": "string",
        "telefone": "string", "data_nascimento": "date",
    },
    "enderecos": {
        "id": "bigint", "cliente_id": "bigint", "logradouro": "string", "numero": "string",
        "complemento": "string", "bairro": "string", "cidade": "string", "uf": "string", "cep": "string",
    },
    "pedidos": {
        "id": "bigint", "cliente_id": "bigint", "endereco_id": "bigint", "status": "string",
        "data_pedido": "timestamp", "valor_frete": "decimal(12,2)", "valor_total": "decimal(12,2)",
    },
    "itens_pedido": {
        "id": "bigint", "pedido_id": "bigint", "produto_id": "bigint", "quantidade": "int",
        "preco_unitario": "decimal(12,2)",
    },
    "pagamentos": {
        "id": "bigint", "pedido_id": "bigint", "metodo": "string", "status": "string",
        "valor": "decimal(12,2)", "parcelas": "int", "data_pagamento": "timestamp",
    },
    "entregas": {
        "id": "bigint", "pedido_id": "bigint", "transportadora": "string", "codigo_rastreio": "string",
        "status": "string", "data_envio": "timestamp", "data_prevista": "date", "data_entrega": "timestamp",
    },
}
COLUMNS = {table: {**columns, **CONTROL_COLUMNS} for table, columns in COLUMNS.items()}

PARENTS = {
    "produtos": {"categoria_id": "categorias"},
    "enderecos": {"cliente_id": "clientes"},
    "pedidos": {"cliente_id": "clientes", "endereco_id": "enderecos"},
    "itens_pedido": {"pedido_id": "pedidos", "produto_id": "produtos"},
    "pagamentos": {"pedido_id": "pedidos"},
    "entregas": {"pedido_id": "pedidos"},
}

TABLES = list(COLUMNS)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Versão mais recente de cada chave
# MAGIC
# MAGIC A Bronze guarda uma linha por versão. A deduplicação mantém, para cada `id`, a linha de maior `updated_at`; em empate, a de carga mais recente (`_ingerido_em`). As colunas de controle da ingestão não seguem para a Silver.
# MAGIC
# MAGIC A Silver é recalculada a partir de todas as chaves da Bronze a cada execução. Com a quarentena em cascata, a rejeição de um cadastro muda o status de movimentos antigos que não mudaram na origem, então processar só os lotes novos da Bronze deixaria a Silver inconsistente. O MERGE regrava apenas as chaves que mudaram.

# COMMAND ----------

def latest_versions(table: str) -> DataFrame:
    newest_first = Window.partitionBy("id").orderBy(F.col("updated_at").desc(), F.col("_ingerido_em").desc())
    return (
        spark.table(f"{BRONZE_SCHEMA}.{table}")
        .withColumn("_versao", F.row_number().over(newest_first))
        .filter("_versao = 1")
        .drop("_versao", "_ingerido_em", "_tabela_origem")
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Tipagem e padronização
# MAGIC
# MAGIC - Todas as colunas recebem o tipo do contrato.
# MAGIC - Textos: espaços nas pontas removidos, espaços repetidos reduzidos a um, e texto vazio vira nulo.
# MAGIC - CPF, telefone e CEP ficam só com dígitos. A origem mistura formatos (`529.982.247-25` e `52998224725` são o mesmo CPF).
# MAGIC - UF em maiúsculas; e-mail, status e método de pagamento em minúsculas.
# MAGIC
# MAGIC Diferença de formato não é motivo de rejeição: o registro é corrigido e segue válido.

# COMMAND ----------

DIGITS_ONLY = {"clientes": ["cpf", "telefone"], "enderecos": ["cep"]}
UPPER_CASE = {"enderecos": ["uf"]}
LOWER_CASE = {"clientes": ["email"], "pedidos": ["status"], "pagamentos": ["metodo", "status"], "entregas": ["status"]}


def standardize(table: str, df: DataFrame) -> DataFrame:
    columns = []
    for name, data_type in COLUMNS[table].items():
        column = F.col(name)
        if data_type == "string":
            column = F.regexp_replace(F.trim(column), r"\s+", " ")
            if name in DIGITS_ONLY.get(table, []):
                column = F.regexp_replace(column, r"[^0-9]", "")
            if name in UPPER_CASE.get(table, []):
                column = F.upper(column)
            if name in LOWER_CASE.get(table, []):
                column = F.lower(column)
            column = F.when(column != "", column)
        columns.append(column.cast(data_type).alias(name))
    return df.select(columns)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Regras de validação
# MAGIC
# MAGIC Cada tipo de problema injetado pelo gerador tem uma regra correspondente. A cascata acrescenta o motivo `referencia_rejeitada`.
# MAGIC
# MAGIC | Motivo | Tabelas | Regra |
# MAGIC |---|---|---|
# MAGIC | `referencia_orfa` | produtos, enderecos, pedidos, itens_pedido, pagamentos, entregas | Chave estrangeira nula ou sem registro correspondente na origem (Bronze) |
# MAGIC | `cpf_invalido` | clientes | CPF sem 11 dígitos, com todos os dígitos iguais ou com dígitos verificadores que não conferem |
# MAGIC | `data_impossivel` | clientes, pedidos, entregas | Nascimento no futuro; pedido no futuro; previsão de entrega anterior à data de criação da entrega |
# MAGIC | `valor_negativo` | produtos, itens_pedido, pagamentos | `preco`, `preco_unitario` ou `valor` menor que zero |
# MAGIC | `cliente_duplicado` | clientes | Mesmo CPF de um cliente de `id` menor; o de menor `id` é mantido |
# MAGIC | `referencia_rejeitada` | as mesmas de `referencia_orfa` | A chave estrangeira aponta para um registro que existe na origem, mas foi rejeitado (quarentena em cascata) |
# MAGIC
# MAGIC Cada registro recebe um único motivo: o da primeira regra violada, na ordem da tabela. As regras de datas usam o horário de Brasília, o mesmo do negócio.

# COMMAND ----------

CPF_IS_VALID = F.expr("""
    cpf rlike '^[0-9]{11}$'
    and cpf not rlike '^([0-9])\\\\1{10}$'
    and (aggregate(sequence(1, 9), 0, (acc, i) -> acc + int(substr(cpf, i, 1)) * (11 - i)) * 10) % 11 % 10
        = int(substr(cpf, 10, 1))
    and (aggregate(sequence(1, 10), 0, (acc, i) -> acc + int(substr(cpf, i, 1)) * (12 - i)) * 10) % 11 % 10
        = int(substr(cpf, 11, 1))
""")
TODAY_BRT = F.expr("to_date(convert_timezone('America/Sao_Paulo', current_timestamp()))")


def intrinsic_rules(table: str) -> list[tuple[str, Column]]:
    """Regras que dependem só do próprio registro."""
    if table == "clientes":
        same_cpf = Window.partitionBy("cpf").orderBy("id")
        return [
            ("cpf_invalido", ~F.coalesce(CPF_IS_VALID, F.lit(False))),
            ("data_impossivel", F.col("data_nascimento") > TODAY_BRT),
            ("cliente_duplicado", F.row_number().over(same_cpf) > 1),
        ]
    if table == "produtos":
        return [("valor_negativo", F.col("preco") < 0)]
    if table == "pedidos":
        return [("data_impossivel", F.col("data_pedido") > F.current_timestamp())]
    if table == "itens_pedido":
        return [("valor_negativo", F.col("preco_unitario") < 0)]
    if table == "pagamentos":
        return [("valor_negativo", F.col("valor") < 0)]
    if table == "entregas":
        created_brt = F.expr("to_date(convert_timezone('America/Sao_Paulo', created_at))")
        return [("data_impossivel", F.col("data_prevista") < created_brt)]
    return []

# COMMAND ----------

# MAGIC %md
# MAGIC ## Descrição dos motivos
# MAGIC
# MAGIC A tabela `ecommerce.silver.motivos_quarentena` tem uma linha por motivo, com uma descrição em linguagem simples. Ela é regravada a cada execução a partir do dicionário abaixo, que é a única fonte das descrições.

# COMMAND ----------

REASON_TABLE = f"{SILVER_SCHEMA}.motivos_quarentena"

REASON_DESCRIPTIONS = {
    "referencia_orfa": "Aponta para um registro que não existe na origem",
    "referencia_rejeitada": "Aponta para um registro que existe, mas foi para a quarentena",
    "cpf_invalido": "CPF com dígitos verificadores errados ou todos iguais",
    "cliente_duplicado": "Mesmo CPF de outro cliente com id menor",
    "data_impossivel": "Data sem sentido: no futuro ou antes da criação do registro",
    "valor_negativo": "Preço ou valor menor que zero",
}

(
    spark.createDataFrame(list(REASON_DESCRIPTIONS.items()), "motivo string, descricao string")
    .write.format("delta").mode("overwrite").saveAsTable(REASON_TABLE)
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Regras de referência
# MAGIC
# MAGIC Para cada chave estrangeira, o registro é comparado com dois conjuntos de ids do pai:
# MAGIC
# MAGIC - **existentes:** todas as chaves do pai na Bronze. Fora delas, a referência é órfã.
# MAGIC - **válidos:** as chaves do pai já gravadas na Silver nesta execução. Existir na Bronze mas não na Silver significa que o pai foi rejeitado.
# MAGIC
# MAGIC Um pai com soft delete (`deleted_at` preenchido) continua válido: um produto descontinuado não invalida as vendas antigas dele.

# COMMAND ----------

def add_reference_flags(table: str, df: DataFrame) -> tuple[DataFrame, list, list]:
    orphan_rules, rejected_rules = [], []
    for fk_column, parent in PARENTS.get(table, {}).items():
        exists_flag, valid_flag = f"_{fk_column}_existe", f"_{fk_column}_valido"
        existing = latest_versions(parent).select(F.col("id").alias("_pai_id"), F.lit(True).alias(exists_flag))
        valid = spark.table(f"{SILVER_SCHEMA}.{parent}").select(F.col("id").alias("_pai_id"), F.lit(True).alias(valid_flag))
        df = (
            df.join(existing, df[fk_column] == existing["_pai_id"], "left").drop("_pai_id")
            .join(valid, df[fk_column] == valid["_pai_id"], "left").drop("_pai_id")
        )
        orphan_rules.append(("referencia_orfa", F.col(exists_flag).isNull()))
        rejected_rules.append(("referencia_rejeitada", F.col(valid_flag).isNull()))
    return df, orphan_rules, rejected_rules


def first_failure(rules: list[tuple[str, Column]]) -> Column:
    reason = F.lit(None).cast("string")
    for name, broken in reversed(rules):
        reason = F.when(F.coalesce(broken, F.lit(False)), F.lit(name)).otherwise(reason)
    return reason


def classify(table: str) -> DataFrame:
    """Versão atual de cada chave, padronizada, com o motivo de rejeição (nulo quando válida)."""
    df = standardize(table, latest_versions(table))
    df, orphan_rules, rejected_rules = add_reference_flags(table, df)
    rules = orphan_rules + intrinsic_rules(table) + rejected_rules
    return df.withColumn("_motivo", first_failure(rules))

# COMMAND ----------

# MAGIC %md
# MAGIC ## MERGE na Silver e na quarentena
# MAGIC
# MAGIC **Tabela Silver**, pela chave `id`:
# MAGIC - chave nova: `INSERT`;
# MAGIC - chave com versão mais recente: `UPDATE`, que substitui a versão anterior;
# MAGIC - chave que saiu do conjunto válido (passou a ser rejeitada): `DELETE`.
# MAGIC
# MAGIC **Quarentena**, pela chave `(tabela_origem, chave)`, restrita à tabela processada:
# MAGIC - rejeição nova ou com motivo ou versão diferentes: grava, com `rejeitado_em` atualizado;
# MAGIC - chave que deixou de ser rejeitada: `DELETE`.
# MAGIC
# MAGIC Assim, cada chave da Bronze fica em exatamente um lugar: na Silver ou na quarentena. Registros com soft delete ficam na Silver com `deleted_at` preenchido, para que a Gold decida como tratá-los (por exemplo, a etapa do cancelamento depende das entregas excluídas).

# COMMAND ----------

QUARANTINE_COLUMNS = "tabela_origem string, chave bigint, motivo string, registro string, updated_at timestamp, rejeitado_em timestamp"


def ensure_table(name: str, df: DataFrame) -> None:
    if not spark.catalog.tableExists(name):
        df.limit(0).write.format("delta").saveAsTable(name)


def merge_silver(table: str, valid: DataFrame) -> None:
    target = f"{SILVER_SCHEMA}.{table}"
    ensure_table(target, valid)
    valid.createOrReplaceTempView("_origem_silver")
    spark.sql(f"""
        merge into {target} as t
        using _origem_silver as s
        on t.id = s.id
        when matched and s.updated_at > t.updated_at then update set *
        when not matched then insert *
        when not matched by source then delete
    """)


def merge_quarantine(table: str, rejected: DataFrame) -> None:
    rows = rejected.select(
        F.lit(table).alias("tabela_origem"),
        F.col("id").alias("chave"),
        F.col("_motivo").alias("motivo"),
        F.to_json(F.struct(*COLUMNS[table])).alias("registro"),
        F.col("updated_at"),
        F.current_timestamp().alias("rejeitado_em"),
    )
    if not spark.catalog.tableExists(QUARANTINE_TABLE):
        spark.createDataFrame([], QUARANTINE_COLUMNS).write.format("delta").saveAsTable(QUARANTINE_TABLE)
    rows.createOrReplaceTempView("_origem_quarentena")
    spark.sql(f"""
        merge into {QUARANTINE_TABLE} as t
        using _origem_quarentena as s
        on t.tabela_origem = s.tabela_origem and t.chave = s.chave
        when matched and (s.updated_at <> t.updated_at or s.motivo <> t.motivo) then update set *
        when not matched then insert *
        when not matched by source and t.tabela_origem = '{table}' then delete
    """)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Execução
# MAGIC
# MAGIC As tabelas são processadas na ordem do contrato. A quarentena de cada tabela é gravada logo depois da tabela Silver, antes de passar aos filhos.

# COMMAND ----------

for table in TABLES:
    classified = classify(table)
    merge_silver(table, classified.filter("_motivo is null").select(*COLUMNS[table]))
    merge_quarantine(table, classified.filter("_motivo is not null"))
    print(f"{table}: processada")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Reconciliação
# MAGIC
# MAGIC Para cada tabela, o número de chaves distintas na Bronze deve ser igual a Silver + quarentena. As versões repetidas da Bronze (atualizações da mesma chave) são descontadas pela contagem de chaves distintas. O notebook falha com erro se alguma tabela não fechar.

# COMMAND ----------

quarantine_counts = {
    row["tabela_origem"]: row["n"]
    for row in spark.table(QUARANTINE_TABLE).groupBy("tabela_origem").agg(F.count("*").alias("n")).collect()
}

reconciliation = []
for table in TABLES:
    bronze = spark.table(f"{BRONZE_SCHEMA}.{table}")
    reconciliation.append({
        "tabela": table,
        "bronze_linhas": bronze.count(),
        "bronze_chaves": bronze.select("id").distinct().count(),
        "silver": spark.table(f"{SILVER_SCHEMA}.{table}").count(),
        "quarentena": quarantine_counts.get(table, 0),
    })

display(spark.createDataFrame(
    reconciliation,
    "tabela string, bronze_linhas long, bronze_chaves long, silver long, quarentena long",
))

unbalanced = [r["tabela"] for r in reconciliation if r["bronze_chaves"] != r["silver"] + r["quarentena"]]
assert not unbalanced, f"Bronze ≠ Silver + quarentena em: {unbalanced}"
print("OK: Bronze = Silver + quarentena em todas as tabelas.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Quarentena por motivo
# MAGIC
# MAGIC Distribuição dos registros rejeitados, para acompanhar a qualidade da origem.

# COMMAND ----------

display(
    spark.table(QUARANTINE_TABLE)
    .join(spark.table(REASON_TABLE), "motivo", "left")
    .groupBy("tabela_origem", "motivo", "descricao")
    .agg(F.count("*").alias("registros"))
    .orderBy("tabela_origem", "motivo")
)
