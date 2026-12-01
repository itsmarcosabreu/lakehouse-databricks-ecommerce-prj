# 02 · Gerador de dados

## Contexto

A Etapa 2 (ticket #4) entrega o gerador de dados fictícios da Galahu Store. Ele popula as 8 tabelas de origem criadas na Etapa 1 e simula a operação contínua da loja, o que dá à camada Bronze dados reais para ingerir, incluindo mudanças ao longo do tempo (novos pedidos, avanço de status, produtos descontinuados e reajustes de preço). O gerador também injeta registros inválidos de forma intencional, porque a origem não tem FKs nem CHECKs: a validação e a quarentena acontecem na Silver.

Entregas da etapa:

- Pacote Python `generator/`, com os modos `seed` (carga inicial) e `incremental` (nova carga sobre dados existentes).
- Injeção de ~8% de linhas inválidas por tabela, com um tipo de problema por linha e registro de quais linhas foram alteradas.
- Suíte de 22 testes em `tests/test_generator.py`, executada sem acesso ao banco.
- Carga executada no Supabase: um seed e um incremental.

Estrutura do pacote:

| Arquivo | Responsabilidade |
|---|---|
| `generator/generation.py` | Gera todos os registros em memória: `generate_seed`, `generate_incremental` e `build_state`. Devolve um `Batch` com `inserts`, `updates` e `problems` |
| `generator/dirt.py` | Injeta os registros inválidos (`apply_dirt`) e define as regras de cada tipo de problema |
| `generator/catalog.py` | Dados fixos do domínio: categorias, marcas, faixas de preço, UFs, regiões, transportadoras, prazos de entrega e probabilidade de atraso |
| `generator/db.py` | Acesso ao Postgres com `psycopg`: contagem e leitura das tabelas, e gravação de inserts e updates em uma transação única |
| `generator/__main__.py` | Interface de linha de comando |

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Separação entre geração e banco | `generation.py` e `dirt.py` não acessam o banco; só `db.py` lê e grava | Gerar e gravar linha a linha | A geração em memória permite testar tudo sem banco e oferece `--dry-run` |
| Operações no banco | Somente `INSERT` e `UPDATE` | `DELETE` físico | Exclusões viram `deleted_at` e cancelamentos viram status, para que a ingestão incremental por `updated_at` enxergue todas as mudanças |
| Transação | Uma única transação por execução (`conn.transaction()`) | Commit por tabela | Uma falha no meio da carga não deixa o banco com dados parciais |
| Ids | O gerador atribui os ids; no incremental, partem do maior id existente + 1 | Identity no banco | Alinhado à Etapa 1 (chaves `bigint` sem identity); permite montar as referências entre tabelas em memória |
| Sujeira | ~8% das linhas inseridas de cada tabela (exceto `categorias`), exatamente um problema por linha | Taxa única global; vários problemas por linha | Cada linha inválida tem uma causa identificável, o que permite conferir a regra correspondente na Silver |
| Variações de formato | CPF com ou sem pontuação (~50%) e UF em minúsculas (~5%) não contam como inválidos | Tratar como erro | São padronização, resolvida na Silver |
| Duplicidade de cliente | Cliente duplicado copia nome, CPF, e-mail, telefone e nascimento de um cliente de id menor; a origem é protegida de receber outra sujeira | Duplicar o cliente de id maior | A Silver mantém o menor id, então a origem precisa continuar válida |
| Referência órfã | Ids a partir de 900.000.000 | Ids aleatórios em qualquer faixa | Nunca colidem com ids reais |
| Ciclo de vida do pedido | `aguardando_pagamento` → `pago` → `enviado` → `entregue`, com cancelamento possível em qualquer etapa aberta; sem regressão de status | Status sorteado sem sequência | Dados coerentes entre pedido, pagamento e entrega |
| Registro do cancelamento | A etapa do cancelamento fica em pagamentos e entregas (ver tabela abaixo) | Apenas o status do pedido | Permite ao lakehouse identificar em que fase o pedido foi cancelado |
| Atraso de entrega | Probabilidade por região (`LATE_PROBABILITY`), maior no N e no NE | Probabilidade única | Gera variação geográfica para as análises de entrega |
| Passo no incremental | Cada pedido aberto avança no máximo um passo, com probabilidade 0,5 | Avançar até o estado final | Cada execução representa um curto intervalo de operação |
| Janela dos pedidos novos | Começa no último pedido gravado (no máximo 24 h antes) | Sempre as últimas 24 h | Os ids continuam crescendo com a data do pedido |
| Reprodução | `--seed N` fixa a semente; sem ela, é sorteada e exibida no resumo | Semente fixa no código | Permite reproduzir uma execução e ainda gerar dados diferentes a cada rodada |
| Proteções | O seed recusa rodar se o banco já tem dados; o incremental exige pedidos existentes | Sem verificação | Evita duplicar a carga inicial e gerar incremental sobre banco vazio |

Problemas injetados por tabela (`PROBLEMS_BY_TABLE` em `dirt.py`):

| Tabela | Problemas possíveis |
|---|---|
| `clientes` | `cpf_invalido`, `cliente_duplicado`, `data_impossivel` |
| `enderecos` | `referencia_orfa` |
| `produtos` | `valor_negativo`, `referencia_orfa` |
| `pedidos` | `referencia_orfa`, `data_impossivel` |
| `itens_pedido` | `valor_negativo`, `referencia_orfa` |
| `pagamentos` | `valor_negativo`, `referencia_orfa` |
| `entregas` | `referencia_orfa`, `data_impossivel` |

Significado de cada tipo:

| Tipo | Regra violada |
|---|---|
| `cpf_invalido` | Dígitos verificadores do CPF não conferem |
| `cliente_duplicado` | Mesmo CPF de um cliente de id menor |
| `data_impossivel` | Nascimento ou pedido no futuro; `data_prevista` da entrega anterior à criação da entrega |
| `valor_negativo` | `preco`, `preco_unitario` ou `valor` negativo |
| `referencia_orfa` | Chave que aponta para um registro inexistente (`categoria_id`, `cliente_id`, `produto_id` ou `pedido_id`) |

Registro do cancelamento:

| Cancelado em | Pagamento | Entrega |
|---|---|---|
| `aguardando_pagamento` | `recusado` | Não existe |
| `pago` | `estornado` | Recebe `deleted_at` |
| `enviado` | `estornado` | `devolvida` |

## Implementação

### 1. Configuração da conexão

A conexão usa `SUPABASE_DB_URL` (session pooler), lida do `.env` com `python-dotenv`. O `.env` foi criado a partir do `.env.example` e fica fora do Git.

```powershell
Copy-Item .env.example .env
```

### 2. Testes antes da implementação

Os testes de `tests/test_generator.py` foram escritos antes do código. A primeira execução falhou com `ModuleNotFoundError` (o pacote `generator` ainda não existia); depois da implementação, passaram.

```bash
uv run pytest
```

### 3. Execução do gerador

Carga inicial:

```bash
uv run python -m generator seed
```

Carga incremental:

```bash
uv run python -m generator incremental
```

Opções:

| Opção | Efeito |
|---|---|
| `--seed N` | Fixa a semente aleatória para reproduzir uma execução. Não repetir a mesma semente em incrementais consecutivos, porque CPFs e e-mails se repetiriam |
| `--dry-run` | Gera e mostra o resumo por tabela (inseridas, atualizadas, inválidas), sem gravar |

Parâmetros padrão:

| Modo | Parâmetros |
|---|---|
| `seed` | 10 categorias, 150 produtos, 500 clientes e 2.000 pedidos, distribuídos nos últimos 180 dias |
| `incremental` | 20 clientes novos, 150 pedidos novos, 2 produtos descontinuados via `deleted_at` e 5 produtos com preço reajustado (entre -10% e +10%); cada pedido aberto avança no máximo um passo, com probabilidade 0,5 |

### 4. Gravação

`db.write_batch` abre uma única transação. Primeiro insere as tabelas na ordem de `TABLES` (cadastros antes de transações) com `executemany`; depois executa os updates, agrupados por conjunto de colunas alteradas. Os nomes de tabela e coluna passam por `sql.Identifier`, e os valores, por placeholders. O `updated_at` das linhas é sobrescrito pelo trigger da Etapa 1.

## Problemas encontrados

Nenhum erro ocorreu na execução. Observação:

- No terminal Git Bash, a saída de `--help` mostra os acentos corrompidos (codificação do console). No PowerShell, a saída é normal. A causa é do terminal, e não do gerador.

## Resultado

Evidências coletadas em 30/11/2026, após um seed e um incremental.

**Testes:** 22 testes passam com `uv run pytest`, sem acesso ao banco. Cobertura:

- volume por tabela e taxa de ~8% de inválidos;
- todos os tipos de problema presentes;
- cada linha inválida viola a sua regra, e nenhuma linha válida viola regra alguma;
- colunas de controle preenchidas e ids únicos;
- CPF único entre os registros válidos;
- reprodutibilidade por semente;
- consistência entre status do pedido e do pagamento;
- ids do incremental posteriores aos existentes;
- ausência de regressão de status de pedido e de pagamento;
- soft delete de produtos e produtos descontinuados não vendidos;
- pedidos novos não mais antigos que os existentes.

**Contagem por tabela no Supabase:**

| Tabela | Linhas | Observação |
|---|---|---|
| `categorias` | 10 | |
| `produtos` | 150 | 148 ativos e 2 descontinuados (`deleted_at`) |
| `clientes` | 520 | 500 do seed e 20 do incremental |
| `enderecos` | 625 | |
| `pedidos` | 2.150 | 2.000 do seed e 150 do incremental |
| `itens_pedido` | 3.765 | |
| `pagamentos` | 2.150 | |
| `entregas` | 1.675 | 1.594 ativas; as demais são de pedidos cancelados depois de pagos |

**Pedidos por status:**

| Status | Pedidos |
|---|---|
| `entregue` | 1.421 |
| `cancelado` | 418 |
| `aguardando_pagamento` | 178 |
| `enviado` | 84 |
| `pago` | 49 |

**Registros inválidos, conferidos por consultas das regras no banco:**

| Problema | Linhas |
|---|---|
| Referências órfãs | 426 |
| Valores negativos | 252 |
| Datas impossíveis | 177 |
| CPFs repetidos | 16 |

Esses problemas somam 871 linhas. Com os CPFs inválidos, o total de linhas inseridas (11.045) tem ~8% de inválidos, conforme o esperado.

**Incremental:** 84 pedidos existentes foram atualizados.

**`updated_at`:** as linhas do seed têm o mesmo `updated_at`, porque o trigger usa `now()` e o seed é gravado em uma transação única. O comportamento é coerente com a limitação documentada na doc 01.

Conclusão: a origem tem dados com volume, ciclo de vida e sujeira controlados, o que habilita a construção da Bronze e, depois, as regras de validação da Silver.

## Referências

- Faker, localização `pt_BR`: https://faker.readthedocs.io/en/master/locales/pt_BR.html
- psycopg 3, `executemany` e cursores: https://www.psycopg.org/psycopg3/docs/api/cursors.html
- psycopg 3, composição segura de SQL (`sql.Identifier`): https://www.psycopg.org/psycopg3/docs/api/sql.html
- psycopg 3, transações: https://www.psycopg.org/psycopg3/docs/basic/transactions.html
- uv, execução de comandos e projetos: https://docs.astral.sh/uv/
