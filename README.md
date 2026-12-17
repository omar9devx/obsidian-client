# Obsidian Client v2.4

An open-source (MIT) Minecraft Java launcher focused on FPS optimization, modular Rust native acceleration (`obsidian-core`), profile/mod/world management, and hardware-aware tuning.

> **Release Policy:** Shift GUI and its internal Java agent are **disabled and locked** in this v2.4 FPS release (excluded from packaging, CLI, and UI bootstrap).

## Linux

1. Extract the archive and enter the `ObsidianClient-v2.4` folder.
2. Run `bash START-HERE.sh`. On first run it installs required system/Python dependencies and starts the launcher.
3. To build a Linux AppImage, install `appimagetool` (or set `APPIMAGETOOL_SHA256`) and run `bash build_appimage.sh`. Note: the AppImage relies on system GTK3/WebKitGTK libraries on the target Linux desktop.

## Windows

Install Python 3.11+ and dependencies via `python -m pip install -r requirements.txt`, then run `python app.py`. Use `build_exe.ps1` to package the Windows executable.

## Validation

- Health check: `python3 dev.py doctor`
- Full offline suite: `python3 dev.py test`

Tests use local fixtures and do not replace real-hardware Minecraft launch benchmarks. See `COMPATIBILITY.md` and `RELEASE_AUDIT.md` for verified scope and remaining end-to-end validation items.

## License & Copyright

Copyright (c) 2026 Obsidian Client.  
Licensed under the **MIT License** — see [LICENSE](LICENSE).
