# Practical and cross-version foundation update

For the cross-version target, actual verification status, and remaining native GUI work, see `COMPATIBILITY.md`.

## Changes in earlier updates
- Prevent profile name collisions from sharing a folder, and use unique names when copying or importing profiles. Only copy managed instance folders or the managed default game folder. Profile deletion resolves paths and avoids removing external or shared folders.
- Local mod, resource-pack and shader imports validate their archive format and do not overwrite an existing file of the same name.
- Downloads check size and checksum when provided, including files returned by the native Rust path. Truncated downloads are not promoted from partial files; conflicting writes to the same destination are rejected. Identical duplicates in a batch are deduplicated.
- Minecraft installation and loader repairs now report failed downloads rather than silently declaring success and continuing to launch.
- Config writes use unique temporary files. A failed save no longer mutates the in-memory settings; invalid numeric settings are normalized without discarding other valid settings. Launcher Shift GUI writes are atomic.
- Rebuilt the internal Java agent so it no longer registers the VSync-disabling transformer or repeatedly forces GLFW swap interval zero. An existing user setting that enables automatic performance tuning can still change Minecraft's VSync and video settings.
- Previous updates addressed the launcher presentation, removed unsupported and misleading Shift GUI controls, and fixed duplicate module cards. HUD features remain experimental.

## Validation performed
- 57 Python tests, including profile collision, outside-folder deletion, non-overwrite import, truncated download, Rust fallback verification, config persistence and failed library download.
- Node syntax and HUD Studio renderer smoke tests.
- Java 21 `-Xverify:all` agent initialization without Minecraft. This is not a Minecraft integration test.

## Limitations
- No actual Minecraft launch, FPS benchmark, GUI visual test, AppImage build, Windows test or Wayland/fullscreen test was possible here.
- The Shift GUI remains a separate Qt overlay rather than a native Minecraft screen. Compatibility depends on the game, loader and display system. Several legacy modules are hidden because they are not implemented.
- The internal Java agent still applies other performance and thread settings that need in-game validation. Existing profiles may have automatic tuning enabled.
- SHA-1 and expected size are only checked when supplied by the source; files without metadata cannot be cryptographically verified. Archive format validation does not establish mod compatibility or trustworthiness.
- Downloads, package installation and building binaries require network access and appropriate dependencies. Runtime behavior on particular modpacks and servers remains unverified.
