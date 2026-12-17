# Release Readiness Audit — v2.3

This audit tracks verified offline hardening and remaining real-hardware release gates.

## Hardening Completed (Verified Offline)
- **Mandatory Updater Integrity**: `apply_launcher_update` strictly pins URLs to `https://github.com/omar9devx/obsidian-client/releases/download/` and rejects updates without a verified SHA-256 checksum. Pre-update config backups enforce `0600` permissions on POSIX.
- **Shift GUI Hard Lock**: Disabled at launch (`native_gui=False`), locked in JS/Python bridge, `--shift-overlay` CLI removed, and agent/overlay excluded from `ObsidianClient.spec`.
- **Fullscreen & Auto-Tune Respect**: `borderless_fullscreen` defaults to `False` so Fullscreen passes `--fullscreen`; `auto_tune_options=False` stops all automatic `options.txt` overrides; launch-time mod tuning uses `overwrite=False` + `only_installed=True` with `.orig.bak` & `.bak` backups.
- **World Operation Safety**: `backup_world`, `duplicate_world`, and `delete_world` block while Minecraft is running; `delete_world` reports real errors (no `ignore_errors=True`) and requires UI confirmation.
- **Credential Protection**: Raw `api_keys` are redacted from WebView JS bootstrap; Windows builds encrypt tokens/keys with Windows DPAPI (`CryptProtectData`); POSIX enforces `0600`.
- **Safer Defaults**: Source startup no longer silently auto-installs `rustup`; Linux NVIDIA keeps G-Sync/VRR enabled by default and respects Wayland in `auto` mode unless legacy NVIDIA (`<= 470`) is detected.
- **Reproducible Builds**: `requirements.txt` pins bounded version ranges; `build_appimage.sh` pins `pyinstaller==6.11.1` and requires SHA-256 verification for downloaded `appimagetool`.

## Remaining Release Gates (Require Real Hardware / CI)
1. Live end-to-end Minecraft launches across Fabric, Quilt, Forge, and NeoForge on Windows and Linux.
2. Live Microsoft OAuth sign-in & Modrinth/CurseForge network tests.
3. Clean-machine verification of packaged Windows `.exe`/NSIS installer and Linux `AppImage` (including GTK3/WebKitGTK runtime check).
4. Real-hardware FPS & frametime benchmarks (NVIDIA Nvidium, AMD RADV, Intel, VulkanMod).
