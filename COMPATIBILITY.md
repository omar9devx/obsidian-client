# Compatibility & Verification

## Target
Obsidian Client v2.3 targets Minecraft Java 1.20+ across Fabric (default), Quilt, Forge, and NeoForge where a compatible loader build exists, plus Vanilla launches. Shift GUI and the legacy Qt overlay are **disabled and excluded** in this FPS release.

## What Was Verified Offline
- 195+ Python unit tests, JS syntax checks, CSS balance checks, and shell script syntax checks pass in the offline Linux dev environment.
- Launcher update verification requires official `omar9devx/obsidian-client` release URLs and a mandatory SHA-256 checksum.
- World backup/duplicate/delete operations refuse to run while Minecraft is active.
- Credentials use Windows DPAPI encryption on Windows and `0600` file permissions on POSIX; raw API keys are redacted from WebView bootstrap state.

## Remaining Real-Hardware Validation
End-to-end Minecraft launches across Fabric/Quilt/Forge/NeoForge, real Microsoft OAuth sign-in, GPU FPS benchmarks (NVIDIA Nvidium / AMD RADV / VulkanMod), and clean-VM packaging tests for Windows `.exe` and Linux `AppImage` still require execution on physical target machines/CI.
