package com.obsidianclient.shifter.core;

/**
 * Carbon Studio design tokens for ObsidianShifter.
 * Zero purple/violet hexes, zero GPU blur passes, crisp 1px specular top hairlines.
 */
public final class CarbonTheme {
    private CarbonTheme() {}

    // Core Carbon Surfaces (ARGB)
    public static final int BG_VOID       = 0xFF0B0C0E;
    public static final int BG_SHELL      = 0xFF101114;
    public static final int BG_CARD       = 0xFF14161A;
    public static final int BG_CARD_HOVER = 0xFF1A1D23;
    public static final int BG_ELEVATED   = 0xFF1C2026;

    // Acid Lime Accent
    public static final int ACCENT        = 0xFFC8F560;
    public static final int ACCENT_BRIGHT = 0xFFD6FA82;
    public static final int ACCENT_DIM    = 0x33C8F560;
    public static final int ACCENT_TEXT   = 0xFF0B0C0E;

    // Typography
    public static final int TEXT_PRIMARY  = 0xFFF2F4F8;
    public static final int TEXT_MUTED    = 0xFF9AA3B2;
    public static final int TEXT_SUBTLE   = 0xFF6B7280;

    // Hairlines & Borders
    public static final int BORDER_SUBTLE = 0x1FFFFFFF;
    public static final int BORDER_ACTIVE = 0x66C8F560;
    public static final int TOP_SPECULAR  = 0x22FFFFFF;

    // Semantic Status
    public static final int STATUS_GOOD   = 0xFF4ADE80;
    public static final int STATUS_WARN   = 0xFFFBBF24;
    public static final int STATUS_DANGER = 0xFFF87171;

    // Default Accent Swatches (Zero Purple/Violet)
    public static final String[] ACCENT_SWATCHES = {
        "#C8F560", "#D6FA82", "#38BDF8", "#4ADE80", "#FBBF24", "#F87171", "#F2F4F8"
    };

    public static int withAlpha(int rgbOrArgb, float alpha01) {
        int a = Math.max(0, Math.min(255, Math.round(alpha01 * 255.0f)));
        return (a << 24) | (rgbOrArgb & 0x00FFFFFF);
    }

    public static int parseHexColor(String hex, int fallback) {
        if (hex == null) return fallback;
        String clean = hex.trim();
        if (clean.startsWith("#")) clean = clean.substring(1);
        try {
            if (clean.length() == 6) {
                return 0xFF000000 | Integer.parseInt(clean, 16);
            }
            if (clean.length() == 8) {
                return (int) Long.parseLong(clean, 16);
            }
        } catch (NumberFormatException ignored) {}
        return fallback;
    }

    public static String toHexRgb(int argb) {
        return String.format("#%06X", argb & 0x00FFFFFF);
    }
}
