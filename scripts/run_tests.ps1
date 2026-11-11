<#
.SYNOPSIS
    Lance les tests du module ecosymbio_ai sur une base neuve (ecosymbio_test).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\run_tests.ps1
#>
[CmdletBinding()]
param(
    [string]$OdooHome = 'C:\Program Files\Odoo 17.0.20260930',
    [string]$PgBin = 'C:\Program Files\PostgreSQL\18\bin',
    [string]$Module = 'ecosymbio_ai',
    [string]$TestDb = 'ecosymbio_test'
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Py = Join-Path $Root '.venv\Scripts\python.exe'
$OdooBin = Join-Path $OdooHome 'server\odoo-bin'
$Conf = Join-Path $Root 'conf\odoo.conf'
$Psql = Join-Path $PgBin 'psql.exe'
$Log = Join-Path $Root 'logs\tests.log'

if (-not (Test-Path $Py) -or -not (Test-Path $Conf)) { throw 'Lancez d abord scripts\setup_dev.ps1' }
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'logs') | Out-Null

function Get-ConfValue([string]$Key) {
    $line = Get-Content $Conf | Where-Object { $_ -match "^\s*$Key\s*=" } | Select-Object -First 1
    return ($line -replace "^\s*$Key\s*=\s*", '').Trim()
}

# Base de test neuve a chaque execution
$env:PGPASSWORD = Get-ConfValue 'db_password'
try {
    & $Psql -h (Get-ConfValue 'db_host') -p (Get-ConfValue 'db_port') -U (Get-ConfValue 'db_user') -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $TestDb"
    if ($LASTEXITCODE -ne 0) { throw "Impossible de supprimer la base $TestDb" }
} finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}

Write-Host "Tests de $Module sur $TestDb (journal : $Log)"
& $Py $OdooBin -c $Conf -d $TestDb --db-filter "^${TestDb}$" -i $Module --test-enable --test-tags "/$Module" --stop-after-init --log-level=test --logfile $Log
$code = $LASTEXITCODE

Write-Host ''
Select-String -Path $Log -Pattern ' (ERROR|CRITICAL) |odoo\.tests\.result' | Select-Object -Last 20 | ForEach-Object { $_.Line }
if ($code -eq 0) {
    Write-Host 'Tests OK' -ForegroundColor Green
} else {
    Write-Host "Tests en echec (code $code). Voir $Log" -ForegroundColor Red
    exit $code
}
