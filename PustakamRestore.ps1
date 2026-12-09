<#
  Restore Pustakam from a backup, then run the installer (Windows). See PustakamRestore.py.
  All options are passed on:
      powershell -ExecutionPolicy Bypass -File .\PustakamRestore.ps1 --help
#>
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'PustakamRestore.py'
$check = 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)'
$pyExe = $null; $pyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -c $check 2>$null
    if ($LASTEXITCODE -eq 0) { $pyExe = 'py'; $pyArgs = @('-3') }
}
if (-not $pyExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    & python -c $check 2>$null
    if ($LASTEXITCODE -eq 0) { $pyExe = 'python' }
}
if (-not $pyExe) {
    Write-Error "Python 3.8+ not found. Install it from https://www.python.org/downloads/windows/ or run: winget install Python.Python.3.14"
}
& $pyExe @pyArgs $script @args
exit $LASTEXITCODE
