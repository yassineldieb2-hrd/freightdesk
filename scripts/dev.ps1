# FreightDesk local helper (Windows PowerShell).
#   .\scripts\dev.ps1 setup     # venv + deps + portable PostgreSQL + databases + seed
#   .\scripts\dev.ps1 db        # start PostgreSQL on port 54329
#   .\scripts\dev.ps1 api       # run the API on http://127.0.0.1:8800 (Swagger: /docs)
#   .\scripts\dev.ps1 seed      # reset + reseed demo data
#   .\scripts\dev.ps1 test      # run the pytest suite (uses freightdesk_test)
#   .\scripts\dev.ps1 tunnel    # public HTTPS URL for n8n Cloud (Cloudflare quick tunnel)
#   .\scripts\dev.ps1 e2e       # live end-to-end test through the n8n workflows
param([Parameter(Mandatory = $true)][ValidateSet("setup", "db", "api", "seed", "test", "tunnel", "e2e")] [string]$Cmd)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$Tools = Join-Path $Root ".tools"
$PgBin = Join-Path $Tools "node_modules\@embedded-postgres\windows-x64\native\bin"
$PgData = Join-Path $Tools "pgdata"
$env:PYTHONIOENCODING = "utf-8"

function Start-Db {
    if (-not (Test-Path (Join-Path $PgData "PG_VERSION"))) {
        & (Join-Path $PgBin "initdb.exe") -U postgres -A trust -E UTF8 -D $PgData | Out-Null
    }
    $status = & (Join-Path $PgBin "pg_ctl.exe") -D $PgData status 2>$null
    if ($LASTEXITCODE -ne 0) {
        & (Join-Path $PgBin "pg_ctl.exe") -D $PgData -o "-p 54329 -c listen_addresses=127.0.0.1" -l (Join-Path $Tools "pg.log") start | Out-Null
    }
    Write-Output "PostgreSQL running on 127.0.0.1:54329"
}

switch ($Cmd) {
    "setup" {
        if (-not (Test-Path $Py)) { py -3 -m venv (Join-Path $Root ".venv") }
        & $Py -m pip install -q -r (Join-Path $Root "requirements.txt")
        if (-not (Test-Path $PgBin)) {
            New-Item -ItemType Directory -Force $Tools | Out-Null
            Set-Content -Encoding utf8 (Join-Path $Tools "package.json") '{"name":"fd-tools","private":true}'
            Push-Location $Tools; npm install --silent "@embedded-postgres/windows-x64"; Pop-Location
        }
        if (-not (Test-Path (Join-Path $Root ".env"))) { Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env") }
        Start-Db
        & $Py (Join-Path $Root "scripts\create_dbs.py")
    }
    "db" { Start-Db }
    "api" { Push-Location (Join-Path $Root "backend"); & $Py -m uvicorn app.main:app --host 127.0.0.1 --port 8800; Pop-Location }
    "seed" { Push-Location (Join-Path $Root "backend"); & $Py -m app.seed; Pop-Location }
    "test" { & $Py -m pytest (Join-Path $Root "tests") -q -W ignore::DeprecationWarning }
    "tunnel" { & (Join-Path $Tools "cloudflared.exe") tunnel --no-autoupdate --url http://127.0.0.1:8800 }
    "e2e" { & $Py (Join-Path $Root "scripts\e2e_n8n.py") }
}
