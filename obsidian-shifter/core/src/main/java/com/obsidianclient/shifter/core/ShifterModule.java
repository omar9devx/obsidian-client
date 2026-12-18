package com.obsidianclient.shifter.core;

import java.util.*;

/**
 * Descriptor + mutable runtime state + typed per-module settings for ObsidianShifter.
 */
public final class ShifterModule {
    public final String id;
    public final String name;
    public final String description;
    public final ModuleCategory category;
    public final boolean hasHudWidget;
    public final int defaultWidth;
    public final int defaultHeight;
    public final double defaultX;
    public final double defaultY;
    public final HudAnchor defaultAnchor;

    public boolean enabled;
    public double x;
    public double y;
    public HudAnchor anchor;
    public float scale;
    public boolean showBackground;
    private final Map<String, ModuleSetting> settings = new LinkedHashMap<>();

    public ShifterModule(
        String id, String name, String description,
        ModuleCategory category, boolean hasHudWidget,
        boolean defaultEnabled,
        double defaultX, double defaultY, HudAnchor defaultAnchor,
        int defaultWidth, int defaultHeight
    ) {
        this.id = id;
        this.name = name;
        this.description = description;
        this.category = category;
        this.hasHudWidget = hasHudWidget;
        this.defaultWidth = defaultWidth;
        this.defaultHeight = defaultHeight;
        this.defaultX = defaultX;
        this.defaultY = defaultY;
        this.defaultAnchor = defaultAnchor;
        this.enabled = defaultEnabled;
        this.x = defaultX;
        this.y = defaultY;
        this.anchor = defaultAnchor;
        this.scale = 1.0f;
        this.showBackground = true;
    }

    public ShifterModule addSetting(ModuleSetting setting) {
        settings.put(setting.key, setting);
        return this;
    }

    public Collection<ModuleSetting> settings() {
        return Collections.unmodifiableCollection(settings.values());
    }

    public ModuleSetting setting(String key) {
        return settings.get(key);
    }

    public boolean boolSetting(String key, boolean fallback) {
        ModuleSetting s = settings.get(key);
        return s != null ? s.asBool() : fallback;
    }

    public double doubleSetting(String key, double fallback) {
        ModuleSetting s = settings.get(key);
        return s != null ? s.asDouble() : fallback;
    }

    public String stringSetting(String key, String fallback) {
        ModuleSetting s = settings.get(key);
        return s != null ? s.asString() : fallback;
    }

    public void resetLayout() {
        this.x = this.defaultX;
        this.y = this.defaultY;
        this.anchor = this.defaultAnchor;
        this.scale = 1.0f;
        this.showBackground = true;
    }

    public void resetSettings() {
        for (ModuleSetting s : settings.values()) {
            s.reset();
        }
    }

    public boolean matchesSearch(String query) {
        if (query == null || query.isBlank()) return true;
        String q = query.trim().toLowerCase();
        return id.toLowerCase().contains(q)
            || name.toLowerCase().contains(q)
            || description.toLowerCase().contains(q)
            || category.displayName().toLowerCase().contains(q);
    }
}
