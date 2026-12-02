# Databricks notebook source
# MAGIC %md
# MAGIC # 04 · Auditoria de qualidade
# MAGIC
# MAGIC **Objetivo:** conferir a qualidade das camadas Silver e Gold depois que elas são construídas e interromper a execução com erro se alguma checagem falhar. O notebook só lê: não cria nem altera tabelas.
# MAGIC
# MAGIC **Entradas:** `ecommerce.bronze`, `ecommerce.silver` (incluindo `quarentena`) e `ecommerce.gold`.
# MAGIC
# MAGIC **Saídas:** nenhuma tabela. O notebook exibe o resultado de cada checagem (`tipo`, `tabela`, `regra`, `falhas`) e falha se alguma tiver `falhas > 0`.
# MAGIC
# MAGIC | Tipo | O que confere |
# MAGIC |---|---|
# MAGIC | `chave_unica` | Cada chave aparece uma única vez |
# MAGIC | `nao_nulo` | Chaves e chaves estrangeiras preenchidas |
# MAGIC | `nao_negativo` | Preços, quantidades e valores maiores ou iguais a zero |
# MAGIC | `integridade` | Todo fato aponta para uma dimensão existente |
# MAGIC | `reconciliacao` | As contagens batem entre as camadas |
# MAGIC
# MAGIC Cada checagem conta as linhas que violam a regra. Os blocos abaixo criam views temporárias (existem só durante a execução), reunidas no fim na view `auditoria`.
# MAGIC
# MAGIC As conferências dentro de `02_silver` e `03_gold` validam o que cada notebook acabou de construir. Esta auditoria é independente do código que gera os dados e olha as camadas em conjunto.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Chaves únicas
# MAGIC
# MAGIC `count(*) - count(distinct chave)` é o número de linhas repetidas. Uma chave repetida duplica linhas em todo `join` que a usa. Na `agg_entregas` a chave é composta: `uf` + `data_entrega`.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace temp view auditoria_chaves as
# MAGIC select 'chave_unica' as tipo, 'silver.categorias' as tabela, 'id' as regra, count(*) - count(distinct id) as falhas from ecommerce.silver.categorias
# MAGIC union all select 'chave_unica', 'silver.produtos', 'id', count(*) - count(distinct id) from ecommerce.silver.produtos
# MAGIC union all select 'chave_unica', 'silver.clientes', 'id', count(*) - count(distinct id) from ecommerce.silver.clientes
# MAGIC union all select 'chave_unica', 'silver.enderecos', 'id', count(*) - count(distinct id) from ecommerce.silver.enderecos
# MAGIC union all select 'chave_unica', 'silver.pedidos', 'id', count(*) - count(distinct id) from ecommerce.silver.pedidos
# MAGIC union all select 'chave_unica', 'silver.itens_pedido', 'id', count(*) - count(distinct id) from ecommerce.silver.itens_pedido
# MAGIC union all select 'chave_unica', 'silver.pagamentos', 'id', count(*) - count(distinct id) from ecommerce.silver.pagamentos
# MAGIC union all select 'chave_unica', 'silver.entregas', 'id', count(*) - count(distinct id) from ecommerce.silver.entregas
# MAGIC union all select 'chave_unica', 'gold.dim_cliente', 'cliente_id', count(*) - count(distinct cliente_id) from ecommerce.gold.dim_cliente
# MAGIC union all select 'chave_unica', 'gold.dim_produto', 'produto_id', count(*) - count(distinct produto_id) from ecommerce.gold.dim_produto
# MAGIC union all select 'chave_unica', 'gold.dim_data', 'data', count(*) - count(distinct data) from ecommerce.gold.dim_data
# MAGIC union all select 'chave_unica', 'gold.fato_pedidos', 'pedido_id', count(*) - count(distinct pedido_id) from ecommerce.gold.fato_pedidos
# MAGIC union all select 'chave_unica', 'gold.fato_itens_pedido', 'item_id', count(*) - count(distinct item_id) from ecommerce.gold.fato_itens_pedido
# MAGIC union all select 'chave_unica', 'gold.agg_vendas_diarias', 'data', count(*) - count(distinct data) from ecommerce.gold.agg_vendas_diarias
# MAGIC union all select 'chave_unica', 'gold.agg_entregas', 'uf + data_entrega', count(*) - count(distinct uf, data_entrega) from ecommerce.gold.agg_entregas

# COMMAND ----------

# MAGIC %md
# MAGIC ## Chaves não nulas
# MAGIC
# MAGIC `count_if(coluna is null)` conta as linhas sem chave ou sem chave estrangeira. Uma linha com chave nula não se liga a nada e desaparece dos `join` sem aviso.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace temp view auditoria_nulos as
# MAGIC select 'nao_nulo', 'silver.produtos', 'id, categoria_id', count_if(id is null or categoria_id is null) from ecommerce.silver.produtos
# MAGIC union all select 'nao_nulo', 'silver.enderecos', 'id, cliente_id', count_if(id is null or cliente_id is null) from ecommerce.silver.enderecos
# MAGIC union all select 'nao_nulo', 'silver.pedidos', 'id, cliente_id, endereco_id', count_if(id is null or cliente_id is null or endereco_id is null) from ecommerce.silver.pedidos
# MAGIC union all select 'nao_nulo', 'silver.itens_pedido', 'id, pedido_id, produto_id', count_if(id is null or pedido_id is null or produto_id is null) from ecommerce.silver.itens_pedido
# MAGIC union all select 'nao_nulo', 'silver.pagamentos', 'id, pedido_id', count_if(id is null or pedido_id is null) from ecommerce.silver.pagamentos
# MAGIC union all select 'nao_nulo', 'silver.entregas', 'id, pedido_id', count_if(id is null or pedido_id is null) from ecommerce.silver.entregas
# MAGIC union all select 'nao_nulo', 'gold.fato_pedidos', 'pedido_id, cliente_id, data_pedido', count_if(pedido_id is null or cliente_id is null or data_pedido is null) from ecommerce.gold.fato_pedidos
# MAGIC union all select 'nao_nulo', 'gold.fato_itens_pedido', 'item_id, pedido_id, produto_id', count_if(item_id is null or pedido_id is null or produto_id is null) from ecommerce.gold.fato_itens_pedido

# COMMAND ----------

# MAGIC %md
# MAGIC ## Valores não negativos
# MAGIC
# MAGIC Preços, quantidades e valores não podem ser menores que zero. A Silver envia `valor_negativo` para a quarentena; esta checagem confirma que nenhum registro escapou e que os cálculos da Gold (por exemplo, `valor_item`) não geraram valores negativos.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace temp view auditoria_negativos as
# MAGIC select 'nao_negativo', 'silver.produtos', 'preco', count_if(preco < 0) from ecommerce.silver.produtos
# MAGIC union all select 'nao_negativo', 'silver.itens_pedido', 'quantidade, preco_unitario', count_if(quantidade < 0 or preco_unitario < 0) from ecommerce.silver.itens_pedido
# MAGIC union all select 'nao_negativo', 'silver.pagamentos', 'valor', count_if(valor < 0) from ecommerce.silver.pagamentos
# MAGIC union all select 'nao_negativo', 'silver.pedidos', 'valor_total, valor_frete', count_if(valor_total < 0 or valor_frete < 0) from ecommerce.silver.pedidos
# MAGIC union all select 'nao_negativo', 'gold.fato_pedidos', 'valor_total, valor_produtos, valor_frete', count_if(valor_total < 0 or valor_produtos < 0 or valor_frete < 0) from ecommerce.gold.fato_pedidos
# MAGIC union all select 'nao_negativo', 'gold.fato_itens_pedido', 'quantidade, valor_item', count_if(quantidade < 0 or valor_item < 0) from ecommerce.gold.fato_itens_pedido
# MAGIC union all select 'nao_negativo', 'gold.agg_vendas_diarias', 'faturamento', count_if(faturamento < 0) from ecommerce.gold.agg_vendas_diarias

# COMMAND ----------

# MAGIC %md
# MAGIC ## Integridade entre fatos e dimensões
# MAGIC
# MAGIC `left anti join` devolve as linhas do fato sem par na dimensão. Um fato sem dimensão desaparece de qualquer análise filtrada por ela.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace temp view auditoria_integridade as
# MAGIC select 'integridade', 'gold.fato_pedidos', 'cliente_id em dim_cliente', count(*) from ecommerce.gold.fato_pedidos f left anti join ecommerce.gold.dim_cliente d on d.cliente_id = f.cliente_id
# MAGIC union all select 'integridade', 'gold.fato_pedidos', 'data_pedido em dim_data', count(*) from ecommerce.gold.fato_pedidos f left anti join ecommerce.gold.dim_data d on d.data = f.data_pedido
# MAGIC union all select 'integridade', 'gold.fato_itens_pedido', 'pedido_id em fato_pedidos', count(*) from ecommerce.gold.fato_itens_pedido f left anti join ecommerce.gold.fato_pedidos p on p.pedido_id = f.pedido_id
# MAGIC union all select 'integridade', 'gold.fato_itens_pedido', 'produto_id em dim_produto', count(*) from ecommerce.gold.fato_itens_pedido f left anti join ecommerce.gold.dim_produto d on d.produto_id = f.produto_id
# MAGIC union all select 'integridade', 'gold.fato_itens_pedido', 'data_pedido em dim_data', count(*) from ecommerce.gold.fato_itens_pedido f left anti join ecommerce.gold.dim_data d on d.data = f.data_pedido

# COMMAND ----------

# MAGIC %md
# MAGIC ## Reconciliação entre camadas
# MAGIC
# MAGIC - **Bronze → Silver:** cada chave distinta da Bronze está na Silver ou na quarentena.
# MAGIC - **Silver → Gold:** `fato_pedidos` tem todos os pedidos da Silver, e `fato_itens_pedido`, todos os itens ativos.
# MAGIC - **Gold:** o faturamento da `agg_vendas_diarias` é igual ao da `fato_pedidos`.
# MAGIC
# MAGIC Nas contagens, `falhas` é a diferença absoluta. No faturamento, `falhas` é 1 quando os valores diferem.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace temp view auditoria_reconciliacao as
# MAGIC with bronze as (
# MAGIC     select 'categorias' as tabela, count(distinct id) as n from ecommerce.bronze.categorias
# MAGIC     union all select 'produtos', count(distinct id) from ecommerce.bronze.produtos
# MAGIC     union all select 'clientes', count(distinct id) from ecommerce.bronze.clientes
# MAGIC     union all select 'enderecos', count(distinct id) from ecommerce.bronze.enderecos
# MAGIC     union all select 'pedidos', count(distinct id) from ecommerce.bronze.pedidos
# MAGIC     union all select 'itens_pedido', count(distinct id) from ecommerce.bronze.itens_pedido
# MAGIC     union all select 'pagamentos', count(distinct id) from ecommerce.bronze.pagamentos
# MAGIC     union all select 'entregas', count(distinct id) from ecommerce.bronze.entregas
# MAGIC ),
# MAGIC silver as (
# MAGIC     select 'categorias' as tabela, count(*) as n from ecommerce.silver.categorias
# MAGIC     union all select 'produtos', count(*) from ecommerce.silver.produtos
# MAGIC     union all select 'clientes', count(*) from ecommerce.silver.clientes
# MAGIC     union all select 'enderecos', count(*) from ecommerce.silver.enderecos
# MAGIC     union all select 'pedidos', count(*) from ecommerce.silver.pedidos
# MAGIC     union all select 'itens_pedido', count(*) from ecommerce.silver.itens_pedido
# MAGIC     union all select 'pagamentos', count(*) from ecommerce.silver.pagamentos
# MAGIC     union all select 'entregas', count(*) from ecommerce.silver.entregas
# MAGIC ),
# MAGIC quarentena as (
# MAGIC     select tabela_origem as tabela, count(*) as n from ecommerce.silver.quarentena group by tabela_origem
# MAGIC )
# MAGIC select 'reconciliacao' as tipo, concat('silver.', b.tabela) as tabela, 'bronze = silver + quarentena' as regra,
# MAGIC        abs(b.n - s.n - coalesce(q.n, 0)) as falhas
# MAGIC from bronze b
# MAGIC join silver s using (tabela)
# MAGIC left join quarentena q using (tabela)
# MAGIC union all
# MAGIC select 'reconciliacao', 'gold.agg_vendas_diarias', 'faturamento = fato_pedidos',
# MAGIC        case when (select sum(faturamento) from ecommerce.gold.agg_vendas_diarias)
# MAGIC                = (select coalesce(sum(valor_total), 0) from ecommerce.gold.fato_pedidos where faturado) then 0 else 1 end
# MAGIC union all
# MAGIC select 'reconciliacao', 'gold.fato_pedidos', 'pedidos = silver.pedidos',
# MAGIC        abs((select count(*) from ecommerce.gold.fato_pedidos) - (select count(*) from ecommerce.silver.pedidos))
# MAGIC union all
# MAGIC select 'reconciliacao', 'gold.fato_itens_pedido', 'itens = itens ativos da silver',
# MAGIC        abs((select count(*) from ecommerce.gold.fato_itens_pedido)
# MAGIC            - (select count(*) from ecommerce.silver.itens_pedido where deleted_at is null))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Resultado
# MAGIC
# MAGIC Todas as checagens reunidas, com as que falharam primeiro.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace temp view auditoria as
# MAGIC select * from auditoria_chaves
# MAGIC union all select * from auditoria_nulos
# MAGIC union all select * from auditoria_negativos
# MAGIC union all select * from auditoria_integridade
# MAGIC union all select * from auditoria_reconciliacao

# COMMAND ----------

# MAGIC %sql
# MAGIC select tipo, tabela, regra, falhas
# MAGIC from auditoria
# MAGIC order by falhas desc, tipo, tabela

# COMMAND ----------

# MAGIC %md
# MAGIC ## Interrupção em caso de falha
# MAGIC
# MAGIC `assert_true` lança erro na primeira checagem com `falhas > 0`, com o tipo, a tabela e a regra na mensagem. O erro interrompe o notebook e, no Job, marca a tarefa como falha. Quando todas passam, a coluna `resultado` vem nula.

# COMMAND ----------

# MAGIC %sql
# MAGIC select assert_true(
# MAGIC     falhas = 0,
# MAGIC     concat('Auditoria falhou: ', tipo, ' em ', tabela, ' (', regra, '): ', falhas, ' falha(s)')
# MAGIC ) as resultado
# MAGIC from auditoria
