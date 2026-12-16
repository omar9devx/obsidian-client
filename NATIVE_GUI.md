# Experimental in-frame GUI

This build contains an experimental GUI and HUD drawn into Minecraft's own OpenGL frame by the internal Java agent. It is not a separate Qt window, but it is also not a Minecraft `Screen` and does not yet integrate with Minecraft's native screen, input or pause systems. It is not a complete replacement for the old overlay.

## Use

The in-frame renderer is the default for supported 1.20+ profiles, including Vanilla, Fabric, Quilt, Forge and NeoForge where available. Open Minecraft and press **Right Shift**; **Escape** closes the menu. FPS, local clock, left CPS and WASD are available. Settings are stored in `config/obsidian-native-ui.properties`. The previous desktop overlay and its launcher controls are no longer used.

## Important limitations

- The old launcher preview and controls are hidden; configure this renderer from its in-game menu.
- Keyboard and mouse input are polled from GLFW, not captured through the game's Screen API. Clicks and keys can reach Minecraft while the menu is open. Do not rely on this mode during a server match or where accidental actions would matter. Minecraft may recapture the cursor; focus and pause behavior are not integrated.
- Only FPS, local clock, left CPS and WASD keystrokes are present. CPS is sampled once per rendered frame and can miss clicks; no configurable placement, full HUD editor or other modules are implemented.
- Rendering requires a working OpenGL 3.2 core context, GLSL 150 and LWJGL GLFW/OpenGL bindings. Other backends, headless systems and some drivers may not work. If initialization fails, the native UI disables itself and reports the error in the Minecraft log; inspect the Minecraft log for the initialization error.
- This environment had no runnable Minecraft, actual loaders or graphical session. The native UI has not been visually or end-to-end tested in Minecraft, on any of the loaders, on Windows/macOS/Wayland, or in fullscreen. The target remains Minecraft 1.20+ across all four loaders where available; the synthetic tests do not establish compatibility.
- No real-game performance benchmark has been run. The renderer changes GL state temporarily and restores selected state; compatibility with mods that alter rendering and all GL state preservation need real-game validation.

## Tests performed

- `test_native_gui.py` compiles synthetic LWJGL stubs and verifies the actual Java agent invokes the renderer, draws through the simulated API, opens/closes on Right Shift, restores cursor mode and writes a clicked setting. It does not create a real LWJGL context.
- `tools/test_native_shaders_egl.py` compiles both bundled GLSL shaders in an EGL OpenGL 3.2 context using Mesa where available; this checks shader compilation only, not the UI rendering output.
- The complete Python unit suite and the JavaScript studio test pass in the provided development environment.
