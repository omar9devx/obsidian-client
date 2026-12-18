# ObsidianShifter v2.5 (Replaces Dormant v2.4 Java Agent)

In **Obsidian Client v2.5**, the legacy `-javaagent` raw OpenGL overlay (`native_gui/` + `obsidianclient-core-internal.jar`) remains **permanently disabled** (`native_gui = False` in `launcher/engine.py`).

It is replaced by **`ObsidianShifter`** (`obsidian-shifter/` + `launcher/shifter_manager.py`):
- Clean-room **MIT-licensed** multi-loader mod (Fabric, NeoForge, Forge — Wave 1: MC `1.20.1`–`26.4`).
- Native `GuiGraphics` / `DrawContext` rendering in Obsidian Client's **Carbon Studio** theme (`#0B0C0E` + `#C8F560`).
- Zero `-javaagent` flags, zero GPU blur passes, atomic `config/obsidian-shifter.json` sync with the launcher.
