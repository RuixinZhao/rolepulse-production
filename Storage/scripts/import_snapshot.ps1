param(
  [string]$DatabaseName = "jobgraph_kg",
  [string]$DatabaseUser = "jobgraph",
  [string]$AdminDatabaseName = "postgres",
  [string]$ContainerName = "jobgraph-postgres",
  [switch]$ResetDatabase
)

$ErrorActionPreference = "Stop"

function Invoke-Docker {
  param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$DockerArgs
  )

  & docker @DockerArgs
  if ($LASTEXITCODE -ne 0) {
    throw "docker $($DockerArgs -join ' ') failed with exit code $LASTEXITCODE"
  }
}

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$storageRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$resolvedSnapshot = Join-Path $storageRoot "snapshot"
$dumpPath = Join-Path $resolvedSnapshot "database.dump"
$dataZipPath = Join-Path $resolvedSnapshot "Data.zip"
$dataPath = Join-Path $repoRoot "Data"
$containerDumpPath = "/tmp/jobgraph_database.dump"

if (-not (Test-Path $dumpPath)) {
  throw "Missing database dump: $dumpPath"
}

if ($ResetDatabase) {
  Invoke-Docker exec $ContainerName psql `
    --username=$DatabaseUser `
    --dbname=$AdminDatabaseName `
    --command="SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$DatabaseName' AND pid <> pg_backend_pid();"

  Invoke-Docker exec $ContainerName psql `
    --username=$DatabaseUser `
    --dbname=$AdminDatabaseName `
    --command="DROP DATABASE IF EXISTS $DatabaseName;"

  Invoke-Docker exec $ContainerName createdb `
    --username=$DatabaseUser `
    $DatabaseName
}

Invoke-Docker cp $dumpPath "${ContainerName}:$containerDumpPath"

Invoke-Docker exec $ContainerName pg_restore `
  --clean `
  --if-exists `
  --no-owner `
  --no-acl `
  --username=$DatabaseUser `
  --dbname=$DatabaseName `
  $containerDumpPath

Invoke-Docker exec $ContainerName rm -f $containerDumpPath | Out-Null

if (Test-Path $dataZipPath) {
  if (Test-Path $dataPath) {
    $backupPath = Join-Path $repoRoot ("Data.backup." + (Get-Date -Format "yyyyMMddHHmmss"))
    Move-Item -LiteralPath $dataPath -Destination $backupPath
  }

  Expand-Archive -LiteralPath $dataZipPath -DestinationPath $repoRoot -Force
  Write-Host "Data artifacts imported from $dataZipPath"
} else {
  Write-Host "Data.zip not found, database dump restored only."
}

Write-Host "Snapshot imported from $resolvedSnapshot"
