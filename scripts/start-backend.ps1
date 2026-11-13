param(
  [int]$Port = 5172,
  [switch]$NoReload
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

Set-Location $BackendDir

function Resolve-PythonCommand {
  $candidates = @(
    @{ Command = "py"; Args = @("-3") },
    @{ Command = "python"; Args = @() },
    @{ Command = "python3"; Args = @() }
  )

  foreach ($candidate in $candidates) {
    $command = Get-Command $candidate.Command -ErrorAction SilentlyContinue
    if (-not $command) {
      continue
    }

    try {
      $versionArgs = @($candidate.Args) + @("--version")
      & $command.Source @versionArgs | Out-Null
      if ($LASTEXITCODE -eq 0) {
        return @{
          Path = $command.Source
          Args = $candidate.Args
        }
      }
    } catch {
      continue
    }
  }

  return $null
}

if (-not (Test-Path $VenvPython)) {
  $python = Resolve-PythonCommand
  if (-not $python) {
    Write-Error "Python 3.10+ was not found. Install Python from python.org, then rerun this script."
  }

  Write-Host "Creating backend virtual environment..."
  & $python.Path @($python.Args) -m venv .venv
}

Write-Host "Installing backend dependencies..."
& $VenvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
  throw "Backend dependency installation failed (exit code $LASTEXITCODE)."
}

$env:PYTHONPATH = $BackendDir
$argsList = @("app.main:app", "--host", "0.0.0.0", "--port", "$Port")
if (-not $NoReload) {
  $argsList += "--reload"
}

Write-Host "Starting backend on http://localhost:$Port"
& $VenvPython -m uvicorn @argsList
if ($LASTEXITCODE -ne 0) {
  throw "Backend server stopped with exit code $LASTEXITCODE."
}
