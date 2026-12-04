$root = Split-Path -Parent $PSScriptRoot
& (Join-Path $root "start.ps1")
exit $LASTEXITCODE
