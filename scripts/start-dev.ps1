param(
  [int]$FrontendPort = 5173,
  [int]$BackendPort = 5172
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")

$backendCommand = "Set-Location '$RepoRoot'; .\scripts\start-backend.ps1 -Port $BackendPort"
$frontendCommand = "Set-Location '$RepoRoot'; .\scripts\start-frontend.ps1 -Port $FrontendPort -BackendPort $BackendPort"

$backendProcess = Start-Process powershell -ArgumentList @("-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $backendCommand) -PassThru
$frontendProcess = Start-Process powershell -ArgumentList @("-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $frontendCommand) -PassThru
Start-Sleep -Milliseconds 500

if ($backendProcess.HasExited) {
  throw "Backend process exited immediately (exit code $($backendProcess.ExitCode))."
}
if ($frontendProcess.HasExited) {
  throw "Frontend process exited immediately (exit code $($frontendProcess.ExitCode))."
}

Write-Host "Started dev services:"
Write-Host "  Backend:  http://localhost:$BackendPort/api/v1/health"
Write-Host "  API docs: http://localhost:$BackendPort/docs"
Write-Host "  Frontend: http://localhost:$FrontendPort/login"
Write-Host "  Process IDs: backend=$($backendProcess.Id), frontend=$($frontendProcess.Id)"
