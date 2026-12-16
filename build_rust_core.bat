@echo off
setlocal
set "ROOT_DIR=%~dp0"
set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"

where cargo >nul 2>nul
if errorlevel 1 (
    echo [Obsidian Rust] Cargo not found - auto-installing minimal Rust toolchain...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri 'https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe' -OutFile '%TEMP%\rustup-init.exe'"
    if exist "%TEMP%\rustup-init.exe" (
        "%TEMP%\rustup-init.exe" -y --profile minimal --default-toolchain stable --no-modify-path
        del /q "%TEMP%\rustup-init.exe"
    )
    set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"
)

where cargo >nul 2>nul
if errorlevel 1 (
    echo [Obsidian Rust] Cargo unavailable; launcher will use Python Turbo Engine.
    exit /b 0
)

echo [Obsidian Rust] Building native Rust core (obsidian-core.exe)...
pushd "%ROOT_DIR%rust_core"
cargo build --release
if errorlevel 1 (
    popd
    exit /b 1
)
popd
if not exist "%ROOT_DIR%bin" mkdir "%ROOT_DIR%bin"
copy /Y "%ROOT_DIR%rust_core\target\release\obsidian-core.exe" "%ROOT_DIR%bin\obsidian-core.exe" >nul
echo [Obsidian Rust] Native Rust core ready: %ROOT_DIR%bin\obsidian-core.exe
