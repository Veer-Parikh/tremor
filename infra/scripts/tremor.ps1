<#
.SYNOPSIS
  Windows twin of the Makefile (for hosts without `make`). Same target names.

.EXAMPLE
  .\infra\scripts\tremor.ps1 help
  .\infra\scripts\tremor.ps1 test
  .\infra\scripts\tremor.ps1 docker-data
#>
param([Parameter(Position = 0)][string]$Target = "help")

$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path "$PSScriptRoot\..\..")

$envFile = if (Test-Path ".env") { @("--env-file", ".env") } else { @() }
$compose = @("compose", "-f", "infra/docker/compose.yaml") + $envFile

function Invoke-Checked([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "$exe $($argv -join ' ') failed with exit code $LASTEXITCODE" }
}

$targets = [ordered]@{
    "install"      = { Invoke-Checked python @("-m", "pip", "install", "-e", ".[ingest,ml,app,dev]"); Invoke-Checked pre-commit @("install") }
    "data"         = { Invoke-Checked python @("-m", "tremor.cli", "data") }
    "backfill"     = {
        Invoke-Checked python @("-m", "tremor.cli", "ingest", "master")
        Invoke-Checked python @("-m", "tremor.cli", "master", "map")
        Invoke-Checked python @("-m", "tremor.cli", "ingest", "announcements", "--mode", "backfill")
        Invoke-Checked python @("-m", "tremor.cli", "ingest", "prices", "--mode", "backfill")
        Invoke-Checked python @("-m", "tremor.cli", "dq", "report")
    }
    "dq"           = { Invoke-Checked python @("-m", "tremor.cli", "dq", "report") }
    "train"        = { Invoke-Checked tremor @("train") }
    "eval"         = { Invoke-Checked tremor @("eval") }
    "app"          = { Invoke-Checked streamlit @("run", "app/streamlit_app.py") }
    "schedule"     = { Invoke-Checked python @("-m", "tremor.ingest.schedule") }
    "test"         = { Invoke-Checked pytest @("--cov", "--cov-report=term-missing") }
    "test-fast"    = { Invoke-Checked pytest @("-m", "not slow and not integration and not network", "-q") }
    "test-leakage" = { Invoke-Checked pytest @("-m", "leakage", "-v") }
    "lint"         = { Invoke-Checked ruff @("check", "src", "tests", "app") }
    "format"       = { Invoke-Checked ruff @("format", "src", "tests", "app"); Invoke-Checked ruff @("check", "--fix", "src", "tests", "app") }
    "typecheck"    = { Invoke-Checked mypy @("src") }
    "check"        = { & $targets["lint"]; & $targets["typecheck"]; & $targets["test"] }
    "docker-build" = { Invoke-Checked docker ($compose + @("--profile", "pipeline", "--profile", "dev", "build")) }
    "docker-data"  = { Invoke-Checked docker ($compose + @("run", "--rm", "pipeline", "data")) }
    "docker-train" = { Invoke-Checked docker ($compose + @("run", "--rm", "pipeline", "train")) }
    "docker-eval"  = { Invoke-Checked docker ($compose + @("run", "--rm", "pipeline", "eval")) }
    "docker-app"   = { Invoke-Checked docker ($compose + @("up", "app")) }
    "docker-test"  = { Invoke-Checked docker ($compose + @("run", "--rm", "dev", "make", "check")) }
    "docker-shell" = { Invoke-Checked docker ($compose + @("run", "--rm", "dev", "bash")) }
    "docker-down"  = { Invoke-Checked docker ($compose + @("down")) }
}

if ($Target -eq "help" -or -not $targets.Contains($Target)) {
    if ($Target -ne "help") { Write-Host "Unknown target '$Target'." -ForegroundColor Yellow }
    Write-Host "Targets:"; $targets.Keys | ForEach-Object { Write-Host "  $_" }
    exit 0
}
& $targets[$Target]
