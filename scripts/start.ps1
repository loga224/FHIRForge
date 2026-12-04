$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    if (!(Test-Path frontend/dist/index.html)) { throw 'Run scripts/setup.ps1 first.' }
    & .\.venv\Scripts\python.exe -m forge
    if ($LASTEXITCODE) { throw 'FHIRForge stopped with an error.' }
} finally {
    Pop-Location
}
