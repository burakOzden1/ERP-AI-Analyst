<#
.SYNOPSIS
    Runs a DAX query against the model open in Power BI Desktop and prints the rows as JSON.

.DESCRIPTION
    Power BI Desktop hosts the model in a local Analysis Services engine (msmdsrv) on a
    random port. This script uses the ADOMD.NET client that ships with Desktop, so nothing
    extra has to be installed. Read-only: it only runs EVALUATE queries.

.EXAMPLE
    .\scripts\query_pbi.ps1 -Port 58220 -QueryFile query.dax
#>
param(
    [Parameter(Mandatory = $true)][int]$Port,
    [Parameter(Mandatory = $true)][string]$QueryFile
)
$ErrorActionPreference = 'Stop'
# UTF-8 for both the JSON result and error messages (callers decode UTF-8).
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$desktop = Get-Process -Name PBIDesktop -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $desktop) { throw 'Power BI Desktop is not running. Open powerbi\ERPAnalyst.pbip first.' }
$bin = Split-Path -Parent $desktop.Path

# LoadFrom instead of Add-Type: cloud sign-in dependencies are then only loaded if needed.
[void][System.Reflection.Assembly]::LoadFrom((Join-Path $bin 'Microsoft.PowerBI.AdomdClient.dll'))

$query = [System.IO.File]::ReadAllText((Resolve-Path $QueryFile), [System.Text.Encoding]::UTF8)
if ($query -notmatch '^\s*(DEFINE|EVALUATE)') { throw 'Only DAX EVALUATE queries are allowed.' }

$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$Port"
$rows = New-Object System.Collections.ArrayList
try {
    $conn.Open()
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = $query
    $reader = $cmd.ExecuteReader()
    while ($reader.Read()) {
        $row = [ordered]@{}
        for ($i = 0; $i -lt $reader.FieldCount; $i++) {
            $value = $reader.GetValue($i)
            if ($value -is [System.DBNull]) { $value = $null }
            elseif ($value -is [datetime]) { $value = $value.ToString('yyyy-MM-dd') }
            $row[$reader.GetName($i)] = $value
        }
        [void]$rows.Add([pscustomobject]$row)
    }
    $reader.Close()
}
catch {
    # Engine errors go to stdout as JSON so the caller gets them intact (stderr is code-page encoded).
    $err = $_.Exception
    while ($err.InnerException) { $err = $err.InnerException }
    ConvertTo-Json -InputObject @{ error = $err.Message } -Compress
    exit 1
}
finally {
    $conn.Close()
}

ConvertTo-Json -InputObject @($rows) -Depth 3 -Compress
