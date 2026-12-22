# Builds the engine and the plugin package on Windows x64.
# Usage: scripts\build_windows.ps1 [-Python <path to python.exe>]
param([string]$Python = "python")
$ErrorActionPreference = "Stop"
& $Python (Join-Path $PSScriptRoot "build_engine.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Python (Join-Path $PSScriptRoot "package_plugin.py")
exit $LASTEXITCODE
