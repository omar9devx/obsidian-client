package com.obsidianclient.shifter.core;

import java.util.*;

/**
 * Canonical registry of all 20 flagship Wave 1 ObsidianShifter modules and their typed settings.
 * Synced 1:1 with launcher/shifter_manager.py.
 */
public final class ModuleRegistry {
    private final Map<String, ShifterModule> modules = new LinkedHashMap<>();

    public ModuleRegistry() {
        registerDefaults();
    }

    private void registerDefaults() {
        add(new ShifterModule("fps", "FPS Counter", "Live frame rate + 1% Low stability readout",
            ModuleCategory.HUD, true, true, 0.015, 0.02, HudAnchor.TOP_LEFT, 96, 20)
            .addSetting(ModuleSetting.toggle("show_low", "Show 1% Low FPS", true))
            .addSetting(ModuleSetting.choice("style", "Display Style", "pill", "pill", "minimal", "brackets")));

        add(new ShifterModule("cps", "CPS Counter", "Zero-GC left & right clicks per second tracker",
            ModuleCategory.PVP, true, true, 0.015, 0.065, HudAnchor.TOP_LEFT, 86, 20)
            .addSetting(ModuleSetting.toggle("show_rmb", "Show Right Click", true))
            .addSetting(ModuleSetting.choice("separator", "Separator", "|", "|", "/", "-")));

        add(new ShifterModule("keystrokes", "Keystrokes", "WASD, Space & LMB/RMB live input caps with CPS",
            ModuleCategory.PVP, true, true, 0.015, 0.12, HudAnchor.TOP_LEFT, 102, 104)
            .addSetting(ModuleSetting.toggle("show_mouse", "Show LMB / RMB", true))
            .addSetting(ModuleSetting.toggle("show_space", "Show Spacebar", true))
            .addSetting(ModuleSetting.toggle("show_cps", "Embed CPS in LMB/RMB", true)));

        add(new ShifterModule("coords", "Coordinates", "X / Y / Z position, facing direction, biome & Nether coords",
            ModuleCategory.HUD, true, true, 0.015, 0.34, HudAnchor.TOP_LEFT, 146, 54)
            .addSetting(ModuleSetting.toggle("show_biome", "Show Biome", true))
            .addSetting(ModuleSetting.toggle("show_direction", "Show Facing", true))
            .addSetting(ModuleSetting.toggle("show_nether", "Show Nether Coords", false)));

        add(new ShifterModule("direction", "Compass HUD", "Sleek top-bar cardinal compass with degree markers",
            ModuleCategory.HUD, true, false, 0.36, 0.015, HudAnchor.TOP_CENTER, 170, 22)
            .addSetting(ModuleSetting.toggle("show_degrees", "Show Degrees", true))
            .addSetting(ModuleSetting.slider("width", "Bar Width", 170, 120, 260, 10)));

        add(new ShifterModule("ping", "Ping", "Live multiplayer latency with color-coded quality indicator",
            ModuleCategory.PVP, true, true, 0.88, 0.02, HudAnchor.TOP_RIGHT, 74, 20)
            .addSetting(ModuleSetting.toggle("color_coded", "Color-Coded Ping", true)));

        add(new ShifterModule("armor", "Armor & Durability", "Live equipped armor pieces & held item durability %",
            ModuleCategory.PVP, true, true, 0.86, 0.66, HudAnchor.BOTTOM_RIGHT, 86, 92)
            .addSetting(ModuleSetting.toggle("show_percent", "Show Durability %", true))
            .addSetting(ModuleSetting.toggle("show_mainhand", "Include Mainhand", true)));

        add(new ShifterModule("potions", "Status Effects", "Active potion effects with Roman amplifiers & timers",
            ModuleCategory.HUD, true, false, 0.82, 0.10, HudAnchor.TOP_RIGHT, 128, 64)
            .addSetting(ModuleSetting.toggle("show_timers", "Show Remaining Time", true))
            .addSetting(ModuleSetting.toggle("show_amplifier", "Show Level (I/II/III)", true)));

        add(new ShifterModule("reach", "Reach Display", "Live attack hit distance in blocks with decay timer",
            ModuleCategory.PVP, true, false, 0.015, 0.78, HudAnchor.BOTTOM_LEFT, 96, 20)
            .addSetting(ModuleSetting.slider("decay", "Decay Seconds", 3.0, 1.0, 8.0, 0.5)));

        add(new ShifterModule("combo", "Combo Counter", "Consecutive PvP hit streak counter",
            ModuleCategory.PVP, true, false, 0.015, 0.82, HudAnchor.BOTTOM_LEFT, 92, 20)
            .addSetting(ModuleSetting.slider("timeout", "Reset Seconds", 3.5, 1.5, 8.0, 0.5)));

        add(new ShifterModule("scoreboard", "Clean Scoreboard", "Carbon Studio sidebar styling with red-numbers toggle",
            ModuleCategory.HUD, true, false, 0.84, 0.34, HudAnchor.TOP_RIGHT, 120, 88)
            .addSetting(ModuleSetting.toggle("hide_numbers", "Hide Red Numbers", true)));

        add(new ShifterModule("clock", "Clock & Session", "Local 12h/24h clock and active session playtime",
            ModuleCategory.HUD, true, false, 0.86, 0.065, HudAnchor.TOP_RIGHT, 108, 20)
            .addSetting(ModuleSetting.toggle("format_24h", "24-Hour Format", true))
            .addSetting(ModuleSetting.toggle("show_session", "Show Session Timer", true)));

        add(new ShifterModule("server_ip", "Server Address", "Current multiplayer host or Singleplayer badge",
            ModuleCategory.UTILITY, true, false, 0.42, 0.065, HudAnchor.TOP_CENTER, 134, 20)
            .addSetting(ModuleSetting.toggle("hide_port", "Hide Default Port", true)));

        add(new ShifterModule("memory", "JVM Memory", "Live heap usage in megabytes with utilization %",
            ModuleCategory.HUD, true, false, 0.015, 0.92, HudAnchor.BOTTOM_LEFT, 110, 20)
            .addSetting(ModuleSetting.toggle("show_percent", "Show Percentage", true)));

        add(new ShifterModule("togglesprint", "Toggle Sprint", "Persistent toggleable sprint & sneak with HUD indicator",
            ModuleCategory.PVP, true, true, 0.015, 0.87, HudAnchor.BOTTOM_LEFT, 112, 20)
            .addSetting(ModuleSetting.toggle("toggle_sneak", "Enable Toggle Sneak", false))
            .addSetting(ModuleSetting.toggle("show_hud", "Show Status Pill", true)));

        add(new ShifterModule("zoom", "Smooth Zoom", "Exponential smooth camera zoom on C key + scroll wheel",
            ModuleCategory.RENDER, false, true, 0.50, 0.50, HudAnchor.TOP_CENTER, 0, 0)
            .addSetting(ModuleSetting.slider("zoom_fov", "Target FOV", 24.0, 10.0, 50.0, 2.0))
            .addSetting(ModuleSetting.toggle("scroll_zoom", "Scroll Wheel Zoom", true))
            .addSetting(ModuleSetting.toggle("smooth_cam", "Smooth Sensitivity", true)));

        add(new ShifterModule("fullbright", "Fullbright", "Non-destructive max gamma lighting in caves & night",
            ModuleCategory.RENDER, false, true, 0.50, 0.50, HudAnchor.TOP_CENTER, 0, 0)
            .addSetting(ModuleSetting.slider("gamma", "Brightness Boost", 15.0, 2.0, 15.0, 1.0)));

        add(new ShifterModule("crosshair", "Custom Crosshair", "Crisp vector reticle (Cross, Dot, Circle, Chevron)",
            ModuleCategory.PVP, false, false, 0.50, 0.50, HudAnchor.TOP_CENTER, 0, 0)
            .addSetting(ModuleSetting.choice("style", "Reticle Style", "cross", "cross", "dot", "circle", "chevron"))
            .addSetting(ModuleSetting.slider("size", "Arm Length", 4.0, 2.0, 12.0, 1.0))
            .addSetting(ModuleSetting.slider("gap", "Center Gap", 2.0, 0.0, 8.0, 1.0))
            .addSetting(ModuleSetting.toggle("outline", "Dark Outline", true))
            .addSetting(ModuleSetting.toggle("dynamic_target", "Highlight on Entity", true)));

        add(new ShifterModule("freelook", "360° Freelook", "Hold Left Alt to orbit camera without turning your body",
            ModuleCategory.UTILITY, false, false, 0.50, 0.50, HudAnchor.TOP_CENTER, 0, 0)
            .addSetting(ModuleSetting.toggle("hold_mode", "Hold Key Mode", true))
            .addSetting(ModuleSetting.toggle("invert_pitch", "Invert Vertical", false)));

        add(new ShifterModule("timechanger", "Time & Weather", "Client-side Day / Sunset / Midnight & Clear Sky override",
            ModuleCategory.RENDER, false, false, 0.50, 0.50, HudAnchor.TOP_CENTER, 0, 0)
            .addSetting(ModuleSetting.choice("time_preset", "Sky Time", "sunset", "day", "noon", "sunset", "midnight"))
            .addSetting(ModuleSetting.toggle("clear_weather", "Force Clear Weather", true)));
    }

    private void add(ShifterModule m) {
        modules.put(m.id, m);
    }

    public Collection<ShifterModule> all() {
        return Collections.unmodifiableCollection(modules.values());
    }

    public ShifterModule get(String id) {
        return modules.get(id);
    }

    public List<ShifterModule> hudModules() {
        List<ShifterModule> out = new ArrayList<>();
        for (ShifterModule m : modules.values()) {
            if (m.hasHudWidget) out.add(m);
        }
        return out;
    }

    public List<ShifterModule> filter(ModuleCategory category, String search) {
        List<ShifterModule> out = new ArrayList<>();
        for (ShifterModule m : modules.values()) {
            if (category != null && m.category != category) continue;
            if (!m.matchesSearch(search)) continue;
            out.add(m);
        }
        return out;
    }

    public void applyPreset(String presetName) {
        Set<String> active = ProfilePresets.getPresetModules(presetName);
        if (active == null) return;
        for (ShifterModule m : modules.values()) {
            m.enabled = active.contains(m.id);
        }
    }

    public void resetAllLayouts() {
        for (ShifterModule m : modules.values()) {
            m.resetLayout();
        }
    }
}
