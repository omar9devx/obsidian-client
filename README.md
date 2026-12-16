# Obsidian Client v2.1 — practical update

A Minecraft Java launcher with profile, mod, server and download management, with an FPS-focused Minecraft launcher. Shift GUI code is dormant in this release. This is source code; it is not a prebuilt AppImage or Windows executable.

## Linux

1. Extract the archive and enter the `ObsidianClient-v2` folder.
2. Run `bash START-HERE.sh`. On the first run it installs required system and Python dependencies, invokes `sudo` for system packages, and then starts the launcher.
3. See `ONE_PASS_TEST_AR.md` for a single-session test and diagnostics instructions.

The installer needs internet access. On Fedora it uses `dnf`; on Debian/Ubuntu it uses `apt`. To build an AppImage, use `bash build_appimage.sh`; the build requires its dependencies and network access.

## Windows

Install Python and dependencies using `python -m pip install -r requirements.txt`, then start `python app.py`. `build_exe.ps1` builds a Windows executable when its build dependencies are available. Windows has not been tested in this environment.

## Using profiles and HUD

Create or select a profile before installing a game or mods. This release focuses on FPS settings and mod management; Shift GUI is hidden and disabled until a future release requested by the owner.

The in-frame GUI is not a Minecraft Screen and input can reach the game while its menu is open. Wayland, fullscreen, focus, input and loader/game versions still require real-game testing. FPS gains depend on the machine, settings and installed mods and have not been benchmarked for this update.

## Validation

- Python tests: `python3 -m unittest discover -s tests -p 'test*.py' -q`
- HUD Studio renderer smoke test: `node tests/test_shift_studio.js`
- Java agent smoke test: `java -Xverify:all -javaagent:launcher/assets/obsidianclient-core-internal.jar -version`

Tests use local fixtures and do not replace a real Minecraft launch. See `IMPROVEMENTS.md` for changes and limitations.

Compatibility target and tested limits are documented in `COMPATIBILITY.md`. See `NATIVE_GUI.md` for the experimental in-frame interface and its limitations.

Release readiness and outstanding blockers: `RELEASE_AUDIT.md`.

For troubleshooting, the Console tab can create a local diagnostics ZIP. Review it before sharing; redaction is best effort.

## License & Copyright

Copyright (c) 2026 Obsidian Client.

Obsidian Client is open-source software licensed under the **MIT License**. See the [LICENSE](LICENSE) file for full terms.
