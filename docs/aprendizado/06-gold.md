# 06 · Gold: modelo estrela, agg_entregas e agg_vendas_diarias

## Contexto

A Etapa 6 (ticket #8) entrega a terceira camada do medalhão: a Gold, que organiza os dados validados da Silver em um modelo estrela em `ecommerce.gold`. Ela existe para que as perguntas de negócio sejam respondidas com consultas diretas, sem repetir as regras de limpeza, de junção e de definição de venda em cada análise. Como a Silver garante que todo filho tem pai válido, a Gold pode juntar fatos e dimensões sem tratar chaves órfãs.

Entregas da etapa:

- Notebook `notebooks/03_gold.py`, em formato Databricks source, com células SQL.
- 3 dimensões: `dim_cliente`, `dim_produto` e `dim_data`.
- 2 fatos: `fato_pedidos` (grão: pedido) e `fato_itens_pedido` (grão: item).
- 1 tabela agregada: `agg_entregas` (grão: UF × dia da entrega), que responde à pergunta 4 (atrasos de entrega por UF).
- Conferências com `assert` no fim do notebook e consultas de exemplo para as perguntas 2 a 5.

A pergunta 1 (faturamento por dia e por mês) é respondida por `agg_vendas_diarias`, adicionada no ticket #9 (seção "agg_vendas_diarias (ticket #9)", ao fim deste documento). As perguntas 2, 3 e 5 são respondidas diretamente pelos fatos, sem agregada própria.

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Estratégia de gravação | `CREATE OR REPLACE TABLE` a cada execução | `MERGE` incremental | A Gold é pequena e guarda só o valor atual de cada registro. A substituição é atômica e o Delta mantém o histórico de versões da tabela (`describe history`). O `MERGE` acrescentaria complexidade sem ganho para esse volume |
| Linguagem | Células SQL (`%sql`) para as tabelas | PySpark | As tabelas são junções e agregações; em SQL a regra fica legível e próxima do que o dashboard e o Genie consultam. Python só é usado nas conferências |
| Dados pessoais | CPF, e-mail e telefone não sobem para a Gold | Replicar todas as colunas da Silver | Nenhuma das 5 perguntas precisa deles, e a camada de consumo (dashboard e Genie) não deve expô-los |
| Definição de venda | `faturado` = status `pago`, `enviado` ou `entregue` e pedido não excluído (`deleted_at` nulo) | Cada consulta definir seu próprio filtro | Definição única, reaproveitada no faturamento, no ticket médio e no ranking de mais vendidos |
| Etapa do cancelamento | Deduzida do pagamento e da entrega, com `nao_identificada` quando a evidência foi para a quarentena (tabela abaixo) | Usar só o status `cancelado`, que não informa a etapa | A pergunta 5 exige a etapa; o status do pedido não a registra. Declarar `nao_identificada` evita atribuir uma etapa sem evidência |
| Entrega principal | A entrega ativa (sem `deleted_at`) de cada pedido; se houver mais de uma, a de `created_at` mais recente | Juntar todas as entregas | Mantém o grão de um registro por pedido em `fato_pedidos` |
| Atraso | Data da entrega em Brasília maior que `data_prevista`, só para entregas concluídas (`entregue`) | Considerar também entregas em andamento | Só uma entrega concluída tem data de entrega para comparar com a previsão |
| UF | UF do endereço de entrega do pedido | UF do endereço cadastral do cliente | É o destino da mercadoria, o que importa para ticket médio e atraso por região |
| Grão da `agg_entregas` | UF × dia da entrega, com contagens; o percentual de atraso é calculado na consulta | Uma linha por UF, com o percentual já calculado | O grão diário permite filtrar por período no dashboard, e somar contagens evita médias de médias |
| `fato_itens_pedido` | Desnormaliza categoria, data do pedido, UF e `faturado` | Exigir junção com `fato_pedidos` e `dim_produto` em toda consulta | Torna direta a consulta de mais vendidos (pergunta 3) |
| Conferências | `assert` no fim do notebook: grão, integridade com as dimensões e soma da agregada | Conferir só pela auditoria da etapa 04 | Uma Gold inconsistente falha na própria execução, antes de ser consumida |
| Valor atual | As dimensões guardam o valor atual de cada registro | Não se aplica | Basta para as perguntas de negócio |

Etapa do cancelamento (`etapa_cancelamento`), avaliada na ordem da tabela, só para pedidos com status `cancelado`:

| Evidência | Etapa |
|---|---|
| Entrega `devolvida` | `enviado` |
| Entrega excluída (`deleted_at`) | `pago` |
| Pagamento `recusado` | `aguardando_pagamento` |
| Nenhuma das anteriores (inclui pagamento `estornado` sem entrega na Silver, e pagamento e entrega na quarentena) | `nao_identificada` |

Um pagamento `estornado` sem entrega na Silver é `nao_identificada`: o pedido pode ter sido cancelado depois de pago ou depois de enviado, e a entrega que diferenciaria os dois casos foi rejeitada (a quarentena tem 15 entregas `devolvida`). Ver "Problemas encontrados".

## Implementação

### 1. Estrutura do notebook

O notebook segue o formato Databricks source, com markdown no início e entre os blocos de lógica. Cada tabela é criada com `CREATE OR REPLACE TABLE ... AS SELECT`, com `comment`, em `ecommerce.gold`. A ordem das células respeita as dependências: dimensões de cliente e produto, `fato_pedidos`, `fato_itens_pedido`, `dim_data`, `agg_entregas`, conferências e consultas de exemplo.

1. **`dim_cliente`:** uma linha por cliente da Silver, com `cliente_id`, `nome`, `data_nascimento`, `data_cadastro` (`created_at` convertido para Brasília) e `excluido` (soft delete na origem).
2. **`dim_produto`:** uma linha por produto, com junção à categoria da Silver para trazer o nome (`categoria`), o `preco_atual` e `descontinuado` (soft delete). O produto descontinuado permanece, porque as vendas antigas continuam apontando para ele.
3. **`fato_pedidos`:** uma linha por pedido. Junta o endereço de entrega (UF e cidade), o pagamento e a entrega principal. Calcula `valor_produtos` (`valor_total - valor_frete`), `faturado` e `etapa_cancelamento`. Os campos de entrega (`status_entrega`, `transportadora`, `data_envio`, `data_prevista`, `data_entrega`) só são preenchidos quando a entrega é ativa, e `data_entrega` só para status `entregue`. A consulta usa uma CTE para escolher a entrega principal (`row_number` por `pedido_id`, entregas ativas primeiro e `created_at` decrescente) e outra CTE, `base`, para o `select` principal. As colunas `dias_atraso` (`greatest(datediff(data_entrega, data_prevista), 0)`) e `entregue_no_prazo` (`data_entrega <= data_prevista`) são calculadas sobre `base`, só quando há data de entrega. As datas de negócio usam `to_date(convert_timezone('America/Sao_Paulo', ...))`.
4. **`fato_itens_pedido`:** uma linha por item ativo da Silver (`deleted_at` nulo), com `categoria_id`, `categoria`, `data_pedido`, `uf`, `status_pedido` e `faturado` trazidos de `fato_pedidos` e `dim_produto`, além de `quantidade`, `preco_unitario` e `valor_item` (`quantidade * preco_unitario`).
5. **`dim_data`:** um dia por linha, do menor `data_pedido` ao maior entre `data_pedido`, `data_prevista` e `data_entrega` de `fato_pedidos`, gerado com `explode(sequence(inicio, fim, interval 1 day))` em uma CTE. Traz ano, trimestre, mês, nome do mês, `ano_mes`, dia, dia da semana, nome do dia da semana (em português, com `element_at` sobre `array`) e `fim_de_semana`.
6. **`agg_entregas`:** entregas concluídas de pedidos não excluídos, agrupadas por `uf` e `data_entrega`, com `entregas`, `entregas_no_prazo`, `entregas_atrasadas` e `dias_atraso_total`.
7. **Conferências:** o notebook calcula, com a função `scalar`, 7 verificações e executa um `assert` que falha se alguma não passar:
   - `fato_pedidos` tem o mesmo número de linhas que `silver.pedidos`;
   - `pedido_id` é único em `fato_pedidos`;
   - `fato_itens_pedido` tem o mesmo número de linhas que os itens ativos da Silver;
   - os clientes dos pedidos existem em `dim_cliente`;
   - os produtos dos itens existem em `dim_produto`;
   - as datas dos pedidos existem em `dim_data`;
   - a soma de `entregas` em `agg_entregas` é igual às entregas concluídas de `fato_pedidos`.
8. **Consultas de exemplo** para as perguntas 2 (ticket médio por UF, com a contagem de pedidos), 3 (categorias e os 10 produtos com maior faturamento, só itens faturados), 4 (percentual e dias médios de atraso por UF, a partir de `agg_entregas`) e 5 (pedidos cancelados por etapa, com percentual).

### 2. Ajustes feitos durante a escrita

Dois ajustes foram feitos no rascunho, antes da primeira execução:

- O rascunho recriava `fato_pedidos` em uma segunda célula, lendo da própria tabela para acrescentar `dias_atraso` e `entregue_no_prazo`. Foi unificado em uma única consulta, com a CTE `base`.
- O `dim_data` usava `lateral view explode` sem alias; passou a usar `explode` em uma CTE.

### 3. Validação da consulta antes da execução

A consulta de `fato_pedidos` foi validada no SQL warehouse apenas com leitura (sem `CREATE`), agrupando por status e etapa. O resultado esperado e observado:

| Grupo | Total | Detalhe |
|---|---|---|
| Pedidos cancelados (antes da correção da regra de `estornado`) | 316 | `aguardando_pagamento` 205, `pago` 61, `enviado` 26, `nao_identificada` 24 |
| Pedidos entregues | 1.148 | 916 no prazo, 147 atrasados e 85 sem entrega na Silver (entrega rejeitada) |

### 4. Envio ao workspace

```bash
databricks workspace import /Users/<seu-email>/galahu-store/notebooks/03_gold --file notebooks/03_gold.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
```

O notebook foi executado com Run all no compute serverless.

## Problemas encontrados

Nenhum erro ocorreu durante a execução.

### Classificação ambígua do cancelamento

Na revisão de código, após a primeira execução, identificou-se que a regra "pagamento `estornado` sem entrega na Silver implica `pago`" classificava 3 pedidos como `pago` sem evidência. Nesses casos, o pedido pode ter sido cancelado depois de pago ou depois de enviado, e a entrega que diferenciaria os dois casos foi rejeitada (há 15 entregas `devolvida` na quarentena). A regra foi removida: esses pedidos passam a ser `nao_identificada`. O notebook foi corrigido e reexecutado; os números finais da pergunta 5 constam em Resultado.

### Limitações conhecidas

- **Entregas sem registro na Silver:** dos 1.148 pedidos entregues, 85 não têm entrega na Silver (a entrega foi rejeitada na validação). Eles ficam em `fato_pedidos` sem `data_entrega` e, por isso, fora de `agg_entregas`.
- **Etapa não identificada:** pedidos cancelados cuja evidência (pagamento ou entrega) foi para a quarentena, ou com pagamento `estornado` sem entrega na Silver, ficam como `nao_identificada`. Antes da correção eram 24; depois, 27.
- **UFs com poucos pedidos:** o ticket médio é instável. Por exemplo, RR tem 3 pedidos faturados e ticket médio de R$ 11.520,67. A consulta mostra a contagem de pedidos junto com o ticket médio para que a leitura considere o tamanho da amostra.

## Resultado

Evidências coletadas em 01/12/2026.

**Tabelas criadas.** 6 tabelas gerenciadas (MANAGED) em `ecommerce.gold`:

| Tabela | Linhas | Observação |
|---|---|---|
| `dim_cliente` | 496 | Clientes válidos da Silver |
| `dim_produto` | 138 | Produtos válidos da Silver |
| `dim_data` | 193 | Dias de 2026-06-04 a 2026-12-13 |
| `fato_pedidos` | 1.792 | Igual aos pedidos da Silver |
| `fato_itens_pedido` | 2.711 | Igual aos itens ativos da Silver |
| `agg_entregas` | 773 | A soma de `entregas` é 1.063 (916 no prazo + 147 atrasadas) |

`fato_pedidos` tem 1.282 pedidos faturados.

**Conferências.** As 7 verificações do notebook passaram; o `assert` não falhou.

**Exemplos de resposta.**

- **Pergunta 3 (categorias por faturamento):** Placas de vídeo R$ 1.908.007,80; Processadores R$ 638.247,92; Placas-mãe R$ 461.070,80.
- **Pergunta 4 (atraso por UF, UFs com pelo menos 30 entregas):**

  | Maiores percentuais | Menores percentuais |
  |---|---|
  | PA 41,0% (39 entregas) | SC 3,1% |
  | PI 36,7% | SP 5,6% (248 entregas) |
  | CE 29,5% | MG 6,5% |
  | MA 25,7% | RS 6,8% |
  | BA 20,5% | RJ 7,6% |

  O padrão é coerente com a maior probabilidade de atraso que o gerador aplica às regiões Norte e Nordeste.
- **Pergunta 2 (ticket médio por UF):** UFs com poucos pedidos têm ticket médio instável (ver limitações conhecidas).
- **Pergunta 5 (etapa do cancelamento):** antes da correção da regra de `estornado`, os 316 cancelados se distribuíam em `aguardando_pagamento` 205, `pago` 61, `enviado` 26 e `nao_identificada` 24 (consulta validada antes da execução). Distribuição final, após a correção e a reexecução: `aguardando_pagamento` 205 (64,9%), `pago` 58 (18,4%), `enviado` 26 (8,2%) e `nao_identificada` 27 (8,5%).

Conclusão (ticket #8): a Gold tinha 3 dimensões, 2 fatos e 1 agregada com o grão conferido, sem dados pessoais, e respondia às perguntas 2 a 5. A pergunta 1 foi atendida no ticket #9, descrito a seguir.

## agg_vendas_diarias (ticket #9)

### Contexto

O ticket #9 adiciona `ecommerce.gold.agg_vendas_diarias` em `notebooks/03_gold.py`. A tabela responde à pergunta 1 do README (faturamento por dia e por mês) e completa a Gold com 7 tabelas: 3 dimensões, 2 fatos e 2 agregadas.

### Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Grão | Um dia por linha, pela data do pedido (`data_pedido`, horário de Brasília) | Dia do pagamento ou da entrega | O faturamento é atribuído ao dia em que o pedido foi feito, o mesmo critério de `fato_pedidos` |
| Faturamento | Reaproveita a coluna `faturado` de `fato_pedidos`; `faturamento` é a soma de `valor_total` (produtos + frete), também separado em `faturamento_produtos` e `faturamento_frete` | Redefinir o filtro de status na agregada | Mantém a definição única de venda e permite separar produtos de frete |
| Situação do pedido | Cada pedido entra em uma única situação, com coluna própria: faturado, aguardando pagamento, cancelado (com `valor_cancelado`) ou excluído | Mostrar só o faturamento | O dashboard e o Genie podem mostrar o que foi faturado e o que ficou de fora, sem recalcular regras. `pedidos_realizados` = faturados + aguardando + cancelados; os excluídos ficam fora dele |
| Dias sem pedido | Aparecem na tabela, com zeros | Omitir esses dias | Séries e médias diárias não pulam dias |

### Construção

A consulta usa duas CTEs e um `left join`:

1. **`por_dia`:** agrega `fato_pedidos` por `data_pedido` com agregação condicional: `count_if` para as contagens por situação e `sum(case when ... then valor else 0 end)` para os valores.
2. **`calendario`:** dias de `dim_data` entre o primeiro e o último dia com pedido (`min` e `max` de `por_dia`). O corte é necessário porque a `dim_data` vai além do último pedido, já que inclui as datas de entrega prevista.
3. **Seleção final:** `calendario` com `left join` em `por_dia`, e `coalesce(..., 0)` em todas as medidas para os dias sem pedido.

A tabela é criada com `CREATE OR REPLACE TABLE ... AS SELECT` e `comment`, como as demais. O notebook também traz consultas de exemplo da pergunta 1: faturamento por mês (com pedidos faturados, ticket médio e cancelados) e por dia nos últimos 30 dias com dados. O ticket médio mensal usa `nullif` no divisor para evitar divisão por zero.

### Conferências

Quatro `assert` novos no notebook, além dos 7 anteriores:

- um dia por linha, sem buracos (`count(*) = count(distinct data)` e `count(*) = datediff(max, min) + 1`);
- soma de `faturamento` igual à soma de `valor_total` dos pedidos faturados em `fato_pedidos`;
- contagens por situação (faturados, aguardando, cancelados, excluídos) iguais às de `fato_pedidos`, e realizados + excluídos igual ao total de pedidos;
- em cada linha, `pedidos_realizados` = faturados + aguardando + cancelados.

### Resultado

- **Cobertura:** 181 dias, de 2026-06-04 a 2026-12-01, com 2 dias sem pedido.
- **Faturamento total:** R$ 5.626.446,39.
- **Pedidos por situação:** 1.282 faturados, 194 aguardando pagamento, 316 cancelados e 0 excluídos.
- **Tabelas na Gold:** 7.
- **Conferências:** passaram.
- **Testes:** `uv run pytest` com 22 passed.

Faturamento por mês (consulta da pergunta 1):

| Mês | Pedidos faturados | Faturamento (R$) | Ticket médio (R$) |
|---|---|---|---|
| 2026-06 | 86 | 372.647,84 | 4.333,11 |
| 2026-07 | 99 | 374.737,04 | 3.785,22 |
| 2026-08 | 155 | 564.736,05 | 3.643,46 |
| 2026-09 | 143 | 700.345,97 | 4.897,52 |
| 2026-10 | 277 | 1.281.519,39 | 4.626,42 |
| 2026-11 | 522 | 2.332.460,10 | 4.468,31 |
| 2026-12 | 0 | 0 | nulo |

Em 2026-12 não há pedido faturado: os pedidos de 01/12 ainda aguardam pagamento. O ticket médio é nulo porque o `nullif` evita a divisão por zero.

Esquema verificado: `data` é `date`; as contagens são `bigint`; `faturamento`, `valor_cancelado` e `faturamento_frete` são `decimal(22,2)`; `faturamento_produtos` é `decimal(23,2)`; o comentário de tabela está presente.

### Problemas encontrados

Nenhum nesta parte.

## Referências

- Databricks, `CREATE TABLE [USING]`: https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-table-using
- Databricks, função `sequence`: https://docs.databricks.com/aws/en/sql/language-manual/functions/sequence
- Databricks, função `explode`: https://docs.databricks.com/aws/en/sql/language-manual/functions/explode
- Kimball Group, técnicas de modelagem dimensional: https://www.kimballgroup.com/data-warehouse-business-intelligence-resources/kimball-techniques/dimensional-modeling-techniques/
