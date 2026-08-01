[CmdletBinding()]
param(
    [switch]$WithOptional,
    [switch]$Dev
)

$ErrorActionPreference = "Stop"
$repoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvDir = Join-Path $repoDir ".venv"
$venvPython = Join-Path $venvDir "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $venvPython)) {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        & py.exe -3 -m venv $venvDir
    } elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
        & python.exe -m venv $venvDir
    } else {
        throw "Python 3 wurde nicht gefunden."
    }
}

& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r (Join-Path $repoDir "requirements.txt")

if ($WithOptional) {
    & $venvPython -m pip install -r (Join-Path $repoDir "requirements-optional.txt")
}
if ($Dev) {
    & $venvPython -m pip install -r (Join-Path $repoDir "requirements-dev.txt")
}

$envPath = Join-Path $repoDir ".env"
if (-not (Test-Path -LiteralPath $envPath)) {
    Copy-Item -LiteralPath (Join-Path $repoDir ".env.example") -Destination $envPath
    Write-Host ".env wurde ohne Secrets angelegt. Provider-Keys dort oder im sicheren Store konfigurieren."
}

& $venvPython (Join-Path $repoDir "main.py") --version
if ($Dev) {
    & $venvPython (Join-Path $repoDir "release_gate.py")
}

Write-Host "Sonu CLI ist installiert. Start: .\sonu.bat"
