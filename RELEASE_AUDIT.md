# Release readiness audit — current result: NOT READY

This file records the review performed on this source snapshot. It is not an assertion that every line or platform has been audited.

## Changes from this audit and one-pass test update
- Microsoft OAuth redirect handling now validates the callback origin, path and unpredictable state; localhost callback only. A rejected or missing state never reaches token exchange. Real Microsoft login still needs end-to-end testing.
- Config file I/O errors no longer trigger a reset; existing corruption backups are not overwritten.
- Minecraft world and profile archive imports stage into temporary directories, reject unsafe paths/symlinks and avoid leaving a partial world/profile on failure. World imports require `level.dat`.
- Backups include worlds, resource packs, shaders, screenshots, mods and configuration; they use unique names, stage before completion, and reject backing up while the game is running.
- Java downloads are checked against provided SHA-256 and size; extraction and executable version checks complete before the previous runtime is replaced. Rollback is attempted if replacement fails.
- Python fallback integrity verification checks hashes, and missing or invalid version metadata produces an error. Failed Microsoft token refresh is no longer silently ignored.
- Native OpenGL GUI batches text glyphs into fewer draw calls. No Minecraft FPS or frametime comparison has been performed.
- Local startup logging and a reviewable diagnostics export were added; concurrent downloads reserve target paths, and first-run retry handling was tested.
- CI workflow now rebuilds the Java agent and runs the whole offline suite and JS check before packaging on Linux and Windows. This workflow has not been executed here.

## Tests actually performed
- 93 Python tests passed in Linux using fake services, temporary filesystem data, synthetic Java/LWJGL stubs and a Java 21 runtime.
- JS syntax and Shift GUI renderer checks passed. GLSL shaders compiled in a Mesa EGL OpenGL 3.2 context; this does not verify actual rendering in Minecraft.
- A headless Python launcher bootstrap was exercised, but the complete app could not launch: `pywebview`, `PySide6`, `minecraft-launcher-lib`, `psutil` and `PyInstaller` are unavailable here. A browser preview of the locally served page was attempted, but the remote browser could not access the local server.

## Release blockers
1. No end-to-end Minecraft launch, real-world frame/input test, multiplayer test or loader/version matrix has been run. Target remains 1.20+ with Fabric, Quilt, Forge and NeoForge wherever loader releases exist; support is not verified.
2. Experimental in-frame GUI is not a Minecraft Screen. Input may reach the game, HUD editing and most game-aware modules are missing, and the old launcher preview/settings are hidden. It is the default; see `NATIVE_GUI.md`.
3. Microsoft sign-in/refresh, real Modrinth/CurseForge downloads, runtime installation and recovery require online tests. OAuth and dependency code tests currently use mocks.
4. Linux AppImage, Windows executable, macOS package, actual Qt/WebKit UI and the CI pipeline were not built or run. Distribution and updates are not release-validated.
5. Credentials are stored locally in application configuration, not encrypted by an operating-system credential vault. Dependency versions are not locked and third-party artifacts without hashes cannot be independently verified.
6. No measured performance, memory usage, stability soak, crash recovery, accessibility or load testing on representative machines has been completed.

Do not call this a production release until these blockers have been resolved and independently validated.


Shift GUI is dormant for the FPS release: launcher UI is hidden, launch config forcibly disables it, and its Java agent is not attached. See `AGENTS.md` and `RELEASE_FPS.md` for the owner-only reactivation rule.
