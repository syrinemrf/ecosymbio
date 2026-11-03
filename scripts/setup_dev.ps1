<#
.SYNOPSIS
    Prepare l'environnement de developpement EcoSymbio AI (Odoo 17 + PyCharm).

.DESCRIPTION
    1. Cree .venv a partir du Python integre a Odoo (meme version que le service Odoo).
    2. Installe les outils de dev (watchdog pour l'auto-reload, ruff pour le lint).
    3. Cree le role PostgreSQL "ecosymbio" (mot de passe genere) et genere conf\odoo.conf.
    4. Initialise la base ecosymbio_dev avec le module ecosymbio_ai (test de bout en bout).

    Le script est rejouable : les etapes deja faites sont ignorees.
    Il ne modifie ni le service Odoo existant (port 8069) ni ses bases de donnees.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\setup_dev.ps1
#>
[CmdletBinding()]
param(
    [string]$OdooHome = 'C:\Program Files\Odoo 17.0.20260930',
    [string]$PgBin = 'C:\Program Files\PostgreSQL\18\bin',
    [string]$PgSuperUser = 'postgres',
    [string]$DbUser = 'ecosymbio',
    [string]$DbName = 'ecosymbio_dev',
    [int]$HttpPort = 8070,
    [switch]$SkipDb,
    [switch]$SkipInit
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$Text) {
    Write-Host ''
    Write-Host "==> $Text" -ForegroundColor Cyan
}

function New-Secret([int]$Length = 24) {
    $chars = 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'.ToCharArray()
    $bytes = New-Object byte[] $Length
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    return -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
}

function Read-PlainPassword([string]$Prompt) {
    $secure = Read-Host -Prompt $Prompt -AsSecureString
    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

$OdooBin = Join-Path $OdooHome 'server\odoo-bin'
$BasePython = Join-Path $OdooHome 'python\python.exe'
$VenvDir = Join-Path $Root '.venv'
$VenvPython = Join-Path $VenvDir 'Scripts\python.exe'
$ConfPath = Join-Path $Root 'conf\odoo.conf'
$InitLog = Join-Path $Root 'logs\init.log'

foreach ($path in @($OdooBin, $BasePython)) {
    if (-not (Test-Path $path)) { throw "Introuvable : $path (verifiez le parametre -OdooHome)" }
}
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'logs') | Out-Null

# ---- 1. Environnement virtuel -------------------------------------------------
if (Test-Path $VenvPython) {
    Write-Step '.venv deja present : conserve'
} else {
    Write-Step 'Creation de .venv a partir du Python integre a Odoo'
    & $BasePython -m venv $VenvDir --system-site-packages
    if ($LASTEXITCODE -ne 0) { throw 'Echec de la creation du venv' }
}

# ---- 2. Outils de developpement ----------------------------------------------
Write-Step 'Installation des outils de developpement (watchdog, ruff)'
& $VenvPython -m pip install --disable-pip-version-check -r (Join-Path $Root 'requirements-dev.txt')
if ($LASTEXITCODE -ne 0) { throw 'Echec de pip install' }

& $VenvPython -c "import psycopg2, lxml, werkzeug, PIL; print('Dependances Odoo visibles depuis .venv')"
if ($LASTEXITCODE -ne 0) { throw 'Les dependances d Odoo ne sont pas visibles depuis .venv' }

# ---- 3. Configuration et role PostgreSQL --------------------------------------
if (Test-Path $ConfPath) {
    Write-Step 'conf\odoo.conf existe deja : conserve'
    $line = Get-Content $ConfPath | Where-Object { $_ -match '^\s*db_password\s*=' } | Select-Object -First 1
    $DbPassword = ($line -replace '^\s*db_password\s*=\s*', '').Trim()
} else {
    Write-Step 'Generation de conf\odoo.conf'
    $DbPassword = New-Secret 24
    $AdminPasswd = New-Secret 24
    $DataDir = Join-Path $env:LOCALAPPDATA 'EcoSymbio\data'
    New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
    $AddonsPath = (Join-Path $Root 'addons') + ',' + (Join-Path $OdooHome 'server\odoo\addons')

    $conf = Get-Content (Join-Path $Root 'conf\odoo.conf.template') -Raw
    $conf = $conf.Replace('__ADMIN_PASSWD__', $AdminPasswd)
    $conf = $conf.Replace('__DB_USER__', $DbUser)
    $conf = $conf.Replace('__DB_PASSWORD__', $DbPassword)
    $conf = $conf.Replace('__DB_NAME__', $DbName)
    $conf = $conf.Replace('__HTTP_PORT__', [string]$HttpPort)
    $conf = $conf.Replace('__ADDONS_PATH__', $AddonsPath)
    $conf = $conf.Replace('__DATA_DIR__', $DataDir)
    $conf = $conf.Replace('__BIN_PATH__', (Join-Path $OdooHome 'thirdparty'))
    # UTF-8 sans BOM : Odoo refuse un fichier de configuration avec BOM
    [System.IO.File]::WriteAllText($ConfPath, $conf, (New-Object System.Text.UTF8Encoding($false)))
}

if ($SkipDb) {
    Write-Step 'Creation du role PostgreSQL ignoree (-SkipDb)'
} else {
    Write-Step "Role PostgreSQL '$DbUser'"
    $Psql = Join-Path $PgBin 'psql.exe'
    if (-not (Test-Path $Psql)) { throw "psql introuvable : $Psql (verifiez le parametre -PgBin)" }
    $SuperPassword = Read-PlainPassword "Mot de passe de l'utilisateur PostgreSQL '$PgSuperUser' (choisi a l'installation de PostgreSQL)"
    $env:PGPASSWORD = $SuperPassword
    try {
        $found = & $Psql -h localhost -p 5432 -U $PgSuperUser -d postgres -v ON_ERROR_STOP=1 -tA -c "SELECT 1 FROM pg_roles WHERE rolname = '$DbUser'"
        if ($LASTEXITCODE -ne 0) { throw 'Connexion a PostgreSQL impossible (mot de passe ou port incorrect ?)' }
        $pwSql = $DbPassword.Replace("'", "''")
        if ("$found".Trim() -eq '1') {
            $sql = "ALTER ROLE $DbUser WITH LOGIN CREATEDB PASSWORD '$pwSql'"
        } else {
            $sql = "CREATE ROLE $DbUser WITH LOGIN CREATEDB PASSWORD '$pwSql'"
        }
        & $Psql -h localhost -p 5432 -U $PgSuperUser -d postgres -v ON_ERROR_STOP=1 -c $sql
        if ($LASTEXITCODE -ne 0) { throw "Echec de la creation du role $DbUser" }
    } finally {
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    }
}

# ---- 4. Premier test de bout en bout ------------------------------------------
if ($SkipInit) {
    Write-Step 'Initialisation de la base ignoree (-SkipInit)'
} else {
    Write-Step "Initialisation de la base $DbName avec ecosymbio_ai (quelques minutes)"
    Write-Host "Suivi en direct : Get-Content '$InitLog' -Wait"
    & $VenvPython $OdooBin -c $ConfPath -d $DbName -i ecosymbio_ai --stop-after-init --logfile $InitLog
    $code = $LASTEXITCODE
    Write-Host ''
    Write-Host "Dernieres lignes du journal ($InitLog) :"
    Get-Content $InitLog -Tail 15
    if ($code -ne 0) { throw "L'initialisation a echoue (code $code). Journal : $InitLog" }
}

# ---- Git ----------------------------------------------------------------------
if (-not (Test-Path (Join-Path $Root '.git'))) {
    if ($Root -like '*OneDrive*') {
        Write-Host ''
        Write-Host 'Git non initialise : le projet est dans OneDrive, ce qui peut corrompre le dossier .git.' -ForegroundColor Yellow
        Write-Host 'Deplacez le projet hors de OneDrive (par exemple C:\dev\ecosymbio) puis relancez ce script.' -ForegroundColor Yellow
    } elseif (Get-Command git -ErrorAction SilentlyContinue) {
        git init -b main | Out-Null
        Write-Host 'Depot Git initialise (branche main).'
    }
}

Write-Host ''
Write-Host 'Termine.' -ForegroundColor Green
Write-Host "  Instance de dev : http://127.0.0.1:$HttpPort"
Write-Host '  (utilisez 127.0.0.1 et non localhost : le service Odoo du port 8069 partage les cookies de localhost)'
Write-Host '  Identifiants d une base neuve : admin / admin'
Write-Host '  Etape suivante : ouvrir ce dossier dans PyCharm.'
