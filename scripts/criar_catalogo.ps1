# Cria o catálogo ecommerce e os schemas do medalhão no Unity Catalog.
#
# Idempotente: o que já existe é mantido, então o script pode ser executado
# novamente sem erro. Usa a Databricks CLI com o profile ecommerce.
#
# O catálogo é criado com SQL (CREATE CATALOG) num SQL warehouse serverless:
# o metastore do workspace não tem storage root, e só o SQL em compute
# serverless cria o catálogo no Default Storage sem informar um local. O
# comando `databricks catalogs create` falha nesse cenário. Os schemas herdam
# o storage do catálogo e são criados com `databricks schemas create`.
#
# Uso:
#   powershell -ExecutionPolicy Bypass -File scripts\criar_catalogo.ps1

$DatabricksProfile = "ecommerce"
$CatalogName = "ecommerce"
$CatalogComment = "Lakehouse da Galahu Store, e-commerce de peças de computador. Camadas bronze, silver e gold."
$Schemas = [ordered]@{
    bronze = "Cópia das tabelas de origem do Supabase, ingeridas por JDBC de forma incremental (watermark em updated_at), com metadados de ingestão."
    silver = "Dados tipados, limpos e deduplicados, atualizados por MERGE. Registros que violam as regras de validação vão para tabelas de quarentena."
    gold   = "Modelo estrela e tabelas agregadas que respondem às perguntas de negócio, consumidas pelo AI/BI Dashboard e pelo Genie."
}

function Invoke-Databricks {
    param([string[]]$Arguments)
    $output = & databricks @Arguments --profile $DatabricksProfile -o json
    if ($LASTEXITCODE -ne 0) {
        throw "Falha em: databricks $($Arguments -join ' ')"
    }
    return $output
}

function Invoke-Sql {
    param([string]$Statement)
    $warehouses = (Invoke-Databricks @("warehouses", "list")) | Out-String | ConvertFrom-Json
    $warehouse = @($warehouses | Where-Object { $_.enable_serverless_compute })[0]
    if (-not $warehouse) {
        throw "Nenhum SQL warehouse serverless encontrado."
    }
    $body = @{ warehouse_id = $warehouse.id; statement = $Statement; wait_timeout = "50s" } | ConvertTo-Json
    $bodyFile = [IO.Path]::GetTempFileName()
    try {
        # UTF-8 sem BOM, para os acentos do comentário chegarem intactos.
        [IO.File]::WriteAllText($bodyFile, $body, (New-Object Text.UTF8Encoding $false))
        $response = (Invoke-Databricks @("api", "post", "/api/2.0/sql/statements", "--json", "@$bodyFile")) | Out-String | ConvertFrom-Json
    } finally {
        Remove-Item $bodyFile
    }
    # Warehouse parado pode levar mais que o wait_timeout para ligar.
    while ($response.status.state -in @("PENDING", "RUNNING")) {
        Start-Sleep -Seconds 5
        $response = (Invoke-Databricks @("api", "get", "/api/2.0/sql/statements/$($response.statement_id)")) | Out-String | ConvertFrom-Json
    }
    if ($response.status.state -ne "SUCCEEDED") {
        throw "SQL falhou ($($response.status.state)): $($response.status.error.message)"
    }
}

$catalogs = (Invoke-Databricks @("catalogs", "list")) | Out-String | ConvertFrom-Json
if ($catalogs.name -contains $CatalogName) {
    Write-Host "Catálogo $CatalogName já existe."
} else {
    # Aspas simples são duplicadas para não quebrar o literal SQL.
    $commentLiteral = $CatalogComment.Replace("'", "''")
    Invoke-Sql "CREATE CATALOG IF NOT EXISTS $CatalogName COMMENT '$commentLiteral'"
    Write-Host "Catálogo $CatalogName criado."
}

$existing = (Invoke-Databricks @("schemas", "list", $CatalogName)) | Out-String | ConvertFrom-Json
foreach ($schema in $Schemas.Keys) {
    if ($existing.name -contains $schema) {
        Write-Host "Schema $CatalogName.$schema já existe."
    } else {
        Invoke-Databricks @("schemas", "create", $schema, $CatalogName, "--comment", $Schemas[$schema]) | Out-Null
        Write-Host "Schema $CatalogName.$schema criado."
    }
}

Write-Host ""
Write-Host "Schemas em ${CatalogName}:"
& databricks schemas list $CatalogName --profile $DatabricksProfile
