# 05 · Silver: limpeza, deduplicação, MERGE e quarentena

## Contexto

A Etapa 5 (ticket #7) entrega a segunda camada do medalhão: a Silver, que transforma as 8 tabelas da Bronze em tabelas tipadas, padronizadas e deduplicadas em `ecommerce.silver`. Ela existe porque a origem não tem FKs nem CHECKs, de propósito, e a Bronze guarda todas as versões de cada linha como chegaram. A Silver é o ponto em que os dados passam a ser confiáveis: cada chave fica em um único lugar, na tabela Silver (quando válida) ou na quarentena (quando reprovada em alguma regra).

Entregas da etapa:

- Notebook `notebooks/02_silver.py`, em formato Databricks source.
- 8 tabelas Delta em `ecommerce.silver`, com o mesmo nome das tabelas de origem, contendo a versão mais recente de cada chave válida.
- `ecommerce.silver.quarentena`, tabela única com a versão atual de cada chave rejeitada: `tabela_origem`, `chave`, `motivo`, `registro` (registro completo em JSON), `updated_at` e `rejeitado_em`.
- `ecommerce.silver.motivos_quarentena` (colunas `motivo` e `descricao`), com uma linha por motivo e uma descrição em linguagem simples, regravada a cada execução (`overwrite`) a partir do dicionário `REASON_DESCRIPTIONS`, que é a única fonte das descrições.
- Uma reconciliação que falha o notebook se `chaves distintas na Bronze ≠ Silver + quarentena` em alguma tabela, e uma consulta da quarentena por motivo.

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Quando um pai é rejeitado | Quarentena em cascata: o filho cujo pai existe na origem mas foi rejeitado vai para a quarentena com o motivo `referencia_rejeitada`, distinto de `referencia_orfa` (pai inexistente) | Manter o filho na Silver e rejeitar só órfãos de verdade | Com a alternativa, a Gold teria fatos apontando para chaves fora das dimensões, o que exigiria um membro "desconhecido" ou relaxar a checagem de integridade da auditoria. Custo aceito: parte dos movimentos sai das análises (ver Resultado) |
| Escopo do processamento | A Silver é recalculada a partir de todas as chaves da Bronze a cada execução e aplicada por MERGE | Processar só os lotes novos da Bronze | Com a cascata, rejeitar um pai muda o status de filhos antigos que não mudaram na origem; processar só os lotes novos deixaria a Silver inconsistente. O volume é pequeno e o MERGE só regrava o que mudou |
| Deduplicação | Maior `updated_at` por `id`, com desempate por `_ingerido_em` | Só `updated_at` | Torna o resultado determinístico quando duas versões têm o mesmo `updated_at` |
| Soft delete | Mantido na Silver, com `deleted_at` preenchido; um pai com soft delete continua válido | Remover da Silver as linhas excluídas | A Gold decide como tratá-las: a etapa do cancelamento depende das entregas excluídas, e um produto descontinuado não invalida as vendas antigas dele |
| Motivo por registro | Um único motivo: o da primeira regra violada, na ordem órfã, regras intrínsecas, rejeitada | Registrar todos os motivos violados | Mantém a quarentena com uma linha por chave e torna a contagem por motivo uma partição |
| Granularidade da quarentena | A versão atual de cada chave rejeitada, com MERGE por `(tabela_origem, chave)`; a linha é removida quando a chave deixa de ser rejeitada | Acrescentar uma linha a cada rejeição (histórico) | Cada chave da Bronze fica em exatamente um lugar, o que permite a reconciliação. O registro completo fica em JSON |
| Descrição dos motivos | Tabela `ecommerce.silver.motivos_quarentena` no lakehouse, com uma linha por motivo, regravada a cada execução a partir de `REASON_DESCRIPTIONS` | Descrições só na documentação | Quem consulta a quarentena, inclusive o Genie, entende o motivo sem ler o código. Manter o dicionário como fonte única evita descrições divergentes |
| Fuso das regras de data | Horário de Brasília (`America/Sao_Paulo`) | UTC | É o horário do negócio |
| Formato diferente | Corrigido, não rejeitado (CPF com pontuação, UF em minúsculas, e-mail com maiúsculas) | Rejeitar o registro | A diferença é de apresentação, e o dado continua identificável |
| Validação de CPF | SQL puro, com `aggregate` e `sequence` | UDF em Python | Evita a serialização linha a linha de uma UDF e mantém a regra legível em uma expressão |

## Implementação

### 1. Estrutura do notebook

O notebook segue o formato Databricks source, com markdown no início e entre os blocos de lógica:

1. **Contrato das tabelas:** os dicionários `COLUMNS` (colunas e tipos de cada tabela, mais `created_at`, `updated_at` e `deleted_at`) e `PARENTS` (chaves estrangeiras lógicas). As tabelas são processadas na ordem do contrato, com os cadastros antes dos movimentos: `categorias`, `produtos`, `clientes`, `enderecos`, `pedidos`, `itens_pedido`, `pagamentos`, `entregas`. Valores monetários são `decimal(12,2)`, ids são `bigint` e as datas de negócio são `date` ou `timestamp` conforme o contrato.
2. **Versão mais recente** (`latest_versions`): `row_number` por `id`, ordenado por `updated_at` e `_ingerido_em` decrescentes, mantendo a primeira linha. As colunas `_ingerido_em` e `_tabela_origem` não seguem para a Silver.
3. **Tipagem e padronização** (`standardize`): conversão para o tipo do contrato; nos textos, remoção de espaços nas pontas, redução de espaços repetidos e conversão de texto vazio em nulo. CPF, telefone e CEP ficam só com dígitos; UF em maiúsculas; e-mail, status e método de pagamento em minúsculas.
4. **Regras de validação** (`intrinsic_rules`), que dependem só do próprio registro:

   | Motivo | Tabelas | Regra |
   |---|---|---|
   | `cpf_invalido` | clientes | CPF sem 11 dígitos, com todos os dígitos iguais ou com dígitos verificadores que não conferem |
   | `data_impossivel` | clientes, pedidos, entregas | Nascimento posterior à data atual em Brasília; `data_pedido` posterior ao instante atual; `data_prevista` anterior à data de criação da entrega (`created_at` convertido para Brasília) |
   | `valor_negativo` | produtos, itens_pedido, pagamentos | `preco`, `preco_unitario` ou `valor` menor que zero |
   | `cliente_duplicado` | clientes | Mesmo CPF de um cliente de `id` menor; o de menor `id` é mantido |

   A data atual em Brasília é `to_date(convert_timezone('America/Sao_Paulo', current_timestamp()))`.
5. **Descrição dos motivos:** regrava `ecommerce.silver.motivos_quarentena` (modo `overwrite`) a partir do dicionário `REASON_DESCRIPTIONS`, a única fonte das descrições.
6. **Regras de referência** (`add_reference_flags`): para cada chave estrangeira, o registro é comparado com dois conjuntos de ids do pai. Os **existentes** são todas as chaves do pai na Bronze; fora deles, o motivo é `referencia_orfa` (inclui chave estrangeira nula). Os **válidos** são as chaves do pai já gravadas na Silver nesta execução; existir na Bronze mas não na Silver significa que o pai foi rejeitado, e o motivo é `referencia_rejeitada`. A ordem de processamento garante que a Silver do pai já esteja atualizada quando os filhos são avaliados.
7. **Classificação** (`classify`): padroniza a versão atual, anexa as marcas de referência e calcula `_motivo` com `first_failure`, que devolve o nome da primeira regra violada na ordem órfã, intrínsecas, rejeitada, ou nulo quando o registro é válido.
8. **MERGE na Silver** (`merge_silver`), pela chave `id`: `UPDATE *` quando a versão de origem tem `updated_at` maior, `INSERT *` para chave nova e `DELETE` para chave que saiu do conjunto válido (`when not matched by source`).
9. **MERGE na quarentena** (`merge_quarantine`), pela chave `(tabela_origem, chave)`: atualiza quando `updated_at` ou `motivo` mudaram, insere rejeições novas e apaga, restrito à tabela processada, as chaves que deixaram de ser rejeitadas.
10. **Execução e reconciliação:** o laço processa as 8 tabelas na ordem do contrato, gravando a quarentena de cada tabela logo depois da Silver correspondente. Em seguida, compara `bronze_chaves` (chaves distintas) com `silver + quarentena` e executa um `assert`, e por fim exibe a quarentena por motivo, com a descrição.

As tabelas de destino são criadas vazias na primeira execução (`ensure_table`, e a criação da quarentena com esquema explícito), e o MERGE as preenche.

### 2. Teste das expressões antes da execução

As expressões de CPF e de data em horário de Brasília foram testadas no SQL warehouse antes de executar o notebook:

| Entrada | Resultado esperado | Observado |
|---|---|---|
| `529.982.247-25` (após remover a pontuação) | válido | válido |
| `52998224726` | inválido | inválido |
| `11144477735` | válido | válido |
| `11111111111` | rejeitado pela regra de dígitos repetidos | rejeitado |

A expressão `to_date(convert_timezone('America/Sao_Paulo', current_timestamp()))` retornou a data local.

### 3. Envio ao workspace

```bash
databricks workspace import /Users/<seu-email>/galahu-store/notebooks/02_silver --file notebooks/02_silver.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
```

O notebook foi executado com Run all no compute serverless e executado de novo para conferir a reexecução.

## Problemas encontrados

Nenhum erro ocorreu durante as execuções.

### Limitações conhecidas

Pontos levantados na revisão do código e mantidos, porque não ocorrem com os dados do gerador:

- **Duplicado de um cliente rejeitado:** o ranking de `cliente_duplicado` considera todos os clientes com o mesmo CPF. Se o de menor `id` for rejeitado por outra regra, o de `id` maior também vai para a quarentena, e nenhum dos dois fica na Silver. O gerador sempre copia o CPF de um cliente válido.
- **Mudança de padronização:** o MERGE só atualiza uma chave quando chega uma versão com `updated_at` maior. Se a regra de padronização mudar, as linhas já gravadas só são reprocessadas quando mudarem na origem, ou se a tabela Silver for recriada.
- **Descrições dos motivos:** `REASON_DESCRIPTIONS` é mantido à parte das regras. Um motivo novo precisa ser acrescentado ao dicionário para ter descrição em `motivos_quarentena`.

## Resultado

Evidências coletadas em 01/12/2026.

**Reconciliação** (chaves distintas na Bronze = Silver + quarentena). Todas as tabelas fecham:

| Tabela | Chaves na Bronze | Silver | Quarentena |
|---|---|---|---|
| `categorias` | 10 | 10 | 0 |
| `produtos` | 150 | 138 | 12 |
| `clientes` | 540 | 496 | 44 |
| `enderecos` | 650 | 550 | 100 |
| `pedidos` | 2300 | 1792 | 508 |
| `itens_pedido` | 4040 | 2711 | 1329 |
| `pagamentos` | 2300 | 1649 | 651 |
| `entregas` | 1751 | 1265 | 486 |

**Quarentena por motivo:**

| Tabela | `referencia_orfa` | `referencia_rejeitada` | `cpf_invalido` | `cliente_duplicado` | `data_impossivel` | `valor_negativo` |
|---|---|---|---|---|---|---|
| `clientes` | | | 12 | 17 | 15 | |
| `enderecos` | 52 | 48 | | | | |
| `produtos` | 4 | | | | | 8 |
| `pedidos` | 83 | 324 | | | 101 | |
| `itens_pedido` | 153 | 1006 | | | | 170 |
| `pagamentos` | 92 | 467 | | | | 92 |
| `entregas` | 67 | 346 | | | 73 | |

**Peso da cascata** (fração da tabela rejeitada): pedidos 22%, itens_pedido 33%, pagamentos 28%, entregas 28%. Esse é o custo aceito na decisão da quarentena em cascata: parte dos movimentos fica fora das análises.

**Conferência da sujeira injetada.** Os registros rejeitados por regra intrínseca somados aos órfãos batem com o que o gerador injetou em um seed e dois incrementais (8% das linhas inseridas por execução):

- clientes: 40 + 2 + 2 = 44.
- pedidos: 160 + 12 + 12 = 184, igual a 101 (`data_impossivel`) + 83 (`referencia_orfa`).
- As datas impossíveis de pedidos ficam entre 61 e 1.087 dias no futuro, e os 83 pedidos órfãos apontam para ids a partir de 900.000.000, a faixa usada pelo gerador.

Nota de conferência: a expectativa inicial era de 42 clientes rejeitados. A diferença se explica por haver dois incrementais do gerador, e não um; não houve falha no pipeline.

**Padronização.** A Bronze tinha 264 CPFs com pontuação e 29 UFs em minúsculas. Na Silver:

- 0 CPFs fora de `^[0-9]{11}$`;
- 0 UFs fora do padrão;
- 0 CEPs fora de 8 dígitos;
- 0 e-mails com maiúsculas;
- 0 ids duplicados.

**Integridade referencial.** 0 pedidos sem cliente e 0 itens sem pedido na Silver.

**Soft delete preservado.** A Silver tem 58 entregas e 4 produtos com `deleted_at` preenchido.

**Reexecução idempotente.** O histórico Delta de `ecommerce.silver.pedidos` (`describe history`) registra:

| Versão | Operação | Efeito |
|---|---|---|
| 0 | `CREATE TABLE AS SELECT` | Tabela vazia |
| 1 | `MERGE` | 1.792 inserções |
| 2 | `MERGE` | 0 inserções, 0 atualizações e 0 exclusões |
| 3 | `MERGE` | 0 inserções, 0 atualizações e 0 exclusões |

Conclusão: a Silver tem tipos do contrato, formatos padronizados, uma versão por chave e integridade entre pais e filhos. Cada chave da Bronze está na Silver ou na quarentena, e reexecutar o notebook sem dados novos não altera as tabelas.

## Referências

- Databricks, comando MERGE INTO: https://docs.databricks.com/aws/en/sql/language-manual/delta-merge-into
- Databricks, upsert em tabelas Delta com MERGE: https://docs.databricks.com/aws/en/delta/merge
- Databricks, função `convert_timezone`: https://docs.databricks.com/aws/en/sql/language-manual/functions/convert_timezone
- Databricks, função `aggregate`: https://docs.databricks.com/aws/en/sql/language-manual/functions/aggregate
