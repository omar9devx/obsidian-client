$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

& cmd /c "build_rust_core.bat"

$Python = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

$env:PYTHONOPTIMIZE = "2"
$PyiArgs = @("-m", "PyInstaller", "--noconfirm")
if ($env:OBSIDIAN_CLEAN_BUILD -eq "1") { $PyiArgs += "--clean" }
$PyiArgs += "ObsidianClient.spec"
& $Python @PyiArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$ExePath = Join-Path $PSScriptRoot "dist\ObsidianClient.exe"

# Optional Authenticode code signing (set OBSIDIAN_SIGN_PFX + OBSIDIAN_SIGN_PASS, or OBSIDIAN_SIGN_THUMBPRINT)
if ($env:OBSIDIAN_SIGN_PFX -and (Test-Path $env:OBSIDIAN_SIGN_PFX)) {
    Write-Host "Signing ObsidianClient.exe with PFX certificate..." -ForegroundColor Green
    signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /f $env:OBSIDIAN_SIGN_PFX /p $env:OBSIDIAN_SIGN_PASS $ExePath
} elseif ($env:OBSIDIAN_SIGN_THUMBPRINT) {
    Write-Host "Signing ObsidianClient.exe with certificate store thumbprint..." -ForegroundColor Green
    signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /sha1 $env:OBSIDIAN_SIGN_THUMBPRINT $ExePath
}

$Hash = (Get-FileHash -Path $ExePath -Algorithm SHA256).Hash.ToLower()
"$Hash  ObsidianClient.exe" | Out-File -FilePath (Join-Path $PSScriptRoot "dist\SHA256SUMS.txt") -Encoding ascii
Write-Host "Built Obsidian Client executable: $ExePath" -ForegroundColor Cyan
Write-Host "SHA-256: $Hash" -ForegroundColor Yellow
