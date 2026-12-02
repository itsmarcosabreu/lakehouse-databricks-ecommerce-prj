# 10 · Espaço Genie "Galahu Store - Agent"

## Contexto

A Etapa 10 (ticket #13) entrega o segundo recurso de consumo sobre a Gold: um espaço Genie, que responde em português às perguntas de negócio, gera o SQL correspondente e o executa sobre as tabelas de `ecommerce.gold`. Complementa o dashboard da etapa anterior: o dashboard traz visões fixas, e o Genie atende perguntas livres, incluindo recortes que o painel não exibe.

O espaço tem o título "Galahu Store - Agent" e a descrição "Perguntas em português sobre vendas, produtos, entregas e cancelamentos da Galahu Store, respondidas a partir da camada Gold."

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Fontes de dados | As 7 tabelas de `ecommerce.gold`: `agg_entregas`, `agg_vendas_diarias`, `dim_cliente`, `dim_data`, `dim_produto`, `fato_itens_pedido` e `fato_pedidos` | Apenas as tabelas usadas pelas 5 perguntas | O Genie consulta somente a Gold, que já responde às 5 perguntas; nenhuma tabela foi criada para ele |
| Compute | Serverless Starter Warehouse | Outro warehouse | Alinhado à Free Edition |
| Criação e ajuste | Espaço criado na interface do workspace e depois ajustado pela CLI (`genie get-space` e `genie update-space`) | Montar tudo pela interface | A configuração fica exportável e editável como JSON (`serialized_space`) |
| Regras de negócio | Uma instrução de texto (`text_instructions`) | Colocar as regras na descrição do espaço | A descrição é exibida aos usuários e não serve de instrução para gerar SQL |
| Exemplos de SQL | 6 consultas SQL de exemplo (`example_question_sqls`) | SQL como texto corrido na instrução | Só as consultas de exemplo são tratadas como SQL de referência pelo Genie |
| Perguntas sugeridas | 5 (`sample_questions`), as perguntas do README | Perguntas adicionais | Cobrem o escopo definido para a Gold |
| Divisões | Regra explícita de proteger o divisor (`try_divide(a, b)` ou `a / nullif(b, 0)`) | Confiar no `HAVING` | Ver "Problemas encontrados" |

### Instrução de texto

A instrução (um único item, o máximo aceito em `text_instructions`) pede respostas em português do Brasil, com valores em reais, e reúne estas regras:

- **Faturado:** só pedidos com `faturado = true`, isto é, status pago, enviado ou entregue e não excluídos. Faturamento é a soma de `valor_total` (produtos + frete).
- **Ticket médio:** faturamento dividido pela quantidade de pedidos faturados.
- **Status:** `aguardando_pagamento`, `pago`, `enviado`, `entregue` e `cancelado`.
- **`excluido`:** indica pedido apagado na origem (soft delete); é ignorado, salvo pedido explícito.
- **Cancelamento:** `status = 'cancelado'` e `excluido = false`. A coluna `etapa_cancelamento` tem 4 valores: `aguardando_pagamento`, `pago`, `enviado` e `nao_identificada` (a evidência do pagamento ou da entrega foi rejeitada na validação).
- **Atraso:** `entregue_no_prazo` e `dias_atraso` em `fato_pedidos`; para recortes por UF ou período, preferir `agg_entregas`. Taxa de atraso = soma de `entregas_atrasadas` dividida pela soma de `entregas`.
- **Faturamento por dia ou mês:** `agg_vendas_diarias` junto com `dim_data`, pela coluna `data`, para obter `ano_mes`.
- **Mais vendidos:** `fato_itens_pedido` com `faturado = true`; o nome do produto vem de `dim_produto`.
- **Datas e UF:** horário de Brasília; a UF é a do endereço de entrega.
- **Dados pessoais:** a Gold não os tem; o Genie deve dizer que não estão disponíveis.
- **Divisão por zero:** proteger todo divisor com `try_divide(a, b)` ou `a / nullif(b, 0)`; o `HAVING` não impede a divisão, porque as colunas são calculadas antes do filtro.
- **Formato:** citar a tabela usada ao final de cada resposta e mostrar valores em R$ com separador de milhar e duas casas decimais.

### Consultas SQL de exemplo

São 6, uma por tema: faturamento por mês, ticket médio por UF, categorias mais vendidas, produtos mais vendidos, UFs com mais atrasos e etapa do cancelamento. A de atrasos, que protege as duas divisões com `try_divide`:

```sql
select uf, sum(entregas) as entregas, sum(entregas_atrasadas) as atrasadas,
       round(100 * try_divide(sum(entregas_atrasadas), sum(entregas)), 1) as pct_atraso,
       round(try_divide(sum(dias_atraso_total), sum(entregas_atrasadas)), 1) as media_dias_atraso
from ecommerce.gold.agg_entregas
group by uf
having sum(entregas) >= 20
order by pct_atraso desc
```

## Implementação

### 1. Criação do espaço

O espaço foi criado na interface do workspace, com as 7 tabelas da Gold como fontes e o Serverless Starter Warehouse como compute.

### 2. Exportação da configuração

```bash
databricks genie get-space <space_id> --include-serialized-space --profile ecommerce -o json
```

A configuração completa vem no campo `serialized_space`, um JSON em versão 2. Cada item (instrução, consulta de exemplo, pergunta sugerida) tem um id hexadecimal de 32 caracteres, e as listas ficam ordenadas por id.

### 3. Edição e reenvio

O `serialized_space` foi editado (instrução de texto, consultas de exemplo e perguntas sugeridas) e enviado de volta num arquivo de requisição:

```bash
databricks genie update-space <space_id> --json @genie_update_req.json --profile ecommerce
```

O arquivo `genie_update_req.json` é temporário e não deve ser versionado.

### 4. Teste pela API

Cada pergunta foi feita pela API. O comando espera a resposta e devolve o SQL gerado nos anexos (`attachments`):

```bash
databricks genie start-conversation <space_id> "<pergunta>" --profile ecommerce -o json
```

O SQL gerado foi executado e comparado com consultas de referência.

## Problemas encontrados

### Regras na descrição e SQL como texto

- **Erro:** na configuração inicial, as regras de negócio estavam no campo de descrição do espaço, e a única instrução de texto continha as 5 perguntas com seus SQLs como texto corrido. Os nomes de coluna também tinham sublinhado escapado de markdown (`valor\_total`).
- **Causa:** a descrição é exibida aos usuários e não serve de instrução para gerar SQL, e SQL escrito em texto não é tratado como consulta de exemplo.
- **Solução:** as regras foram movidas para a instrução de texto, a descrição ficou curta, e os SQLs foram cadastrados como consultas de exemplo (`example_question_sqls`). O `\_` foi removido dos nomes de coluna.

### "No data" na pergunta de atrasos

- **Erro:** a pergunta sobre UFs com mais atrasos voltou sem dados.
- **Causa:** o Genie acrescentou por conta própria a coluna `sum(dias_atraso_total) / sum(entregas_atrasadas)` (média de dias de atraso). Em ES e MS não há entregas atrasadas, então o divisor é 0; no modo ANSI isso gera o erro `DIVIDE_BY_ZERO`. O `having sum(entregas) >= 20` não impede o erro, porque as colunas do `SELECT` são calculadas para todos os grupos.
- **Solução:** regra de proteger divisores nas instruções e SQL de exemplo de atrasos com `try_divide` em `pct_atraso` e `media_dias_atraso`.

## Resultado

As 5 perguntas sugeridas foram feitas pela API (02/12/2026), e o SQL gerado pelo Genie foi executado e comparado com consultas de referência. Todas bateram.

| Pergunta | Resposta do Genie |
|---|---|
| P1 Faturamento por mês | 7 meses (2026-06 a 2026-12); novembro com R$ 2.561.963,38 e 587 pedidos faturados |
| P2 Ticket médio por UF | RR R$ 11.520,67 (3 pedidos), TO R$ 6.417,24, MS R$ 5.679,98 |
| P3 Categorias e produtos mais vendidos | Ver nota abaixo |
| P4 UFs com mais atrasos (20 entregas ou mais) | PA 41,0% (16 de 39), PI 36,7%, CE 31,1%, MA 25,7%, BA 20,5%; após a correção, sem erro |
| P5 Etapa do cancelamento | `aguardando_pagamento` 218 (65,1%), `pago` 60 (17,9%), `nao_identificada` 30 (9,0%), `enviado` 27 (8,1%) |

**P3.** A pergunta combinada "Quais as categorias e os produtos mais vendidos?" devolve o ranking de produtos por unidades, com a categoria: Crucial P3 800 (41 unidades), Kingston Fury Beast 580 (37) e Noctua NH 570 (36). Perguntada isoladamente, "Quais as categorias mais vendidas?" gera o ranking por faturamento: Placas de vídeo R$ 2.001.824,70, Processadores R$ 652.632,42 e Placas-mãe R$ 483.202,50.

**Recorte diário.** A pergunta 1 do README fala em dia e mês. Uma pergunta livre sobre o dia de maior faturamento em novembro respondeu 30/11/2026 (segunda-feira), com R$ 436.910,33, 118 pedidos faturados e 17,05% do mês, conferido por SQL.

Os 6 SQLs de exemplo executam sem erro. **Testes:** `uv run pytest` com 22 passed.

## Referências

- Databricks, AI/BI Genie: https://docs.databricks.com/aws/en/genie/
- Databricks, boas práticas de curadoria de um espaço Genie: https://docs.databricks.com/aws/en/genie/best-practices
- Databricks CLI, comando `genie`: https://docs.databricks.com/aws/en/dev-tools/cli/reference/genie-commands
- Databricks SQL, função `try_divide`: https://docs.databricks.com/aws/en/sql/language-manual/functions/try_divide
- Databricks SQL, modo ANSI: https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-ansi-compliance
