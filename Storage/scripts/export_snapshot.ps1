param(
  [string]$DatabaseName = "jobgraph_kg",
  [string]$DatabaseUser = "jobgraph",
  [string]$ContainerName = "jobgraph-postgres"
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
$snapshotPath = Join-Path $storageRoot "snapshot"
$dumpPath = Join-Path $snapshotPath "database.dump"
$dataZipPath = Join-Path $snapshotPath "Data.zip"
$readmePath = Join-Path $snapshotPath "README.txt"
$dataPath = Join-Path $repoRoot "Data"
$containerDumpPath = "/tmp/jobgraph_database.dump"

New-Item -ItemType Directory -Force -Path $snapshotPath | Out-Null

Invoke-Docker exec $ContainerName pg_dump `
  --format=custom `
  --no-owner `
  --no-acl `
  --username=$DatabaseUser `
  --dbname=$DatabaseName `
  --file=$containerDumpPath

Invoke-Docker cp "${ContainerName}:$containerDumpPath" $dumpPath
Invoke-Docker exec $ContainerName rm -f $containerDumpPath | Out-Null

if (Test-Path $dataZipPath) {
  Remove-Item -LiteralPath $dataZipPath -Force
}

if (Test-Path $dataPath) {
  Compress-Archive -Path $dataPath -DestinationPath $dataZipPath -Force
}

$dumpHash = (Get-FileHash -LiteralPath $dumpPath -Algorithm SHA256).Hash
$dataHash = ""
if (Test-Path $dataZipPath) {
  $dataHash = (Get-FileHash -LiteralPath $dataZipPath -Algorithm SHA256).Hash
}

@"
jobgraph-kg storage snapshot

Database dump: database.dump
Data artifacts: Data.zip
Database dump SHA256: $dumpHash
Data.zip SHA256: $dataHash

Restore example:
  .\scripts\import_snapshot.ps1 -ResetDatabase
"@ | Set-Content -LiteralPath $readmePath -Encoding UTF8

Write-Host "Snapshot exported to $snapshotPath"
Write-Host "Database dump SHA256: $dumpHash"
if ($dataHash) {
  Write-Host "Data.zip SHA256: $dataHash"
}
