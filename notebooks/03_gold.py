# Databricks notebook source
# MAGIC %md
# MAGIC # 03 · Gold: modelo estrela e agregadas
# MAGIC
# MAGIC **Objetivo:** montar, no schema `ecommerce.gold`, o modelo estrela e as agregadas que respondem às perguntas de negócio do projeto:
# MAGIC
# MAGIC 1. Faturamento por dia e por mês (`agg_vendas_diarias`, etapa seguinte).
# MAGIC 2. Ticket médio por UF.
# MAGIC 3. Categorias e produtos mais vendidos.
# MAGIC 4. Atrasos de entrega por UF.
# MAGIC 5. Etapa em que os pedidos são cancelados.
# MAGIC
# MAGIC **Entradas:** as tabelas de `ecommerce.silver`, já validadas, deduplicadas e íntegras (todo filho tem pai válido).
# MAGIC
# MAGIC **Saídas** (tabelas Delta gerenciadas, recriadas a cada execução com o valor atual de cada registro):
# MAGIC - `dim_cliente`, `dim_produto` e `dim_data`.
# MAGIC - `fato_pedidos` (grão: pedido) e `fato_itens_pedido` (grão: item).
# MAGIC - `agg_entregas` (grão: UF × dia da entrega).
# MAGIC - Consultas de exemplo para as perguntas 2 a 5.
# MAGIC
# MAGIC Todas as datas de negócio usam o horário de Brasília. Dados pessoais (CPF, e-mail, telefone) não sobem para a Gold.

# COMMAND ----------

# MAGIC %md
# MAGIC ## dim_cliente
# MAGIC
# MAGIC Uma linha por cliente válido da Silver, com o valor atual. `excluido` indica soft delete na origem.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace table ecommerce.gold.dim_cliente
# MAGIC comment 'Dimensão de clientes (valor atual de cada cliente válido). Sem CPF, e-mail ou telefone.'
# MAGIC as
# MAGIC select
# MAGIC     id                                                          as cliente_id,
# MAGIC     nome,
# MAGIC     data_nascimento,
# MAGIC     to_date(convert_timezone('America/Sao_Paulo', created_at)) as data_cadastro,
# MAGIC     deleted_at is not null                                      as excluido
# MAGIC from ecommerce.silver.clientes

# COMMAND ----------

# MAGIC %md
# MAGIC ## dim_produto
# MAGIC
# MAGIC Uma linha por produto, com o nome da categoria e o preço atual. `descontinuado` indica soft delete: o produto sai do catálogo, mas as vendas antigas continuam apontando para ele.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace table ecommerce.gold.dim_produto
# MAGIC comment 'Dimensão de produtos (valor atual), com a categoria e o preço atual.'
# MAGIC as
# MAGIC select
# MAGIC     p.id                     as produto_id,
# MAGIC     p.nome,
# MAGIC     p.marca,
# MAGIC     p.categoria_id,
# MAGIC     c.nome                   as categoria,
# MAGIC     p.preco                  as preco_atual,
# MAGIC     p.deleted_at is not null as descontinuado
# MAGIC from ecommerce.silver.produtos p
# MAGIC join ecommerce.silver.categorias c on c.id = p.categoria_id

# COMMAND ----------

# MAGIC %md
# MAGIC ## fato_pedidos
# MAGIC
# MAGIC Grão: um pedido. Junta ao pedido a UF do endereço de entrega, o pagamento e a entrega ativa.
# MAGIC
# MAGIC - **`faturado`:** pedido pago, enviado ou entregue, e não excluído. É a definição de venda usada no faturamento e no ticket médio.
# MAGIC - **`etapa_cancelamento`:** para pedidos cancelados, a etapa em que estavam. O status do pedido só diz `cancelado`; a etapa é deduzida do pagamento e da entrega:
# MAGIC
# MAGIC | Evidência | Etapa |
# MAGIC |---|---|
# MAGIC | Entrega `devolvida` | `enviado` |
# MAGIC | Entrega excluída (`deleted_at`) | `pago` |
# MAGIC | Pagamento `recusado` | `aguardando_pagamento` |
# MAGIC | Nenhuma das anteriores | `nao_identificada` |
# MAGIC
# MAGIC `nao_identificada` cobre os casos em que a evidência foi para a quarentena. Um pagamento `estornado` sem entrega na Silver também entra aqui: o pedido pode ter sido cancelado depois de pago ou depois de enviado, e a entrega que diferenciaria os dois casos foi rejeitada.
# MAGIC
# MAGIC - **Entrega:** a entrega ativa do pedido (sem `deleted_at`). `dias_atraso` e `entregue_no_prazo` só são preenchidos para entregas concluídas; o atraso compara a data da entrega, em Brasília, com a `data_prevista`.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace table ecommerce.gold.fato_pedidos
# MAGIC comment 'Fato de pedidos (grão: pedido), com UF de entrega, valores, pagamento, entrega e etapa do cancelamento.'
# MAGIC as
# MAGIC with entregas as (
# MAGIC     select *,
# MAGIC            row_number() over (
# MAGIC                partition by pedido_id
# MAGIC                order by (deleted_at is null) desc, created_at desc
# MAGIC            ) as ordem
# MAGIC     from ecommerce.silver.entregas
# MAGIC ),
# MAGIC entrega_principal as (
# MAGIC     select * from entregas where ordem = 1
# MAGIC ),
# MAGIC base as (
# MAGIC select
# MAGIC     p.id                                                              as pedido_id,
# MAGIC     p.cliente_id,
# MAGIC     to_date(convert_timezone('America/Sao_Paulo', p.data_pedido))    as data_pedido,
# MAGIC     p.data_pedido                                                     as momento_pedido,
# MAGIC     p.status,
# MAGIC     e.uf,
# MAGIC     e.cidade,
# MAGIC     p.valor_total - p.valor_frete                                     as valor_produtos,
# MAGIC     p.valor_frete,
# MAGIC     p.valor_total,
# MAGIC     p.status in ('pago', 'enviado', 'entregue') and p.deleted_at is null as faturado,
# MAGIC     case
# MAGIC         when p.status <> 'cancelado'             then null
# MAGIC         when ent.status = 'devolvida'            then 'enviado'
# MAGIC         when ent.deleted_at is not null          then 'pago'
# MAGIC         when pg.status = 'recusado'              then 'aguardando_pagamento'
# MAGIC         else 'nao_identificada'
# MAGIC     end                                                               as etapa_cancelamento,
# MAGIC     pg.metodo                                                         as metodo_pagamento,
# MAGIC     pg.status                                                         as status_pagamento,
# MAGIC     case when ent.deleted_at is null then ent.status end              as status_entrega,
# MAGIC     case when ent.deleted_at is null then ent.transportadora end      as transportadora,
# MAGIC     case when ent.deleted_at is null
# MAGIC          then to_date(convert_timezone('America/Sao_Paulo', ent.data_envio)) end   as data_envio,
# MAGIC     case when ent.deleted_at is null then ent.data_prevista end       as data_prevista,
# MAGIC     case when ent.deleted_at is null and ent.status = 'entregue'
# MAGIC          then to_date(convert_timezone('America/Sao_Paulo', ent.data_entrega)) end as data_entrega,
# MAGIC     p.deleted_at is not null                                          as excluido
# MAGIC from ecommerce.silver.pedidos p
# MAGIC join ecommerce.silver.enderecos e on e.id = p.endereco_id
# MAGIC left join ecommerce.silver.pagamentos pg on pg.pedido_id = p.id
# MAGIC left join entrega_principal ent on ent.pedido_id = p.id
# MAGIC )
# MAGIC select
# MAGIC     *,
# MAGIC     case when data_entrega is not null then greatest(datediff(data_entrega, data_prevista), 0) end as dias_atraso,
# MAGIC     case when data_entrega is not null then data_entrega <= data_prevista end                     as entregue_no_prazo
# MAGIC from base

# COMMAND ----------

# MAGIC %md
# MAGIC ## fato_itens_pedido
# MAGIC
# MAGIC Grão: um item de pedido. Traz a categoria do produto e, do pedido, a data, a UF e a marcação `faturado`, para que o ranking de mais vendidos considere só vendas efetivas.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace table ecommerce.gold.fato_itens_pedido
# MAGIC comment 'Fato de itens de pedido (grão: item), com produto, categoria, quantidade e valor.'
# MAGIC as
# MAGIC select
# MAGIC     i.id                               as item_id,
# MAGIC     i.pedido_id,
# MAGIC     i.produto_id,
# MAGIC     d.categoria_id,
# MAGIC     d.categoria,
# MAGIC     f.data_pedido,
# MAGIC     f.uf,
# MAGIC     f.status                           as status_pedido,
# MAGIC     f.faturado,
# MAGIC     i.quantidade,
# MAGIC     i.preco_unitario,
# MAGIC     i.quantidade * i.preco_unitario    as valor_item
# MAGIC from ecommerce.silver.itens_pedido i
# MAGIC join ecommerce.gold.fato_pedidos f on f.pedido_id = i.pedido_id
# MAGIC join ecommerce.gold.dim_produto d on d.produto_id = i.produto_id
# MAGIC where i.deleted_at is null

# COMMAND ----------

# MAGIC %md
# MAGIC ## dim_data
# MAGIC
# MAGIC Um dia por linha, do primeiro ao último dia que aparece nos fatos (pedido, previsão e entrega), com os atributos de calendário em português.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace table ecommerce.gold.dim_data
# MAGIC comment 'Dimensão de datas (um dia por linha), cobrindo as datas de pedido, previsão e entrega.'
# MAGIC as
# MAGIC with limites as (
# MAGIC     select
# MAGIC         min(data_pedido)                                                     as inicio,
# MAGIC         greatest(max(data_pedido), max(data_prevista), max(data_entrega))   as fim
# MAGIC     from ecommerce.gold.fato_pedidos
# MAGIC ),
# MAGIC dias as (
# MAGIC     select explode(sequence(inicio, fim, interval 1 day)) as data from limites
# MAGIC )
# MAGIC select
# MAGIC     data,
# MAGIC     year(data)                                as ano,
# MAGIC     quarter(data)                             as trimestre,
# MAGIC     month(data)                               as mes,
# MAGIC     element_at(array('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho',
# MAGIC                      'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'), month(data)) as nome_mes,
# MAGIC     date_format(data, 'yyyy-MM')              as ano_mes,
# MAGIC     day(data)                                 as dia,
# MAGIC     dayofweek(data)                           as dia_semana,
# MAGIC     element_at(array('domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado'),
# MAGIC                dayofweek(data))               as nome_dia_semana,
# MAGIC     dayofweek(data) in (1, 7)                 as fim_de_semana
# MAGIC from dias

# COMMAND ----------

# MAGIC %md
# MAGIC ## agg_entregas
# MAGIC
# MAGIC Entregas concluídas por UF e dia da entrega, separadas em no prazo e atrasadas. O grão diário permite filtrar por período no dashboard; o percentual de atraso é calculado na consulta, a partir das contagens.
# MAGIC
# MAGIC Entram só os pedidos não excluídos com entrega concluída.

# COMMAND ----------

# MAGIC %sql
# MAGIC create or replace table ecommerce.gold.agg_entregas
# MAGIC comment 'Entregas concluídas por UF e dia da entrega: no prazo, atrasadas e dias de atraso.'
# MAGIC as
# MAGIC select
# MAGIC     uf,
# MAGIC     data_entrega,
# MAGIC     count(*)                                         as entregas,
# MAGIC     count_if(entregue_no_prazo)                      as entregas_no_prazo,
# MAGIC     count_if(not entregue_no_prazo)                  as entregas_atrasadas,
# MAGIC     sum(dias_atraso)                                 as dias_atraso_total
# MAGIC from ecommerce.gold.fato_pedidos
# MAGIC where data_entrega is not null and not excluido
# MAGIC group by uf, data_entrega

# COMMAND ----------

# MAGIC %md
# MAGIC ## Conferências
# MAGIC
# MAGIC O notebook falha com erro se:
# MAGIC - `fato_pedidos` não tiver exatamente um registro por pedido da Silver;
# MAGIC - `fato_itens_pedido` perder itens ativos da Silver;
# MAGIC - algum fato apontar para cliente, produto ou data fora das dimensões;
# MAGIC - a soma de `agg_entregas` não bater com as entregas concluídas de `fato_pedidos`.

# COMMAND ----------

def scalar(query: str):
    return spark.sql(query).first()[0]


checks = {
    "fato_pedidos = pedidos da Silver": scalar(
        "select (select count(*) from ecommerce.gold.fato_pedidos) = (select count(*) from ecommerce.silver.pedidos)"
    ),
    "pedido_id único em fato_pedidos": scalar(
        "select count(*) = count(distinct pedido_id) from ecommerce.gold.fato_pedidos"
    ),
    "fato_itens_pedido = itens ativos da Silver": scalar(
        "select (select count(*) from ecommerce.gold.fato_itens_pedido)"
        " = (select count(*) from ecommerce.silver.itens_pedido where deleted_at is null)"
    ),
    "clientes dos pedidos em dim_cliente": scalar(
        "select count(*) = 0 from ecommerce.gold.fato_pedidos f"
        " left anti join ecommerce.gold.dim_cliente d on d.cliente_id = f.cliente_id"
    ),
    "produtos dos itens em dim_produto": scalar(
        "select count(*) = 0 from ecommerce.gold.fato_itens_pedido f"
        " left anti join ecommerce.gold.dim_produto d on d.produto_id = f.produto_id"
    ),
    "datas dos pedidos em dim_data": scalar(
        "select count(*) = 0 from ecommerce.gold.fato_pedidos f"
        " left anti join ecommerce.gold.dim_data d on d.data = f.data_pedido"
    ),
    "agg_entregas = entregas concluídas": scalar(
        "select (select sum(entregas) from ecommerce.gold.agg_entregas)"
        " = (select count(*) from ecommerce.gold.fato_pedidos where data_entrega is not null and not excluido)"
    ),
}

for name, passed in checks.items():
    print(f"{'OK ' if passed else 'FALHOU'} {name}")
failed = [name for name, passed in checks.items() if not passed]
assert not failed, f"Conferências da Gold falharam: {failed}"

# COMMAND ----------

# MAGIC %md
# MAGIC ## Pergunta 2 · Ticket médio por UF
# MAGIC
# MAGIC Valor médio dos pedidos faturados, por UF de entrega.

# COMMAND ----------

# MAGIC %sql
# MAGIC select
# MAGIC     uf,
# MAGIC     count(*)                       as pedidos,
# MAGIC     round(sum(valor_total), 2)     as faturamento,
# MAGIC     round(avg(valor_total), 2)     as ticket_medio
# MAGIC from ecommerce.gold.fato_pedidos
# MAGIC where faturado
# MAGIC group by uf
# MAGIC order by ticket_medio desc

# COMMAND ----------

# MAGIC %md
# MAGIC ## Pergunta 3 · Categorias e produtos mais vendidos
# MAGIC
# MAGIC Por faturamento dos itens de pedidos faturados.

# COMMAND ----------

# MAGIC %sql
# MAGIC select
# MAGIC     categoria,
# MAGIC     sum(quantidade)             as unidades,
# MAGIC     round(sum(valor_item), 2)   as faturamento
# MAGIC from ecommerce.gold.fato_itens_pedido
# MAGIC where faturado
# MAGIC group by categoria
# MAGIC order by faturamento desc

# COMMAND ----------

# MAGIC %sql
# MAGIC select
# MAGIC     d.nome                        as produto,
# MAGIC     d.categoria,
# MAGIC     sum(f.quantidade)             as unidades,
# MAGIC     round(sum(f.valor_item), 2)   as faturamento
# MAGIC from ecommerce.gold.fato_itens_pedido f
# MAGIC join ecommerce.gold.dim_produto d on d.produto_id = f.produto_id
# MAGIC where f.faturado
# MAGIC group by d.nome, d.categoria
# MAGIC order by faturamento desc
# MAGIC limit 10

# COMMAND ----------

# MAGIC %md
# MAGIC ## Pergunta 4 · Atrasos de entrega por UF

# COMMAND ----------

# MAGIC %sql
# MAGIC select
# MAGIC     uf,
# MAGIC     sum(entregas)                                                    as entregas,
# MAGIC     sum(entregas_atrasadas)                                          as atrasadas,
# MAGIC     round(100 * sum(entregas_atrasadas) / sum(entregas), 1)          as pct_atraso,
# MAGIC     round(sum(dias_atraso_total) / nullif(sum(entregas_atrasadas), 0), 1) as dias_medios_de_atraso
# MAGIC from ecommerce.gold.agg_entregas
# MAGIC group by uf
# MAGIC order by pct_atraso desc

# COMMAND ----------

# MAGIC %md
# MAGIC ## Pergunta 5 · Etapa do cancelamento

# COMMAND ----------

# MAGIC %sql
# MAGIC select
# MAGIC     etapa_cancelamento,
# MAGIC     count(*)                                              as pedidos_cancelados,
# MAGIC     round(100 * count(*) / sum(count(*)) over (), 1)      as pct
# MAGIC from ecommerce.gold.fato_pedidos
# MAGIC where status = 'cancelado'
# MAGIC group by etapa_cancelamento
# MAGIC order by pedidos_cancelados desc
