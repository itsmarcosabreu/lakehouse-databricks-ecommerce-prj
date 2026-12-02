# 01 · Origem no Supabase e leitura JDBC

## Contexto

A Etapa 1 (ticket #3) entrega a fonte OLTP do pipeline e comprova que o Databricks consegue lê-la com autenticação. Sem as tabelas de origem e sem credenciais seguras no workspace, a camada Bronze (`01_bronze`) não tem o que ingerir, pois ainda não foi executado o script para gerar os dados para dentro do Supabase.

Entregas da etapa:

- Projeto Supabase `ecommerce-oltp` (região sa-east-1, São Paulo; Postgres 17), criado pelo dashboard.
- Migration `supabase/migrations/20261130183248_criar_tabelas_origem.sql`, com as 8 tabelas de origem: `clientes`, `enderecos`, `categorias`, `produtos`, `pedidos`, `itens_pedido`, `pagamentos` e `entregas`.
- Secret scope `supabase` no Databricks, com as credenciais de conexão.
- Notebook `notebooks/00_teste_jdbc.py`, que valida autenticação e leitura via JDBC.
- `.env.example` com `SUPABASE_DB_URL` (session pooler), usada pelo gerador de dados.

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Chaves primárias | `bigint` sem identity; o gerador define os ids | Identity/serial no banco | O gerador controla os ids, o que facilita referências entre tabelas sem depender de retorno do banco |
| Integridade | Sem FKs e sem CHECKs | FKs e CHECKs no Postgres | Registros órfãos, valores negativos e datas inconsistentes devem chegar ao lakehouse; a validação acontece na Silver |
| Status | Coluna `text`, com valores documentados em comentários | Tipo `enum` | Valores inesperados não são rejeitados na origem |
| `updated_at` | Trigger `definir_updated_at` (`BEFORE INSERT OR UPDATE`) força `now()` | Confiar no valor enviado pelo cliente | Nenhuma linha nova fica com `updated_at` abaixo da watermark já lida pela Bronze, mesmo que o cliente envie outro valor |
| Momento gravado em `updated_at` | `now()` (início da transação) | `clock_timestamp()`; janela de sobreposição na leitura da Bronze | O gerador e a ingestão não rodam ao mesmo tempo: a Bronze só é executada depois que o gerador termina. Ver "Limitação conhecida" |
| Índice de watermark | Índice em `updated_at` em cada tabela | Sem índice | Acelera o filtro incremental da Bronze |
| Exclusão | Coluna `deleted_at` (soft delete); nenhuma linha é apagada fisicamente | `DELETE` físico | A exclusão passa a ser um evento que a ingestão incremental consegue capturar |
| Acesso pela API pública | RLS habilitado sem políticas | Deixar RLS desligado | Bloqueia a API pública (chave `anon`) do Supabase; a conexão Postgres do dono das tabelas continua com acesso |
| Credenciais no Databricks | Secret scope `supabase`, lido com `dbutils.secrets.get` | Credenciais no notebook ou em variáveis de ambiente | Nenhum segredo aparece no código nem no repositório |
| Conexão JDBC | Session pooler, porta 5432, `sslmode=require` | Transaction pooler (6543); conexão direta | Session pooler preserva o comportamento de sessão esperado pelo driver JDBC |

Colunas de controle presentes em todas as tabelas:

| Coluna | Função |
|---|---|
| `created_at` | Momento de negócio em que o registro foi criado |
| `updated_at` | Momento da última gravação; mantido pelo trigger e usado como watermark da ingestão incremental |
| `deleted_at` | Soft delete |

Valores de status documentados na migration:

| Tabela | Valores |
|---|---|
| `pedidos` | `aguardando_pagamento`, `pago`, `enviado`, `entregue`, `cancelado` |
| `pagamentos` | `pendente`, `aprovado`, `recusado`, `estornado` |
| `entregas` | `aguardando_envio`, `em_transito`, `entregue`, `devolvida` |

### Limitação conhecida: transações concorrentes com a ingestão

No Postgres, `now()` retorna o horário de **início** da transação, e não o do commit. Se uma transação longa do gerador começar antes de uma leitura da Bronze e for confirmada depois dela, as linhas chegam com `updated_at` menor que a watermark já registrada e não são lidas nas execuções seguintes.

Exemplo: o gerador abre a transação às 10:00:00 e faz o commit às 10:00:30. Uma execução da Bronze às 10:00:10 avança a watermark para além de 10:00:00. As linhas confirmadas às 10:00:30 têm `updated_at = 10:00:00` e ficam abaixo da watermark.

A limitação é aceita porque o cenário não ocorre neste projeto: o gerador é executado manualmente e a Bronze só roda depois que ele termina, sem concorrência entre escrita e leitura. Em uma origem com escrita contínua, as alternativas seriam ler com uma janela de sobreposição (`updated_at > watermark - margem`, com deduplicação na Silver) ou usar captura de mudanças (CDC) a partir do log do banco.

## Implementação

### 1. Projeto Supabase

O projeto `ecommerce-oltp` foi criado pelo dashboard do Supabase, na região sa-east-1 (South America, São Paulo), com Postgres 17.

### 2. Migration

```bash
npx supabase migration new criar_tabelas_origem
npx supabase link --project-ref <project-ref>
npx supabase db push
```

- `migration new` cria o arquivo em `supabase/migrations/`, que recebeu o SQL das 8 tabelas.
- `link` vincula o repositório ao projeto remoto e pede a senha do banco (digitada pelo operador).
- `db push` aplica as migrations pendentes no banco remoto.

A migration cria a função `public.definir_updated_at()` e as 8 tabelas. Um bloco `do $$ ... $$` percorre a lista de tabelas e, para cada uma, cria o trigger `trg_<tabela>_updated_at`, o índice `idx_<tabela>_updated_at` e habilita o RLS.

Conferência da aplicação:

```bash
npx supabase migration list --remote
```

### 3. Secret scope no Databricks

```bash
databricks secrets create-scope supabase --profile ecommerce
databricks secrets put-secret supabase senha --profile ecommerce
```

O segundo comando abre um prompt, e a senha foi gravada pelo operador. O scope `supabase` contém três chaves:

| Chave | Conteúdo |
|---|---|
| `jdbc_url` | URL JDBC do session pooler, porta 5432, com `sslmode=require` |
| `usuario` | Usuário no formato `postgres.<project-ref>` |
| `senha` | Senha do banco |

O host do pooler (`aws-0` ou `aws-1`) varia por projeto. Neste projeto, o host foi lido do arquivo que o `supabase link` grava em `supabase/.temp/` (ignorado pelo Git).

### 4. Notebook de teste JDBC

O notebook `notebooks/00_teste_jdbc.py` lê as credenciais com `dbutils.secrets.get`, monta as opções do conector JDBC do Spark (`url`, `user`, `password` e `driver = org.postgresql.Driver`) e executa:

1. Consulta ao `information_schema.tables` (schema `public`, tipo `BASE TABLE`) para listar as tabelas.
2. Leitura completa de `public.categorias` com `dbtable`, exibindo o esquema inferido pelo Spark.
3. Conferência com `assert`: o notebook falha se alguma das 8 tabelas esperadas não estiver visível.

Envio ao workspace e execução:

```bash
databricks workspace import /Users/<seu-email>/galahu-store/notebooks/00_teste_jdbc --file notebooks/00_teste_jdbc.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
```

Em seguida, o notebook foi executado com Run all no compute serverless. O driver `org.postgresql.Driver` já está disponível no serverless, sem instalar biblioteca.

## Problemas encontrados

### `migration list` falha sem `--remote`

- **Erro:** `npx supabase migration list` falhou com `ECONNREFUSED` em `127.0.0.1:54322`.
- **Causa:** na Supabase CLI v3, sem a flag `--remote` o comando consulta a instância local (porta 54322), e o projeto não usa Supabase local.
- **Solução:** usar `npx supabase migration list --remote`, que lista as migrations local e remota.

## Resultado

Evidências coletadas em 30/11/2026.

**Banco de dados (verificação no Postgres):**

- 8 tabelas criadas no schema `public`.
- Cada tabela tem 1 trigger.
- 0 FKs e 0 CHECKs.
- RLS ligado nas 8 tabelas.
- Colunas de controle (`created_at`, `updated_at`, `deleted_at`) presentes.
- `npx supabase migration list --remote` mostra a migration `20261130183248` aplicada local e remotamente.

**Teste do trigger** com uma linha temporária (`id = -1` em `categorias`):

| Operação | `updated_at` enviado | Resultado |
|---|---|---|
| `INSERT` | `2000-01-01` | Gravou o horário da gravação |
| `UPDATE` | `2000-01-01` | Gravou novo horário, 6 s depois do anterior |

A linha temporária foi removida após o teste.

**Advisor de segurança do Supabase:** "RLS Enabled No Policy" (nível INFO) nas 8 tabelas. O alerta é esperado: o RLS sem políticas é a decisão que bloqueia a API pública.

**Leitura JDBC no Databricks (`00_teste_jdbc`):**

- As 8 tabelas foram listadas via `information_schema`.
- Esquema inferido de `categorias`: `id` long, `nome` string, `created_at`, `updated_at` e `deleted_at` timestamp.
- A linha de teste foi lida.
- Mensagem final: `OK: 8 tabelas visíveis via JDBC.`

Conclusão: o compute serverless autentica no Postgres do Supabase e lê as tabelas de origem, o que habilita a construção da Bronze.

## Referências

- Supabase, gerenciamento de migrations: https://supabase.com/docs/guides/deployment/database-migrations
- Supabase, Row Level Security: https://supabase.com/docs/guides/database/postgres/row-level-security
- Supabase, conexão com o banco e poolers: https://supabase.com/docs/guides/database/connecting-to-postgres
- Postgres, triggers: https://www.postgresql.org/docs/current/plpgsql-trigger.html
- Databricks, secrets e secret scopes: https://docs.databricks.com/aws/en/security/secrets/
- Databricks, leitura de bancos externos via JDBC: https://docs.databricks.com/aws/en/connect/external-systems/jdbc
