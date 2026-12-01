# 03 · Catálogo e schemas do medalhão

## Contexto

A Etapa 3 (ticket #5) entrega a estrutura de armazenamento do lakehouse no Unity Catalog: o catálogo `ecommerce` e os schemas `bronze`, `silver` e `gold`. Sem esses objetos, os notebooks das camadas não têm onde gravar as tabelas Delta.

Entregas da etapa:

- Script `scripts/criar_catalogo.ps1`, em PowerShell, que cria o catálogo e os três schemas.
- Catálogo `ecommerce` com comentário descritivo.
- Schemas `ecommerce.bronze`, `ecommerce.silver` e `ecommerce.gold`, cada um com comentário que descreve o papel da camada.

O script é idempotente: o que já existe é mantido, e uma nova execução termina sem erro.

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Forma de provisionamento | Script PowerShell versionado em `scripts/` | Comandos avulsos copiados da documentação; notebook SQL | O script documenta e repete o provisionamento com um único comando, usando a Databricks CLI com o profile `ecommerce`, e não depende de abrir o workspace |
| Criação do catálogo | `CREATE CATALOG` em SQL, enviado a um SQL warehouse serverless pela API de SQL statements | `databricks catalogs create` com `--storage-root` | O metastore do workspace não tem storage root. O `catalogs create` sem local falha, e com `--storage-root` exigiria um local de armazenamento próprio e uma credencial externa. Ver "Problemas encontrados" |
| Criação dos schemas | `databricks schemas create` pela CLI | SQL para os schemas também | Os schemas herdam o storage do catálogo, então a CLI funciona sem restrição e mantém o script simples |
| Comentário em cada camada | Catálogo e schemas criados com `COMMENT` | Objetos sem comentário | O comentário aparece no Catalog Explorer e documenta o papel de cada camada no próprio metastore |
| Idempotência | Checagem prévia com `catalogs list` e `schemas list`; criação só do que falta | Criar sempre e ignorar o erro | Evita depender de mensagens de erro e informa na saída o que foi criado e o que já existia |
| Encoding do script | UTF-8 com BOM | UTF-8 sem BOM | O PowerShell 5.1 só interpreta os acentos corretamente se o arquivo tiver BOM |
| Execução de scripts | `powershell -ExecutionPolicy Bypass -File ...` | Alterar a Execution Policy da máquina | O Windows bloqueia scripts `.ps1` por padrão. O `Bypass` vale somente para essa execução e não muda a configuração do sistema |

Comentários definidos no script:

| Objeto | Comentário |
|---|---|
| `ecommerce` | Lakehouse da Galahu Store, e-commerce de peças de computador. Camadas bronze, silver e gold. |
| `ecommerce.bronze` | Cópia das tabelas de origem do Supabase, ingeridas por JDBC de forma incremental (watermark em `updated_at`), com metadados de ingestão. |
| `ecommerce.silver` | Dados tipados, limpos e deduplicados, atualizados por MERGE. Registros que violam as regras de validação vão para tabelas de quarentena. |
| `ecommerce.gold` | Modelo estrela e tabelas agregadas que respondem às perguntas de negócio, consumidas pelo AI/BI Dashboard e pelo Genie. |

## Implementação

### 1. Execução do script

```powershell
powershell -ExecutionPolicy Bypass -File scripts\criar_catalogo.ps1
```

### 2. Funcionamento do script

O script usa duas funções auxiliares:

- `Invoke-Databricks`: chama a CLI com `--profile ecommerce` e `-o json`, e interrompe o script se o código de saída não for zero.
- `Invoke-Sql`: localiza o primeiro SQL warehouse com `enable_serverless_compute` (o Serverless Starter Warehouse do workspace) em `databricks warehouses list` e envia o comando SQL à API de SQL statements.

Fluxo:

1. Lista os catálogos com `databricks catalogs list`. Se `ecommerce` já existe, informa e segue; caso contrário, executa `CREATE CATALOG IF NOT EXISTS ecommerce COMMENT '...'` por `Invoke-Sql`.
2. Lista os schemas do catálogo com `databricks schemas list ecommerce`. Para cada um de `bronze`, `silver` e `gold` que não existe, executa `databricks schemas create <schema> ecommerce --comment ...`.
3. Exibe a lista final de schemas.

O envio do SQL usa a API de SQL statements:

```powershell
databricks api post /api/2.0/sql/statements --json @<arquivo-temporario> --profile ecommerce -o json
```

O corpo da requisição (`warehouse_id`, `statement` e `wait_timeout`) é gravado em arquivo temporário em UTF-8 sem BOM, para que os acentos do comentário cheguem intactos. Como um warehouse parado pode levar mais que o `wait_timeout` (50 s) para ligar, o script consulta o statement a cada 5 s com `databricks api get /api/2.0/sql/statements/<statement-id>` enquanto o estado for `PENDING` ou `RUNNING`, e falha se o estado final não for `SUCCEEDED`.

### 3. Conferência

```powershell
databricks schemas list ecommerce --profile ecommerce
```

## Problemas encontrados

### `catalogs create` falha por falta de storage root

- **Erro:** a primeira versão do script usava `databricks catalogs create ecommerce --comment ...` e falhou com:

  ```text
  Error: Metastore storage root URL does not exist. Default Storage is enabled in your account. You can use the UI to create a new catalog using Default Storage, or please provide a storage location for the catalog.
  ```

- **Causa:** no Databricks Free Edition, o metastore não tem storage root; o workspace usa Default Storage. A API de criação de catálogo não tem campo para Default Storage (o único campo relacionado é `storage_root`), então o comando da CLI não consegue criar o catálogo sem informar um local. Segundo a documentação de Default Storage, em workspaces serverless o SQL `CREATE CATALOG` sem local cria o catálogo no Default Storage.
- **Solução:** criar o catálogo com `CREATE CATALOG` em SQL, executado num SQL warehouse serverless pela API de SQL statements. Os schemas herdam o storage do catálogo e continuam sendo criados pela CLI.

## Resultado

Evidências coletadas em 30/11/2026.

**Schemas** (`databricks schemas list ecommerce --profile ecommerce`):

| Schema | Origem |
|---|---|
| `ecommerce.bronze` | Criado pelo script, com comentário |
| `ecommerce.silver` | Criado pelo script, com comentário |
| `ecommerce.gold` | Criado pelo script, com comentário |
| `ecommerce.default` | Criado automaticamente pelo Unity Catalog |
| `ecommerce.information_schema` | Criado automaticamente pelo Unity Catalog |

**Catálogo:** `ecommerce` é do tipo `MANAGED_CATALOG`, com o comentário "Lakehouse da Galahu Store, e-commerce de peças de computador. Camadas bronze, silver e gold.".

**Idempotência:** uma segunda execução do script terminou sem erro, informando que o catálogo e os três schemas já existiam.

Conclusão: o catálogo e os schemas do medalhão existem no Unity Catalog, o que habilita a criação das tabelas da Bronze.

## Referências

- Databricks, Default Storage: https://docs.databricks.com/aws/en/storage/default-storage
- Databricks, criar catálogos: https://docs.databricks.com/aws/en/catalogs/create-catalog
- Databricks CLI: https://docs.databricks.com/aws/en/dev-tools/cli/
- Databricks, API de execução de SQL statements: https://docs.databricks.com/api/workspace/statementexecution
