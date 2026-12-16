<#
.SYNOPSIS
    Rebuild the whole project on a fresh PC: dependencies, database, schemas, synthetic data, ETL, forecast, anomalies.

.DESCRIPTION
    Steps: uv sync -> create database -> run sql/*.sql in order -> generate synthetic data -> ETL -> forecast -> anomalies.
    Steps whose files do not exist yet are skipped, so the script works at every project stage.
    Data is never copied between PCs; it is regenerated deterministically (fixed seed).

.EXAMPLE
    .\scripts\bootstrap.ps1
    .\scripts\bootstrap.ps1 -SkipData
#>
[CmdletBinding()]
param(
    [switch]$SkipData,   # only dependencies + schemas
    [int]$Seed = 42
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Write-Step([string]$Message) { Write-Host "`n==> $Message" -ForegroundColor Cyan }

function Invoke-Checked([scriptblock]$Command, [string]$What) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

function Read-DotEnv([string]$Path) {
    $values = @{}
    foreach ($line in Get-Content $Path) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') { $values[$Matches[1]] = $Matches[2] }
    }
    return $values
}

# 0. Prerequisites
Write-Step "Checking prerequisites"
foreach ($tool in @("uv", "sqlcmd")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "'$tool' is not on PATH. Install it first." }
}
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example (add ANTHROPIC_API_KEY yourself before stage A4)." -ForegroundColor Yellow
}
$envValues = Read-DotEnv ".env"
$server = $envValues["DB_SERVER"]
$database = $envValues["DB_NAME"]

# 1. Python dependencies
Write-Step "uv sync"
Invoke-Checked { uv sync } "uv sync"

# 2. Database
Write-Step "Connection check / create database '$database' on '$server'"
Invoke-Checked { uv run python -m analyst.check_db --create } "check_db"

# 3. SQL schemas (01_, 02_, 03_ ... in name order)
$sqlFiles = Get-ChildItem "sql" -Filter "*.sql" -ErrorAction SilentlyContinue | Sort-Object Name
if (-not $sqlFiles) {
    Write-Host "No SQL files yet - skipped."
} else {
    [string[]]$auth = @("-E")
    if ($envValues["DB_TRUSTED_CONNECTION"] -eq "no") {
        $auth = @("-U", $envValues["DB_USER"], "-P", $envValues["DB_PASSWORD"])
    }
    foreach ($file in $sqlFiles) {
        Write-Step "sqlcmd $($file.Name)"
        [string[]]$sqlArgs = @("-S", $server, "-d", $database) + $auth + @("-C", "-b", "-I", "-i", $file.FullName)
        Invoke-Checked { & sqlcmd $sqlArgs } $file.Name
    }
}

# 4. Synthetic data + ETL + ML
if ($SkipData) {
    Write-Host "`n-SkipData given: data generation, ETL and ML skipped."
} else {
    $pipeline = @(
        @{ Module = "analyst.generate_data"; File = "src/analyst/generate_data.py"; Args = @("--seed", $Seed) },
        @{ Module = "analyst.etl";           File = "src/analyst/etl.py";           Args = @() },
        @{ Module = "analyst.forecast";      File = "src/analyst/forecast.py";      Args = @() },
        @{ Module = "analyst.anomalies";     File = "src/analyst/anomalies.py";     Args = @() }
    )
    foreach ($step in $pipeline) {
        if (Test-Path $step.File) {
            Write-Step "uv run python -m $($step.Module)"
            $stepArgs = $step.Args
            Invoke-Checked { uv run python -m $step.Module @stepArgs } $step.Module
        } else {
            Write-Host "$($step.File) not created yet - skipped."
        }
    }
}

Write-Host "`nBootstrap finished." -ForegroundColor Green
