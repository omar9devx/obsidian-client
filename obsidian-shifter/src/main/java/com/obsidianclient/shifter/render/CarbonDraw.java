package com.obsidianclient.shifter.render;

import com.obsidianclient.shifter.core.CarbonTheme;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphics;

/**
 * Zero-allocation Carbon Studio drawing primitives on top of native GuiGraphics / DrawContext.
 * No shader blur passes; crisp 1px borders and specular top hairlines for 120Hz+ fluidity.
 */
public final class CarbonDraw {
    private CarbonDraw() {}

    public static void panel(GuiGraphics g, int x, int y, int w, int h, int bg, int border, boolean specularTop) {
        g.fill(x, y, x + w, y + h, bg);
        // 1px outer border
        g.fill(x, y, x + w, y + 1, border);
        g.fill(x, y + h - 1, x + w, y + h, border);
        g.fill(x, y + 1, x + 1, y + h - 1, border);
        g.fill(x + w - 1, y + 1, x + w, y + h - 1, border);
        // Specular 1px top hairline
        if (specularTop && w > 4) {
            g.fill(x + 1, y + 1, x + w - 1, y + 2, CarbonTheme.TOP_SPECULAR);
        }
    }

    public static void card(GuiGraphics g, int x, int y, int w, int h, boolean active, boolean hovered) {
        int bg = hovered ? CarbonTheme.BG_CARD_HOVER : CarbonTheme.BG_CARD;
        int border = active ? CarbonTheme.BORDER_ACTIVE : CarbonTheme.BORDER_SUBTLE;
        panel(g, x, y, w, h, bg, border, true);
    }

    public static void togglePill(GuiGraphics g, int x, int y, boolean on, int accent) {
        int w = 28;
        int h = 14;
        int track = on ? accent : CarbonTheme.BG_ELEVATED;
        int border = on ? accent : CarbonTheme.BORDER_SUBTLE;
        panel(g, x, y, w, h, track, border, false);
        int knobX = on ? (x + w - 12) : (x + 2);
        int knobColor = on ? CarbonTheme.ACCENT_TEXT : CarbonTheme.TEXT_MUTED;
        g.fill(knobX, y + 2, knobX + 10, y + h - 2, knobColor);
    }

    public static void button(GuiGraphics g, Font font, int x, int y, int w, int h, String label, boolean primary, boolean hovered, int accent) {
        int bg = primary
            ? (hovered ? CarbonTheme.ACCENT_BRIGHT : accent)
            : (hovered ? CarbonTheme.BG_CARD_HOVER : CarbonTheme.BG_ELEVATED);
        int border = primary ? accent : CarbonTheme.BORDER_SUBTLE;
        int textCol = primary ? CarbonTheme.ACCENT_TEXT : CarbonTheme.TEXT_PRIMARY;
        panel(g, x, y, w, h, bg, border, !primary);
        int tw = font.width(label);
        g.drawString(font, label, x + (w - tw) / 2, y + (h - font.lineHeight) / 2 + 1, textCol, false);
    }

    public static void hudPill(GuiGraphics g, Font font, int x, int y, int w, int h, String text, int bg, int border, int textCol, boolean showBorder) {
        g.fill(x, y, x + w, y + h, bg);
        if (showBorder) {
            g.fill(x, y, x + w, y + 1, border);
            g.fill(x, y + h - 1, x + w, y + h, border);
            g.fill(x, y, x + 1, y + h, border);
            g.fill(x + w - 1, y, x + w, y + h, border);
        }
        int tw = font.width(text);
        g.drawString(font, text, x + (w - tw) / 2, y + (h - font.lineHeight) / 2 + 1, textCol, false);
    }
}
