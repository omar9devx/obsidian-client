$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

& cmd /c "build_rust_core.bat"

$Python = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

& $Python -m PyInstaller --noconfirm --clean ObsidianClient.spec
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Built Obsidian Client executable with internal Rust core at: $PSScriptRoot\dist\ObsidianClient.exe" -ForegroundColor Cyan
