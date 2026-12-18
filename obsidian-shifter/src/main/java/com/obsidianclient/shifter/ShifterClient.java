package com.obsidianclient.shifter;

import com.obsidianclient.shifter.core.*;
import com.obsidianclient.shifter.modules.ZoomController;

import java.io.IOException;
import java.nio.file.Path;

/**
 * Shared loader-agnostic lifecycle controller for ObsidianShifter v2.5.
 */
public final class ShifterClient {
    public static final String MOD_ID = "obsidian_shifter";
    public static final String VERSION = "2.5.0";

    private static ShifterClient instance;

    private final ConfigManager configManager;
    private ShifterConfig config;
    private final CpsTracker cpsTracker = new CpsTracker();
    private final FpsTracker fpsTracker = new FpsTracker();
    private final CombatTracker combatTracker = new CombatTracker();
    private final ZoomController zoomController = new ZoomController();
    private final long sessionStartMs = System.currentTimeMillis();
    private boolean sprintToggled = false;
    private boolean sneakToggled = false;
    private boolean freelookActive = false;

    private ShifterClient(Path configDir) {
        this.configManager = new ConfigManager(configDir.resolve("obsidian-shifter.json"));
        this.config = this.configManager.load();
    }

    public static void init(Path configDir) {
        if (instance == null) {
            instance = new ShifterClient(configDir);
            instance.saveConfig();
        }
    }

    public static ShifterClient get() {
        if (instance == null) {
            init(Path.of("config"));
        }
        return instance;
    }

    public ShifterConfig config() { return config; }
    public CpsTracker cps() { return cpsTracker; }
    public FpsTracker fps() { return fpsTracker; }
    public CombatTracker combat() { return combatTracker; }
    public ZoomController zoom() { return zoomController; }
    public long sessionStartMs() { return sessionStartMs; }

    public boolean isSprintToggled() { return sprintToggled; }
    public void toggleSprint() { sprintToggled = !sprintToggled; }
    public boolean isSneakToggled() { return sneakToggled; }
    public void toggleSneak() { sneakToggled = !sneakToggled; }
    public boolean isFreelookActive() { return freelookActive; }
    public void setFreelookActive(boolean active) { this.freelookActive = active; }

    public void reloadConfig() {
        this.config = this.configManager.load();
    }

    public void saveConfig() {
        try {
            this.configManager.save(this.config);
        } catch (IOException ignored) {}
    }

    public boolean isModuleEnabled(String id) {
        if (!config.enabled) return false;
        ShifterModule m = config.registry.get(id);
        return m != null && m.enabled;
    }
}
