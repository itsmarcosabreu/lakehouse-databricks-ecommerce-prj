# 09 · AI/BI Dashboard "Galahu Store · Painel comercial"

## Contexto

A Etapa 9 (ticket #12) entrega a camada de consumo: um AI/BI Dashboard sobre a Gold, com uma página ("Visão geral") que responde às 5 perguntas de negócio e traz filtros de período e UF. É a primeira etapa em que os dados do medalhão chegam a quem consome: até aqui as tabelas Gold eram consultadas apenas por SQL.

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Criação | Dashboard criado e atualizado pela Databricks CLI (`lakeview update`), com o JSON serializado | Montar tudo pela interface | O conteúdo é reproduzível por comando; um rascunho criado na interface foi substituído pelo conteúdo completo no mesmo dashboard, mantendo o link |
| Fonte de dados | Cinco datasets com consultas sobre a Gold, sem prefixo de catálogo e schema; `--dataset-catalog ecommerce --dataset-schema gold` fixa o padrão | Nomes completos nas consultas | Garante que todas as consultas leiam só a Gold |
| Grão dos datasets | Linhas por pedido, item ou dia, sem pré-agregação | Datasets já agregados | Os filtros recortam as linhas antes da agregação feita pelos widgets |
| Pergunta 1 (faturamento por mês) | Lê `agg_vendas_diarias` (grão dia, sem UF) | Ler `fato_pedidos` para permitir filtro por UF | A tabela agregada já existe na Gold; em consequência o filtro de UF não afeta esse gráfico, o que está dito no subtítulo dele |
| Taxa de atraso | Medida de dataset `SUM(entregas_atrasadas) / SUM(entregas)` | Calcular por widget | A razão é recalculada corretamente em qualquer recorte de período e UF, em vez de somar taxas |
| Compute | Serverless Starter Warehouse | Outro warehouse | Alinhado à Free Edition |
| Publicação | Com credenciais embutidas (`--embed-credentials`) | Credenciais do leitor | Quem abre o dashboard publicado não precisa de acesso direto às tabelas |
| Logo | Imagem em `docs/imgs/galahu_logo_dashboard.png`, servida pelo endereço raw do GitHub e exibida em um widget de texto markdown | Upload da imagem no dashboard | O AI/BI Dashboard não aceita upload de imagem |

### Datasets

| Dataset | Consulta | Linhas |
|---|---|---|
| `vendas_diarias` | `select data, faturamento, pedidos_faturados, pedidos_cancelados from agg_vendas_diarias order by data` | 182 |
| `pedidos_faturados` | `select pedido_id, data_pedido, uf, valor_total from fato_pedidos where faturado` | 1.354 |
| `itens_vendidos` | `select i.data_pedido, i.uf, i.categoria, p.nome as produto, i.quantidade, i.valor_item from fato_itens_pedido i join dim_produto p on p.produto_id = i.produto_id where i.faturado` | 2.038 |
| `entregas` | `select data_entrega, uf, entregas, entregas_no_prazo, entregas_atrasadas, dias_atraso_total from agg_entregas` | 781 |
| `cancelamentos` | `select pedido_id, data_pedido, uf, etapa_cancelamento from fato_pedidos where status = 'cancelado' and not excluido` | 335 |

O dataset `entregas` define a medida "Taxa de atraso" = `SUM(entregas_atrasadas) / SUM(entregas)`.

### Layout

- **Cabeçalho:** logo, título e filtros Período e UF.
- **KPIs (4), cada um com tendência mensal:** Faturamento (`SUM(valor_total)`), Pedidos faturados (`COUNT`), Ticket médio (`AVG(valor_total)`) e Entregas atrasadas (Taxa de atraso, em %).
- **Seção Vendas:** P1 Faturamento por mês (barras, por mês); P5 Etapa do cancelamento (rosca, com cor fixa por etapa); P2 Ticket médio por UF (barras ordenadas, com a quantidade de pedidos no tooltip).
- **Seção Produtos:** P3 categorias (barras horizontais) e tabela de produtos (unidades e faturamento).
- **Seção Logística:** P4 entregas no prazo e atrasadas por UF (barras empilhadas).

### Filtros

| Filtro | Tipo | Campos ligados |
|---|---|---|
| Período | Intervalo de datas | `vendas_diarias.data`, `pedidos_faturados.data_pedido`, `itens_vendidos.data_pedido`, `entregas.data_entrega`, `cancelamentos.data_pedido` |
| UF | Seleção múltipla | `pedidos_faturados`, `itens_vendidos`, `entregas`, `cancelamentos` (não `vendas_diarias`, que não tem UF) |

### Identidade visual

Tema com as cores do logo: ciano `#12B8C4`, laranja `#FFA600`, verde-limão `#A3B936` e texto `#1B2A33`. Fundo `#F3F6F8`, cartões brancos com cantos de 12 px, fonte Inter e variantes para modo escuro.

## Implementação

### 1. Atualização do dashboard

O conteúdo (datasets, páginas, widgets e tema) é enviado como JSON serializado. O catálogo e o schema padrão dos datasets são fixados na própria chamada:

```bash
databricks lakeview update <dashboard_id> --display-name "Galahu Store · Painel comercial" --warehouse-id <warehouse_id> --dataset-catalog ecommerce --dataset-schema gold --serialized-dashboard "<json>" --profile ecommerce
```

### 2. Publicação

```bash
databricks lakeview publish <dashboard_id> --warehouse-id <warehouse_id> --embed-credentials --profile ecommerce
```

### 3. Definição versionada

A definição do dashboard (datasets, página, widgets e tema) fica em `dashboards/painel_comercial.lvdash.json`, no mesmo formato de um arquivo exportado do workspace. O arquivo não contém IDs de dashboard ou warehouse nem catálogo e schema: as consultas usam nomes de tabela sem prefixo, e o padrão `ecommerce.gold` é informado na criação.

Para recriar o dashboard a partir do arquivo (PowerShell), o corpo da requisição é montado num arquivo, porque a definição é longa demais para ir inteira na linha de comando:

```powershell
$definicao = [IO.File]::ReadAllText("$PWD\dashboards\painel_comercial.lvdash.json")
$corpo = @{ display_name = "Galahu Store · Painel comercial"; serialized_dashboard = $definicao } | ConvertTo-Json -Compress
[IO.File]::WriteAllText("$PWD\criar_dashboard.json", $corpo)
databricks lakeview create --warehouse-id <warehouse_id> --dataset-catalog ecommerce --dataset-schema gold --json "@criar_dashboard.json" --profile ecommerce
databricks lakeview publish <dashboard_id> --warehouse-id <warehouse_id> --embed-credentials --profile ecommerce
```

`ReadAllText` lê a definição como texto puro e `WriteAllText` grava em UTF-8 sem BOM. No Windows PowerShell 5.1, `Get-Content` acrescenta propriedades ao texto lido, e o `ConvertTo-Json` passa a gerar um objeto no lugar da string. Esse passo foi testado até a geração de `criar_dashboard.json`; o `create` não foi executado, porque o dashboard já existe. O arquivo `criar_dashboard.json` é temporário e não deve ser versionado.

Alterações feitas na interface só passam para o repositório se o arquivo for atualizado a partir do dashboard (`databricks lakeview get <dashboard_id>`, campo `serialized_dashboard`).

## Problemas encontrados

### Logo cortado no widget do cabeçalho

- **Erro:** o logo original (`docs/imgs/GALAHU_WHITE_STKBLACK.png`, 1920×1080, com margens transparentes) aparecia cortado no widget do cabeçalho, com barra de rolagem.
- **Causa:** a imagem é ajustada à largura do widget e, por causa das margens transparentes, a altura excedia o espaço disponível.
- **Solução:** versão recortada rente ao desenho, com proporção de cerca de 6:1 e 2015×325 px (`docs/imgs/galahu_logo_dashboard.png`).

## Resultado

- 1 dashboard no estado `ACTIVE`.
- 5 datasets com catálogo `ecommerce` e schema `gold`, citando somente `agg_vendas_diarias`, `fato_pedidos`, `fato_itens_pedido`, `dim_produto` e `agg_entregas`.
- Todos os datasets executam, e os campos usados pelos widgets batem com as colunas das consultas.
- Filtros ligados aos campos conforme a tabela acima.
- Versão publicada com credenciais embutidas.
- URL do logo responde HTTP 200.
- **Testes:** `uv run pytest` com 22 passed.

## Referências

- Databricks, AI/BI Dashboards: https://docs.databricks.com/aws/en/dashboards/
- Databricks, filtros em dashboards: https://docs.databricks.com/aws/en/dashboards/filters
- Databricks, publicar um dashboard e credenciais embutidas: https://docs.databricks.com/aws/en/dashboards/share
- Databricks CLI, comando `lakeview`: https://docs.databricks.com/aws/en/dev-tools/cli/reference/lakeview-commands
