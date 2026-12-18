package com.obsidianclient.shifter.render;

import com.obsidianclient.shifter.ShifterClient;
import com.obsidianclient.shifter.core.*;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

import java.util.List;
import java.util.Locale;

/**
 * ObsidianShifter v2.5 Carbon Studio Right-Shift Menu.
 * Features:
 * - Left sidebar with Category tabs, 6 Curated Presets, and Edit HUD CTA
 * - Live instant module search bar
 * - 2-column Carbon Studio Module Cards with Acid Lime toggle + Settings Gear
 * - Built-in Per-Module Settings Drawer (Toggle, Slider, Choice, HUD Scale, Show Background, Reset)
 */
public final class ShifterMenuScreen extends Screen {
    private static final int MODAL_W = 580;
    private static final int MODAL_H = 368;
    private static final int SIDEBAR_W = 136;

    private ModuleCategory selectedCategory = null;
    private ShifterModule editingModule = null;
    private EditBox searchBox;
    private int scrollOffset = 0;

    public ShifterMenuScreen() {
        this(null);
    }

    public ShifterMenuScreen(ShifterModule openSettingsFor) {
        super(Component.literal("ObsidianShifter"));
        this.editingModule = openSettingsFor;
    }

    @Override
    protected void init() {
        int left = (this.width - MODAL_W) / 2;
        int top = (this.height - MODAL_H) / 2;
        this.searchBox = new EditBox(
            this.font,
            left + SIDEBAR_W + 14,
            top + 14,
            240,
            20,
            Component.literal("Search modules...")
        );
        this.searchBox.setHint(Component.literal("Search 20 modules..."));
        this.addRenderableWidget(this.searchBox);
    }

    @Override
    public void render(GuiGraphics g, int mouseX, int mouseY, float partialTick) {
        g.fill(0, 0, this.width, this.height, 0xA6050608);

        int left = (this.width - MODAL_W) / 2;
        int top = (this.height - MODAL_H) / 2;
        ShifterConfig cfg = ShifterClient.get().config();
        int accent = cfg.accentArgb();

        // Main Carbon Studio Shell + Sidebar
        CarbonDraw.panel(g, left, top, MODAL_W, MODAL_H, CarbonTheme.BG_VOID, CarbonTheme.BORDER_SUBTLE, true);
        CarbonDraw.panel(g, left, top, SIDEBAR_W, MODAL_H, CarbonTheme.BG_SHELL, CarbonTheme.BORDER_SUBTLE, false);

        // Brand Header
        g.fill(left + 12, top + 15, left + 18, top + 21, accent);
        g.drawString(this.font, "SHIFTER", left + 24, top + 14, CarbonTheme.TEXT_PRIMARY, false);
        g.drawString(this.font, "v2.5 CARBON", left + 24, top + 25, CarbonTheme.TEXT_SUBTLE, false);

        // Categories
        renderCatButton(g, left + 10, top + 46, SIDEBAR_W - 20, 20, "All (20)", selectedCategory == null && editingModule == null, mouseX, mouseY, accent);
        int cy = top + 68;
        for (ModuleCategory cat : ModuleCategory.values()) {
            renderCatButton(g, left + 10, cy, SIDEBAR_W - 20, 20, cat.displayName(), selectedCategory == cat && editingModule == null, mouseX, mouseY, accent);
            cy += 22;
        }

        // 6 Curated Presets
        g.drawString(this.font, "PROFILES", left + 12, top + 166, CarbonTheme.TEXT_SUBTLE, false);
        int py = top + 180;
        for (String preset : ProfilePresets.presetNames()) {
            boolean isCur = preset.equalsIgnoreCase(cfg.activeProfile);
            boolean hov = inBox(mouseX, mouseY, left + 10, py, SIDEBAR_W - 20, 18);
            CarbonDraw.button(g, this.font, left + 10, py, SIDEBAR_W - 20, 18, preset.toUpperCase(Locale.ROOT), isCur, hov, accent);
            py += 21;
        }

        // Bottom Edit HUD CTA
        boolean editHov = inBox(mouseX, mouseY, left + 10, top + MODAL_H - 34, SIDEBAR_W - 20, 24);
        CarbonDraw.button(g, this.font, left + 10, top + MODAL_H - 34, SIDEBAR_W - 20, 24, "EDIT HUD", true, editHov, accent);

        if (editingModule != null) {
            if (this.searchBox != null) this.searchBox.visible = false;
            renderSettingsDrawer(g, left + SIDEBAR_W + 14, top + 14, MODAL_W - SIDEBAR_W - 28, MODAL_H - 28, mouseX, mouseY, accent);
        } else {
            if (this.searchBox != null) this.searchBox.visible = true;
            renderModuleGrid(g, left, top, mouseX, mouseY, cfg, accent);
        }

        super.render(g, mouseX, mouseY, partialTick);
    }

    private void renderModuleGrid(GuiGraphics g, int left, int top, int mouseX, int mouseY, ShifterConfig cfg, int accent) {
        String query = this.searchBox != null ? this.searchBox.getValue() : "";
        List<ShifterModule> list = cfg.registry.filter(selectedCategory, query);
        int gridX = left + SIDEBAR_W + 14;
        int gridY = top + 46;
        int cardW = (MODAL_W - SIDEBAR_W - 36) / 2;
        int cardH = 54;
        int gap = 8;

        for (int i = 0; i < list.size(); i++) {
            int col = i % 2;
            int row = i / 2;
            int x = gridX + col * (cardW + gap);
            int y = gridY + row * (cardH + gap) - scrollOffset;
            if (y + cardH < top + 44 || y > top + MODAL_H - 10) continue;

            ShifterModule m = list.get(i);
            boolean hov = inBox(mouseX, mouseY, x, y, cardW, cardH);
            CarbonDraw.card(g, x, y, cardW, cardH, m.enabled, hov);
            g.drawString(this.font, m.name, x + 10, y + 9, CarbonTheme.TEXT_PRIMARY, false);
            g.drawString(this.font, m.category.displayName(), x + 10, y + 23, CarbonTheme.TEXT_MUTED, false);

            // Settings gear button
            int gearX = x + cardW - 64;
            int gearY = y + 17;
            boolean gearHov = inBox(mouseX, mouseY, gearX, gearY, 20, 18);
            CarbonDraw.button(g, this.font, gearX, gearY, 20, 18, "⚙", false, gearHov, accent);

            // Acid Lime Toggle Pill
            CarbonDraw.togglePill(g, x + cardW - 38, y + 19, m.enabled, accent);
        }
    }

    private void renderSettingsDrawer(GuiGraphics g, int x, int y, int w, int h, int mouseX, int mouseY, int accent) {
        ShifterModule m = editingModule;
        CarbonDraw.panel(g, x, y, w, h, CarbonTheme.BG_CARD, CarbonTheme.BORDER_SUBTLE, true);

        // Header bar: Back + Title + Reset
        CarbonDraw.button(g, this.font, x + 12, y + 10, 56, 20, "< BACK", false, inBox(mouseX, mouseY, x + 12, y + 10, 56, 20), accent);
        g.drawString(this.font, m.name + " Settings", x + 78, y + 16, CarbonTheme.TEXT_PRIMARY, false);
        CarbonDraw.button(g, this.font, x + w - 76, y + 10, 64, 20, "RESET", false, inBox(mouseX, mouseY, x + w - 76, y + 10, 64, 20), accent);
        g.drawString(this.font, m.description, x + 14, y + 38, CarbonTheme.TEXT_MUTED, false);

        int ry = y + 60;
        // Master Enabled Row
        g.drawString(this.font, "Module Enabled", x + 14, ry + 4, CarbonTheme.TEXT_PRIMARY, false);
        CarbonDraw.togglePill(g, x + w - 42, ry + 2, m.enabled, accent);
        ry += 28;

        if (m.hasHudWidget) {
            g.drawString(this.font, "Show HUD Background", x + 14, ry + 4, CarbonTheme.TEXT_PRIMARY, false);
            CarbonDraw.togglePill(g, x + w - 42, ry + 2, m.showBackground, accent);
            ry += 28;

            g.drawString(this.font, String.format(Locale.ROOT, "HUD Scale: %.1fx", m.scale), x + 14, ry + 4, CarbonTheme.TEXT_PRIMARY, false);
            CarbonDraw.button(g, this.font, x + w - 74, ry, 28, 18, "-", false, inBox(mouseX, mouseY, x + w - 74, ry, 28, 18), accent);
            CarbonDraw.button(g, this.font, x + w - 42, ry, 28, 18, "+", false, inBox(mouseX, mouseY, x + w - 42, ry, 28, 18), accent);
            ry += 28;
        }

        // Per-Module Typed Settings
        for (ModuleSetting s : m.settings()) {
            if (ry > y + h - 24) break;
            g.drawString(this.font, s.label, x + 14, ry + 4, CarbonTheme.TEXT_PRIMARY, false);
            switch (s.kind) {
                case TOGGLE -> CarbonDraw.togglePill(g, x + w - 42, ry + 2, s.asBool(), accent);
                case CHOICE, KEYBIND -> {
                    String val = s.asString().toUpperCase(Locale.ROOT);
                    CarbonDraw.button(g, this.font, x + w - 96, ry, 82, 18, val, false, inBox(mouseX, mouseY, x + w - 96, ry, 82, 18), accent);
                }
                case SLIDER -> {
                    String val = String.format(Locale.ROOT, "%.1f", s.asDouble());
                    g.drawString(this.font, val, x + w - 112, ry + 4, accent, false);
                    CarbonDraw.button(g, this.font, x + w - 74, ry, 28, 18, "-", false, inBox(mouseX, mouseY, x + w - 74, ry, 28, 18), accent);
                    CarbonDraw.button(g, this.font, x + w - 42, ry, 28, 18, "+", false, inBox(mouseX, mouseY, x + w - 42, ry, 28, 18), accent);
                }
            }
            ry += 26;
        }
    }

    @Override
    public boolean mouseClicked(double mouseX, double mouseY, int button) {
        int left = (this.width - MODAL_W) / 2;
        int top = (this.height - MODAL_H) / 2;
        ShifterClient client = ShifterClient.get();
        ShifterConfig cfg = client.config();

        // Sidebar: Categories
        if (inBox(mouseX, mouseY, left + 10, top + 46, SIDEBAR_W - 20, 20)) {
            selectedCategory = null;
            editingModule = null;
            scrollOffset = 0;
            return true;
        }
        int cy = top + 68;
        for (ModuleCategory cat : ModuleCategory.values()) {
            if (inBox(mouseX, mouseY, left + 10, cy, SIDEBAR_W - 20, 20)) {
                selectedCategory = cat;
                editingModule = null;
                scrollOffset = 0;
                return true;
            }
            cy += 22;
        }

        // Sidebar: 6 Presets
        int py = top + 180;
        for (String preset : ProfilePresets.presetNames()) {
            if (inBox(mouseX, mouseY, left + 10, py, SIDEBAR_W - 20, 18)) {
                cfg.activeProfile = preset;
                cfg.registry.applyPreset(preset);
                editingModule = null;
                client.saveConfig();
                return true;
            }
            py += 21;
        }

        // Sidebar: Edit HUD
        if (inBox(mouseX, mouseY, left + 10, top + MODAL_H - 34, SIDEBAR_W - 20, 24)) {
            if (this.minecraft != null) this.minecraft.setScreen(new HudEditorScreen(this));
            return true;
        }

        if (editingModule != null) {
            return handleDrawerClick(mouseX, mouseY, left + SIDEBAR_W + 14, top + 14, MODAL_W - SIDEBAR_W - 28, client);
        }

        // Module Cards click -> Gear opens Settings Drawer, card toggles module
        String query = this.searchBox != null ? this.searchBox.getValue() : "";
        List<ShifterModule> list = cfg.registry.filter(selectedCategory, query);
        int gridX = left + SIDEBAR_W + 14;
        int gridY = top + 46;
        int cardW = (MODAL_W - SIDEBAR_W - 36) / 2;
        int cardH = 54;
        int gap = 8;
        for (int i = 0; i < list.size(); i++) {
            int col = i % 2;
            int row = i / 2;
            int x = gridX + col * (cardW + gap);
            int y = gridY + row * (cardH + gap) - scrollOffset;
            if (inBox(mouseX, mouseY, x, y, cardW, cardH)) {
                ShifterModule m = list.get(i);
                int gearX = x + cardW - 64;
                int gearY = y + 17;
                if (inBox(mouseX, mouseY, gearX, gearY, 20, 18) || button == 1) {
                    editingModule = m;
                } else {
                    m.enabled = !m.enabled;
                    cfg.activeProfile = "custom";
                    client.saveConfig();
                }
                return true;
            }
        }
        return super.mouseClicked(mouseX, mouseY, button);
    }

    private boolean handleDrawerClick(double mx, double my, int x, int y, int w, ShifterClient client) {
        ShifterModule m = editingModule;
        if (inBox(mx, my, x + 12, y + 10, 56, 20)) {
            editingModule = null;
            return true;
        }
        if (inBox(mx, my, x + w - 76, y + 10, 64, 20)) {
            m.resetLayout();
            m.resetSettings();
            client.saveConfig();
            return true;
        }
        int ry = y + 60;
        if (inBox(mx, my, x + w - 42, ry, 28, 18)) {
            m.enabled = !m.enabled;
            client.saveConfig();
            return true;
        }
        ry += 28;
        if (m.hasHudWidget) {
            if (inBox(mx, my, x + w - 42, ry, 28, 18)) {
                m.showBackground = !m.showBackground;
                client.saveConfig();
                return true;
            }
            ry += 28;
            if (inBox(mx, my, x + w - 74, ry, 28, 18)) {
                m.scale = HudLayoutEngine.clampScale(m.scale - 0.1f);
                client.saveConfig();
                return true;
            }
            if (inBox(mx, my, x + w - 42, ry, 28, 18)) {
                m.scale = HudLayoutEngine.clampScale(m.scale + 0.1f);
                client.saveConfig();
                return true;
            }
            ry += 28;
        }
        for (ModuleSetting s : m.settings()) {
            switch (s.kind) {
                case TOGGLE -> {
                    if (inBox(mx, my, x + w - 42, ry, 28, 18)) {
                        s.setBool(!s.asBool());
                        client.saveConfig();
                        return true;
                    }
                }
                case CHOICE -> {
                    if (inBox(mx, my, x + w - 96, ry, 82, 18)) {
                        s.cycleChoice();
                        client.saveConfig();
                        return true;
                    }
                }
                case SLIDER -> {
                    if (inBox(mx, my, x + w - 74, ry, 28, 18)) {
                        s.setDouble(s.asDouble() - s.step);
                        client.saveConfig();
                        return true;
                    }
                    if (inBox(mx, my, x + w - 42, ry, 28, 18)) {
                        s.setDouble(s.asDouble() + s.step);
                        client.saveConfig();
                        return true;
                    }
                }
                default -> {}
            }
            ry += 26;
        }
        return false;
    }

    @Override
    public boolean mouseScrolled(double mouseX, double mouseY, double scrollX, double scrollY) {
        if (editingModule == null) {
            scrollOffset = Math.max(0, scrollOffset - (int) (scrollY * 26));
        }
        return true;
    }

    @Override
    public void onClose() {
        ShifterClient.get().saveConfig();
        super.onClose();
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }

    private void renderCatButton(GuiGraphics g, int x, int y, int w, int h, String label, boolean active, int mx, int my, int accent) {
        boolean hov = inBox(mx, my, x, y, w, h);
        int bg = active ? CarbonTheme.ACCENT_DIM : (hov ? CarbonTheme.BG_CARD_HOVER : 0x00000000);
        int txt = active ? accent : CarbonTheme.TEXT_MUTED;
        if (bg != 0) g.fill(x, y, x + w, y + h, bg);
        if (active) g.fill(x, y + 3, x + 2, y + h - 3, accent);
        g.drawString(this.font, label, x + 8, y + (h - this.font.lineHeight) / 2 + 1, txt, false);
    }

    private static boolean inBox(double mx, double my, int x, int y, int w, int h) {
        return mx >= x && mx <= x + w && my >= y && my <= y + h;
    }
}
