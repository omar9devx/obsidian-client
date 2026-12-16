# Launcher work — current status

This source update improves important launch and mod-management flows, but is not a finished or production-tested launcher.

## Changes
- New offline accounts use Minecraft's standard name-based offline UUID. Existing accounts keep their previous saved UUID to avoid changing access to prior worlds/inventory.
- Removed Minecraft account access and refresh tokens from launcher UI responses and authentication events. Tokens still exist in the local application configuration; this is not an encrypted credential vault.
- Prevent simultaneous game preparation and wait for process cleanup before allowing another launch.
- Correct NeoForge detection when installing individual mods; do not silently fall back to vanilla when a Forge/NeoForge installer produces no profile.
- Install repeated Modrinth/CurseForge packs into new unique directories. Report missing required CurseForge files and failed pack downloads.
- Preserve the exact Fabric/Quilt loader version specified by CurseForge packs when available. Do not treat a missing Forge/NeoForge profile as a successful install.
- Modrinth results preserve version, project, size and SHA-1 metadata. Required dependencies pinned to a specific version are resolved by that version; failures are shown to the user. Transitive dependency resolution and full compatibility checking are not complete.
- The Minecraft version list no longer invents versions or a latest release when a manifest cannot be fetched. It can show local versions offline.
- Experimental OpenGL HUD now also supports WASD keystrokes in addition to FPS, clock and left CPS. It remains a direct in-frame renderer, not a Minecraft Screen. Input can reach the game while the menu is open; see NATIVE_GUI.md.

## Verification and remaining work
- 72 Python tests passed using mocked services, filesystem fixtures and a synthetic Java/LWJGL test; Node studio checks passed; GLSL compiled with Mesa EGL.
- No Minecraft, actual mod loader, Microsoft sign-in, real network installation, desktop GUI, AppImage, Windows or macOS test was possible in this environment.
- The native GUI is opt-in and incomplete: screen/input integration, HUD editing and many game-aware modules remain. The launcher UI's old HUD preview and native settings are separate.
- Cross-version and loader compatibility remains a target, not a tested guarantee. Full end-to-end testing and a distributable binary remain necessary.
