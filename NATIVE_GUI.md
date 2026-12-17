# In-Frame GUI (Disabled / Dormant in v2.3 FPS Release)

Per `AGENTS.md` and `RELEASE_FPS.md`, the experimental in-frame Shift GUI and its internal Java agent are **disabled and locked** in Obsidian Client v2.3:

- `launcher/engine.py` forces `native_gui = False` on launch and never attaches the Java agent.
- `app.py` locks Shift GUI bridge calls and does not expose `--shift-overlay`.
- `ObsidianClient.spec` excludes `launcher/assets` (the agent JAR) and `launcher.shift_overlay` from packaged builds.
- `ui/app.js` does not initialize or load Shift GUI Studio.

The dormant source remains in the repository for future owner-approved work only.
