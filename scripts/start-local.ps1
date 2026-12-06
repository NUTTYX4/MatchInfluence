param(
    [switch]$Vite,
    [switch]$CheckOnly,
    [ValidateRange(1024, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv/Scripts/python.exe'
$frontend = Join-Path $repo 'frontend-ui'
$origin = if ($Vite) { 'http://localhost:5173' } else { "http://localhost:$Port" }

if (!(Test-Path -LiteralPath $python)) {
    throw 'Create the .venv virtual environment and install requirements.lock.'
}
if (!(Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    throw 'Node.js and npm are required.'
}
if (!(Test-Path -LiteralPath (Join-Path $frontend 'node_modules/vite/package.json'))) {
    throw 'Run npm.cmd ci inside frontend-ui.'
}

Push-Location $repo
try {
    & $python -m scripts.check_local_startup --frontend-origin $origin
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($CheckOnly) { return }

    if ($Vite) {
        Write-Host 'In a separate PowerShell, from frontend-ui, run:'
        Write-Host ("`$env:VITE_API_URL = 'http://localhost:{0}'; npm.cmd run dev -- --host localhost --port 5173 --strictPort" -f $Port)
    } else {
        $priorApiUrl = [Environment]::GetEnvironmentVariable('VITE_API_URL', 'Process')
        Push-Location $frontend
        try {
            # A relative API root keeps the acceptance bundle on the FastAPI origin.
            $env:VITE_API_URL = '/'
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally {
            [Environment]::SetEnvironmentVariable('VITE_API_URL', $priorApiUrl, 'Process')
            Pop-Location
        }
    }

    Write-Host "Application URL $origin"
    & $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port --no-access-log
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
