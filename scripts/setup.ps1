$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    if (!(Test-Path .venv/Scripts/python.exe)) {
        py -3.12 -m venv .venv
        if ($LASTEXITCODE) { throw 'Python virtual environment creation failed.' }
    }
    & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'Backend dependency installation failed.' }
    npm.cmd --prefix frontend ci
    if ($LASTEXITCODE) { throw 'Frontend dependency installation failed.' }
    npm.cmd --prefix frontend run build
    if ($LASTEXITCODE) { throw 'Frontend build failed.' }
} finally {
    Pop-Location
}
