# Databricks notebook source
# MAGIC %md
# MAGIC # 00 · Teste de conexão Databricks → Supabase
# MAGIC
# MAGIC **Objetivo:** confirmar se o compute serverless do Databricks Free Edition alcança o Postgres do Supabase pela rede, antes de construir a ingestão via JDBC (`01_bronze`).
# MAGIC
# MAGIC A Free Edition restringe o acesso de saída à internet a um conjunto de domínios permitidos. O teste tem duas partes:
# MAGIC 1. **DNS:** o nome do host resolve para um endereço IP?
# MAGIC 2. **TCP:** a porta do banco aceita conexão?
# MAGIC
# MAGIC | Porta | Uso no Supabase |
# MAGIC |---|---|
# MAGIC | 5432 | Session pooler (conexão de sessão, IPv4) |
# MAGIC | 6543 | Transaction pooler |
# MAGIC
# MAGIC **Entradas:** nenhuma (não usa credenciais).
# MAGIC **Saída:** uma tabela com o resultado de cada host e porta.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Hosts testados
# MAGIC
# MAGIC Os hosts do pooler do Supabase na região São Paulo (`sa-east-1`) mudam de prefixo (`aws-0`, `aws-1`) conforme o projeto. Por isso testamos os dois. O endereço exato do projeto é confirmado na etapa 1.
# MAGIC
# MAGIC Dois hosts servem de **controle**:
# MAGIC - `pypi.org`: conhecido por ser permitido na Free Edition
# MAGIC - `wikipedia.org`: conhecido por ser bloqueado

# COMMAND ----------

import socket

TIMEOUT_SECONDS = 5

targets = [
    ("aws-0-sa-east-1.pooler.supabase.com", 5432),
    ("aws-0-sa-east-1.pooler.supabase.com", 6543),
    ("aws-1-sa-east-1.pooler.supabase.com", 5432),
    ("aws-1-sa-east-1.pooler.supabase.com", 6543),
    ("pypi.org", 443),       # controle: permitido
    ("wikipedia.org", 443),  # controle: bloqueado
]

# COMMAND ----------

# MAGIC %md
# MAGIC ## Execução do teste
# MAGIC
# MAGIC Para cada host: `getaddrinfo` faz a resolução DNS (só IPv4, `AF_INET`) e `create_connection` tenta abrir a conexão TCP. Nenhum dado é enviado ao servidor.

# COMMAND ----------


def check_dns(host: str) -> tuple[bool, str]:
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_INET)
        return True, infos[0][4][0]
    except socket.gaierror as exc:
        return False, str(exc)


def check_tcp(host: str, port: int) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT_SECONDS):
            return True, "conexão aberta"
    except OSError as exc:
        return False, str(exc)


results = []
for host, port in targets:
    dns_ok, dns_detail = check_dns(host)
    tcp_ok, tcp_detail = check_tcp(host, port) if dns_ok else (False, "não testado (DNS falhou)")
    results.append((host, port, dns_ok, dns_detail, tcp_ok, tcp_detail))

df_resultado = spark.createDataFrame(
    results,
    "host string, porta int, dns_ok boolean, dns_detalhe string, tcp_ok boolean, tcp_detalhe string",
)
display(df_resultado)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Como interpretar
# MAGIC
# MAGIC | Resultado nos hosts do Supabase | Conclusão |
# MAGIC |---|---|
# MAGIC | `dns_ok = true` e `tcp_ok = true` | Rede liberada: a ingestão via JDBC no `01_bronze` é viável |
# MAGIC | `dns_ok = false` (`Temporary failure in name resolution`) | Domínio bloqueado pela política de saída da Free Edition |
# MAGIC | `dns_ok = true` e `tcp_ok = false` | O DNS resolve, mas a porta está bloqueada ou deu timeout |
# MAGIC
# MAGIC Os controles validam o próprio teste: se `pypi.org` falhar, o problema é do ambiente, e não do Supabase.
