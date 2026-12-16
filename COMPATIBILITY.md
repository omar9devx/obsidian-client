# Compatibility and verification

## Target
Obsidian targets Minecraft Java 1.20+ across Fabric, Quilt, Forge, and NeoForge, where a compatible release of that loader exists. A loader cannot be installed for a game version for which the loader project has not released a build. Vanilla launch support exists, while Shift GUI is disabled and hidden in this FPS release.

## What was actually tested
- Python tests exercise launcher rules and eligibility over several 1.20, 1.21, and 26.x versions and all four loader names. Eligibility tests do not launch Minecraft, validate loader artifacts, or prove that the internal mod is compatible.
- The Java 21 fixture uses a synthetic GLFW class and the actual javaagent with `-Xverify:all`; it checks that frame telemetry, window geometry and a Right Shift toggle are emitted. It does not load Minecraft, an actual LWJGL native library, or any mod loader.
- The loader, game, JVM and operating-system combinations still need separate actual launch tests. In particular, no claims of verified Fabric, Quilt, Forge or NeoForge compatibility can be made from the synthetic fixture.
- No real graphical test has been performed on Linux X11, Wayland, Windows, or macOS. The existing Qt overlay remains available. An experimental in-frame OpenGL interface is included; it is not a Minecraft Screen and has not been tested in game. See NATIVE_GUI.md.

## Changes
- Prevent automatic fallback to a Java version older than the recommended minimum. In automatic mode, try to install the required runtime when no suitable version is installed. Version selection still depends on the launcher mapping and requires validation against actual Minecraft metadata.
- Respect OS architecture and version rules when selecting libraries. Rule matching is a foundation, not proof that all platform variants work.
- Avoid confusing installed Forge and NeoForge profiles when looking for an existing loader.
- Reject installation of the internal mod on pre-1.20 releases because its Fabric metadata explicitly requires Minecraft 1.20+. This does not disable launching those versions without the internal mod.
- Report when the overlay exits while the game is still running; avoid using POSIX-style process probing on Windows; fix input device descriptor cleanup and use actual CPU telemetry where available.
- Harden Java runtime tar extraction against paths and links outside the intended destination.

## Validation commands
`python3 -m unittest discover -s tests -p 'test*.py' -q`
`node tests/test_shift_studio.js`

## Open work
A native Minecraft screen and HUD integration, real-world feature and loader support, multi-version asset handling, cursor/focus behavior, real network latency, input behavior, real-game performance tests and cross-platform packaging still need implementation or end-to-end testing.
