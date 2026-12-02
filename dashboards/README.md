# Galahu Store · Painel comercial

AI/BI Dashboard sobre a camada Gold, com as 5 perguntas de negócio do projeto e filtros de período e UF.

![Painel comercial da Galahu Store no AI/BI Dashboard, página completa](painel_comercial_completo.png)

## Conteúdo

- **Cabeçalho:** logo, título e filtros Período e UF.
- **KPIs com tendência mensal:** Faturamento, Pedidos faturados, Ticket médio e Entregas atrasadas (%).
- **Vendas:** faturamento por mês, etapa do cancelamento e ticket médio por UF.
- **Produtos:** categorias e produtos mais vendidos.
- **Logística:** entregas no prazo e atrasadas por UF.

## Datasets

| Dataset | Tabela(s) da Gold | Pergunta |
|---|---|---|
| `vendas_diarias` | `agg_vendas_diarias` | 1 · faturamento por dia e mês |
| `pedidos_faturados` | `fato_pedidos` | 2 · ticket médio por UF |
| `itens_vendidos` | `fato_itens_pedido` + `dim_produto` | 3 · categorias e produtos |
| `entregas` | `agg_entregas` | 4 · atrasos por UF |
| `cancelamentos` | `fato_pedidos` | 5 · etapa do cancelamento |

## Arquivos

- [`painel_comercial.lvdash.json`](painel_comercial.lvdash.json): definição do dashboard (datasets, widgets e tema), sem IDs de ambiente.
- [`painel_comercial_completo.png`](painel_comercial_completo.png): captura do painel publicado inteiro, com dados fictícios.
- [`painel_comercial.png`](painel_comercial.png): captura da parte de cima do painel, usada no README principal.

Para recriar e publicar o dashboard a partir da definição, veja [09 · Dashboard](../docs/aprendizado/09-dashboard.md#3-definição-versionada).
