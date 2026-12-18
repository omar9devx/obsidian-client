package com.obsidianclient.shifter.render;

import com.obsidianclient.shifter.ShifterClient;
import com.obsidianclient.shifter.core.*;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import org.lwjgl.glfw.GLFW;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Live Drag & Drop HUD Editor with:
 * - Subtle 16px Carbon grid overlay when GRID: ON
 * - Magnetic Acid Lime alignment guides (center X/Y + sibling edges)
 * - Mouse-wheel scaling (0.5x–2.5x)
 * - Arrow-key 1px micro-nudging for the selected widget
 * - Right-click any widget to jump straight into its Settings Drawer
 */
public final class HudEditorScreen extends Screen {
    private final Screen parent;
    private ShifterModule dragging = null;
    private ShifterModule selected = null;
    private int dragOffsetX = 0;
    private int dragOffsetY = 0;
    private int activeGuideX = -1;
    private int activeGuideY = -1;

    public HudEditorScreen(Screen parent) {
        super(Component.literal("ObsidianShifter HUD Editor"));
        this.parent = parent;
    }

    @Override
    public void render(GuiGraphics g, int mouseX, int mouseY, float partialTick) {
        g.fill(0, 0, this.width, this.height, 0x6607080B);
        ShifterClient client = ShifterClient.get();
        ShifterConfig cfg = client.config();
        int accent = cfg.accentArgb();

        // Subtle alignment grid when snapGrid is ON
        if (cfg.snapGrid) {
            int step = 24;
            for (int gx = step; gx < this.width; gx += step) {
                g.fill(gx, 0, gx + 1, this.height, 0x10FFFFFF);
            }
            for (int gy = step; gy < this.height; gy += step) {
                g.fill(0, gy, this.width, gy + 1, 0x10FFFFFF);
            }
        }

        // Magnetic alignment guides
        if (activeGuideX >= 0) g.fill(activeGuideX, 0, activeGuideX + 1, this.height, accent);
        if (activeGuideY >= 0) g.fill(0, activeGuideY, this.width, activeGuideY + 1, accent);

        for (ShifterModule m : cfg.registry.hudModules()) {
            if (!m.enabled) continue;
            HudRect rect = HudLayoutEngine.resolveRect(m.x, m.y, m.defaultWidth, m.defaultHeight, m.scale, this.width, this.height);
            int wBg = m.showBackground ? cfg.hudBackgroundArgb() : 0x00000000;
            HudOverlayRenderer.renderWidget(g, this.font, this.minecraft, client, m, rect, wBg, CarbonTheme.BORDER_SUBTLE, accent, cfg.showBorder && m.showBackground);
            boolean isSel = (m == dragging) || (m == selected) || rect.contains(mouseX, mouseY);
            int frameCol = isSel ? accent : CarbonTheme.BORDER_SUBTLE;
            g.fill(rect.x, rect.y, rect.right(), rect.y + 1, frameCol);
            g.fill(rect.x, rect.bottom() - 1, rect.right(), rect.bottom(), frameCol);
            g.fill(rect.x, rect.y, rect.x + 1, rect.bottom(), frameCol);
            g.fill(rect.right() - 1, rect.y, rect.right(), rect.bottom(), frameCol);
        }

        // Live selection readout pill at top
        if (selected != null) {
            HudRect sr = HudLayoutEngine.resolveRect(selected.x, selected.y, selected.defaultWidth, selected.defaultHeight, selected.scale, this.width, this.height);
            String info = String.format(Locale.ROOT, "%s  •  X:%d Y:%d  •  %.1fx  (Arrows: nudge, Right-Click: settings)", selected.name, sr.x, sr.y, selected.scale);
            int iw = this.font.width(info) + 18;
            CarbonDraw.hudPill(g, this.font, (this.width - iw) / 2, 10, iw, 20, info, CarbonTheme.BG_SHELL, CarbonTheme.BORDER_ACTIVE, accent, true);
        }

        // Bottom Floating Carbon Toolbar
        int barW = 290;
        int barH = 34;
        int bx = (this.width - barW) / 2;
        int by = this.height - barH - 14;
        CarbonDraw.panel(g, bx, by, barW, barH, CarbonTheme.BG_SHELL, CarbonTheme.BORDER_SUBTLE, true);
        CarbonDraw.button(g, this.font, bx + 8, by + 6, 86, 22, cfg.snapGrid ? "GRID: ON" : "GRID: OFF", false, inBox(mouseX, mouseY, bx + 8, by + 6, 86, 22), accent);
        CarbonDraw.button(g, this.font, bx + 100, by + 6, 88, 22, "RESET", false, inBox(mouseX, mouseY, bx + 100, by + 6, 88, 22), accent);
        CarbonDraw.button(g, this.font, bx + 194, by + 6, 88, 22, "DONE", true, inBox(mouseX, mouseY, bx + 194, by + 6, 88, 22), accent);

        super.render(g, mouseX, mouseY, partialTick);
    }

    @Override
    public boolean keyPressed(int keyCode, int scanCode, int modifiers) {
        if (selected != null) {
            int dx = 0, dy = 0;
            if (keyCode == GLFW.GLFW_KEY_LEFT) dx = -1;
            else if (keyCode == GLFW.GLFW_KEY_RIGHT) dx = 1;
            else if (keyCode == GLFW.GLFW_KEY_UP) dy = -1;
            else if (keyCode == GLFW.GLFW_KEY_DOWN) dy = 1;
            if (dx != 0 || dy != 0) {
                HudRect r = HudLayoutEngine.resolveRect(selected.x, selected.y, selected.defaultWidth, selected.defaultHeight, selected.scale, this.width, this.height);
                selected.x = HudLayoutEngine.toNormalized(Math.max(0, Math.min(this.width - r.width, r.x + dx)), this.width);
                selected.y = HudLayoutEngine.toNormalized(Math.max(0, Math.min(this.height - r.height, r.y + dy)), this.height);
                ShifterClient.get().saveConfig();
                return true;
            }
        }
        return super.keyPressed(keyCode, scanCode, modifiers);
    }

    @Override
    public boolean mouseClicked(double mouseX, double mouseY, int button) {
        ShifterClient client = ShifterClient.get();
        ShifterConfig cfg = client.config();
        int barW = 290;
        int barH = 34;
        int bx = (this.width - barW) / 2;
        int by = this.height - barH - 14;

        if (inBox(mouseX, mouseY, bx + 8, by + 6, 86, 22)) {
            cfg.snapGrid = !cfg.snapGrid;
            client.saveConfig();
            return true;
        }
        if (inBox(mouseX, mouseY, bx + 100, by + 6, 88, 22)) {
            cfg.registry.resetAllLayouts();
            client.saveConfig();
            return true;
        }
        if (inBox(mouseX, mouseY, bx + 194, by + 6, 88, 22)) {
            onClose();
            return true;
        }

        for (ShifterModule m : cfg.registry.hudModules()) {
            if (!m.enabled) continue;
            HudRect rect = HudLayoutEngine.resolveRect(m.x, m.y, m.defaultWidth, m.defaultHeight, m.scale, this.width, this.height);
            if (rect.contains(mouseX, mouseY)) {
                selected = m;
                if (button == 1 && this.minecraft != null) {
                    this.minecraft.setScreen(new ShifterMenuScreen(m));
                    return true;
                }
                dragging = m;
                dragOffsetX = (int) mouseX - rect.x;
                dragOffsetY = (int) mouseY - rect.y;
                return true;
            }
        }
        selected = null;
        return super.mouseClicked(mouseX, mouseY, button);
    }

    @Override
    public boolean mouseDragged(double mouseX, double mouseY, int button, double dx, double dy) {
        if (dragging != null) {
            ShifterConfig cfg = ShifterClient.get().config();
            HudRect cur = HudLayoutEngine.resolveRect(dragging.x, dragging.y, dragging.defaultWidth, dragging.defaultHeight, dragging.scale, this.width, this.height);
            List<HudRect> others = new ArrayList<>();
            for (ShifterModule m : cfg.registry.hudModules()) {
                if (!m.enabled || m == dragging) continue;
                others.add(HudLayoutEngine.resolveRect(m.x, m.y, m.defaultWidth, m.defaultHeight, m.scale, this.width, this.height));
            }
            HudLayoutEngine.SnapResult snap = HudLayoutEngine.snapDragPosition(
                (int) mouseX - dragOffsetX,
                (int) mouseY - dragOffsetY,
                cur.width, cur.height,
                this.width, this.height,
                cfg.snapGrid, cfg.gridSize,
                others
            );
            dragging.x = HudLayoutEngine.toNormalized(snap.x, this.width);
            dragging.y = HudLayoutEngine.toNormalized(snap.y, this.height);
            activeGuideX = snap.guideX;
            activeGuideY = snap.guideY;
            return true;
        }
        return super.mouseDragged(mouseX, mouseY, button, dx, dy);
    }

    @Override
    public boolean mouseReleased(double mouseX, double mouseY, int button) {
        if (dragging != null) {
            dragging = null;
            activeGuideX = -1;
            activeGuideY = -1;
            ShifterClient.get().saveConfig();
            return true;
        }
        return super.mouseReleased(mouseX, mouseY, button);
    }

    @Override
    public boolean mouseScrolled(double mouseX, double mouseY, double scrollX, double scrollY) {
        ShifterClient client = ShifterClient.get();
        ShifterConfig cfg = client.config();
        for (ShifterModule m : cfg.registry.hudModules()) {
            if (!m.enabled) continue;
            HudRect rect = HudLayoutEngine.resolveRect(m.x, m.y, m.defaultWidth, m.defaultHeight, m.scale, this.width, this.height);
            if (rect.contains(mouseX, mouseY)) {
                selected = m;
                m.scale = HudLayoutEngine.clampScale(m.scale + (scrollY > 0 ? 0.1f : -0.1f));
                client.saveConfig();
                return true;
            }
        }
        return super.mouseScrolled(mouseX, mouseY, scrollX, scrollY);
    }

    @Override
    public void onClose() {
        ShifterClient.get().saveConfig();
        if (this.minecraft != null) this.minecraft.setScreen(parent);
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }

    private static boolean inBox(double mx, double my, int x, int y, int w, int h) {
        return mx >= x && mx <= x + w && my >= y && my <= y + h;
    }
}
