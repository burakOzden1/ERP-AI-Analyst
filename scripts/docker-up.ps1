<#
.SYNOPSIS
    Start the whole project in Docker: SQL Server, the analyst service and n8n.

.DESCRIPTION
    Creates .env from .env.example if it is missing and fills MSSQL_SA_PASSWORD with a random password.
    Then builds and starts the containers and waits until the analyst service answers.
    The first start downloads the images and loads the demo data; later starts take seconds.

.EXAMPLE
    .\scripts\docker-up.ps1
#>
[CmdletBinding()]
param(
    [int]$TimeoutMinutes = 30
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Write-Step([string]$Message) { Write-Host "`n==> $Message" -ForegroundColor Cyan }

# Docker writes progress to stderr. Windows PowerShell 5.1 turns that into errors when output is redirected,
# so native commands run with "Continue" and are judged by their exit code only.
function Invoke-Docker {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & docker @args 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $previous }
}

function Get-DotEnvValue([string]$Text, [string]$Name) {
    if ($Text -match "(?m)^\s*$Name\s*=\s*(\S*)\s*$") { return $Matches[1] }
    return ""
}

# 0. Docker
Write-Step "Checking Docker"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker is not installed. Install Docker Desktop first." }
Invoke-Docker info --format "{{.ServerVersion}}" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker is not running. Start Docker Desktop, wait until it says 'Engine running', then try again." }

# 1. .env with a SQL Server password
$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) {
    Copy-Item ".env.example" $envFile
    Write-Host "Created .env from .env.example."
}
$text = [IO.File]::ReadAllText($envFile)
if (-not (Get-DotEnvValue $text "MSSQL_SA_PASSWORD")) {
    $chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789".ToCharArray()
    $bytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $password = "Aa1" + (($bytes | ForEach-Object { $chars[$_ % $chars.Length] }) -join "")
    if ($text -match "(?m)^\s*MSSQL_SA_PASSWORD\s*=.*$") {
        $text = [regex]::Replace($text, "(?m)^\s*MSSQL_SA_PASSWORD\s*=.*$", "MSSQL_SA_PASSWORD=$password")
    } else {
        $text = $text.TrimEnd() + "`nMSSQL_SA_PASSWORD=$password`n"
    }
    [IO.File]::WriteAllText($envFile, $text, (New-Object Text.UTF8Encoding $false))
    Write-Host "Generated a SQL Server password and saved it in .env (MSSQL_SA_PASSWORD)."
}
if (-not (Get-DotEnvValue $text "ANTHROPIC_API_KEY")) {
    Write-Host "No ANTHROPIC_API_KEY in .env: the weekly report will use the figures-only text." -ForegroundColor Yellow
}
# A variable set in this shell wins over .env, as in docker compose.
function Get-Port([string]$Name, [string]$Default) {
    $value = [Environment]::GetEnvironmentVariable($Name)
    if (-not $value) { $value = Get-DotEnvValue $text $Name }
    if (-not $value) { $value = $Default }
    return $value
}
$dbPort = Get-Port "DB_HOST_PORT" "1433"
$apiPort = Get-Port "API_HOST_PORT" "8000"
$n8nPort = Get-Port "N8N_HOST_PORT" "5678"

# 2. Build and start
Write-Step "docker compose up -d --build"
Invoke-Docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw "docker compose up failed (exit code $LASTEXITCODE)." }

# 3. Wait for the analyst service (the first start loads the demo data)
Write-Step "Waiting for the analyst service (first start: loading the demo data; follow it with 'docker compose logs -f app')"
$deadline = (Get-Date).AddMinutes($TimeoutMinutes)
do {
    Start-Sleep -Seconds 10
    $status = (Invoke-Docker compose ps app --format "{{.Health}}") -join ""
    Write-Host -NoNewline "."
    if ((Get-Date) -gt $deadline) {
        Write-Host ""
        Invoke-Docker compose logs --tail 30 app
        throw "The analyst service was not ready after $TimeoutMinutes minutes. See the log above."
    }
} until ($status -eq "healthy")
Write-Host ""

$server = if ($dbPort -eq "1433") { "localhost" } else { "localhost,$dbPort" }
Write-Host "`nReady." -ForegroundColor Green
Write-Host "  Analyst service : http://127.0.0.1:$apiPort  (API docs: /docs)"
Write-Host "  n8n             : http://localhost:$n8nPort  (workflows are imported; connect Gmail, see n8n/README.md)"
Write-Host "  SQL Server      : $server, database ERPAnalyst, user sa, password = MSSQL_SA_PASSWORD in .env"
Write-Host "  Stop            : docker compose stop      Start again: docker compose start"
