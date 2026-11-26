# One-time local setup on Windows. Requires Python 3.11 (py launcher or python on PATH).
$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path "$PSScriptRoot\..\..")

$py = if (Get-Command py -ErrorAction SilentlyContinue) { @("py", "-3.11") } else { @("python") }
& $py[0] $py[1..($py.Length)] -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }

& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[ingest,ml,app,dev]"
if ($LASTEXITCODE -ne 0) { throw "dependency install failed" }

if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (Test-Path .git) { & .\.venv\Scripts\pre-commit.exe install } else { Write-Host "No git repo yet: run 'git init' then 'pre-commit install'" }

& .\.venv\Scripts\pytest.exe -m "not slow and not integration and not network" -q
Write-Host "Bootstrap complete. Activate with: .\.venv\Scripts\Activate.ps1"
