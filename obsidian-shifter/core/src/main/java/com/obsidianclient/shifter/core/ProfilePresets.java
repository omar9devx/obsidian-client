package com.obsidianclient.shifter.core;

import java.util.*;

/**
 * 6 curated ObsidianShifter presets synced 1:1 with launcher/shifter_manager.py.
 */
public final class ProfilePresets {
    private static final Map<String, Set<String>> PRESETS = new LinkedHashMap<>();

    static {
        PRESETS.put("pvp", Set.of("fps", "cps", "keystrokes", "ping", "armor", "reach", "combo", "togglesprint", "zoom", "fullbright", "crosshair"));
        PRESETS.put("bedwars", Set.of("fps", "cps", "keystrokes", "ping", "armor", "potions", "direction", "togglesprint", "zoom", "fullbright", "freelook"));
        PRESETS.put("crystal", Set.of("fps", "cps", "ping", "armor", "potions", "combo", "scoreboard", "togglesprint", "fullbright", "crosshair"));
        PRESETS.put("fps", Set.of("fps", "memory", "fullbright", "togglesprint"));
        PRESETS.put("survival", Set.of("fps", "coords", "direction", "clock", "armor", "potions", "zoom", "fullbright", "timechanger"));
        PRESETS.put("minimal", Set.of("fps", "togglesprint", "zoom"));
    }

    private ProfilePresets() {}

    public static Set<String> getPresetModules(String name) {
        if (name == null) return null;
        return PRESETS.get(name.trim().toLowerCase(Locale.ROOT));
    }

    public static Set<String> presetNames() {
        return Collections.unmodifiableSet(PRESETS.keySet());
    }
}
