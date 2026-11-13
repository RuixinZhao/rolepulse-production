param(
  [int]$Port = 5173,
  [int]$BackendPort = 5172
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$FrontendDir = Join-Path $RepoRoot "frontend"

Set-Location $FrontendDir

Write-Host "Installing frontend dependencies..."
$previousCi = $env:CI
$env:CI = "true"
corepack pnpm install --frozen-lockfile --config.confirmModulesPurge=false
$installExitCode = $LASTEXITCODE
if ($null -eq $previousCi) {
  Remove-Item Env:CI -ErrorAction SilentlyContinue
} else {
  $env:CI = $previousCi
}
if ($installExitCode -ne 0) {
  throw "Frontend dependency installation failed (exit code $installExitCode)."
}

$env:VITE_BACKEND_PORT = "$BackendPort"
Write-Host "Starting frontend on http://localhost:$Port"
corepack pnpm start -- --port $Port
if ($LASTEXITCODE -ne 0) {
  throw "Frontend server stopped with exit code $LASTEXITCODE."
}
