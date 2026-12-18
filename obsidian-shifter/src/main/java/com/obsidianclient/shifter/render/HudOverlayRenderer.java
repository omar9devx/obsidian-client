package com.obsidianclient.shifter.render;

import com.obsidianclient.shifter.ShifterClient;
import com.obsidianclient.shifter.core.*;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.core.BlockPos;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.phys.HitResult;

import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.Collection;
import java.util.Locale;

/**
 * High-FPS in-game HUD renderer for all 20 ObsidianShifter modules.
 * Renders real live Minecraft data (armor durability icons, active potion timers,
 * dynamic scrolling compass, LMB/RMB keystrokes with CPS, 1% Low FPS, Reach/Combo,
 * and 4-style custom vector crosshairs) with zero blur overhead.
 */
public final class HudOverlayRenderer {
    private static final DateTimeFormatter CLOCK_24 = DateTimeFormatter.ofPattern("HH:mm");
    private static final DateTimeFormatter CLOCK_12 = DateTimeFormatter.ofPattern("hh:mm a");
    private static final String[] COMPASS_POINTS = {"S", "SW", "W", "NW", "N", "NE", "E", "SE"};

    private HudOverlayRenderer() {}

    public static void render(GuiGraphics g, Minecraft mc) {
        ShifterClient client = ShifterClient.get();
        client.fps().recordFrame();
        ShifterConfig cfg = client.config();
        if (!cfg.enabled || mc.player == null) return;
        if (cfg.hideInF3 && mc.getDebugOverlay().showDebugScreen()) return;

        int sw = mc.getWindow().getGuiScaledWidth();
        int sh = mc.getWindow().getGuiScaledHeight();
        int bg = cfg.hudBackgroundArgb();
        int accent = cfg.accentArgb();
        int border = CarbonTheme.BORDER_SUBTLE;
        Font font = mc.font;

        for (ShifterModule m : cfg.registry.hudModules()) {
            if (!m.enabled) continue;
            HudRect rect = HudLayoutEngine.resolveRect(m.x, m.y, m.defaultWidth, m.defaultHeight, m.scale, sw, sh);
            int widgetBg = m.showBackground ? bg : 0x00000000;
            renderWidget(g, font, mc, client, m, rect, widgetBg, border, accent, cfg.showBorder && m.showBackground);
        }

        if (client.isModuleEnabled("crosshair")) {
            ShifterModule ch = cfg.registry.get("crosshair");
            renderCustomCrosshair(g, mc, sw / 2, sh / 2, accent, ch);
        }
    }

    public static void renderWidget(
        GuiGraphics g, Font font, Minecraft mc, ShifterClient client,
        ShifterModule m, HudRect rect, int bg, int border, int accent, boolean showBorder
    ) {
        long nowMs = System.currentTimeMillis();
        switch (m.id) {
            case "fps" -> {
                int liveFps = mc.getFps();
                boolean showLow = m.boolSetting("show_low", true);
                int low1 = client.fps().getOnePercentLowFps();
                String style = m.stringSetting("style", "pill");
                String txt = showLow && low1 > 0 ? (liveFps + " FPS | " + low1 + " 1%") : (liveFps + " FPS");
                if ("brackets".equals(style)) txt = "[" + txt + "]";
                int useBg = "minimal".equals(style) ? 0x00000000 : bg;
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, txt, useBg, border, accent, showBorder && useBg != 0);
            }
            case "cps" -> {
                int l = client.cps().getLeftCps();
                int r = client.cps().getRightCps();
                String sep = m.stringSetting("separator", "|");
                String txt = m.boolSetting("show_rmb", true) ? (l + " " + sep + " " + r + " CPS") : (l + " CPS");
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, txt, bg, border, CarbonTheme.TEXT_PRIMARY, showBorder);
            }
            case "keystrokes" -> renderKeystrokes(g, font, mc, client, m, rect, bg, border, accent, showBorder);
            case "coords" -> renderCoords(g, font, mc, m, rect, bg, border, accent, showBorder);
            case "direction" -> renderCompass(g, font, mc, m, rect, bg, border, accent, showBorder);
            case "ping" -> {
                int ms = readPing(mc);
                boolean colorCoded = m.boolSetting("color_coded", true);
                int col = !colorCoded ? CarbonTheme.TEXT_PRIMARY
                    : (ms < 80 ? CarbonTheme.STATUS_GOOD : (ms < 160 ? CarbonTheme.STATUS_WARN : CarbonTheme.STATUS_DANGER));
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, ms + " ms", bg, border, col, showBorder);
            }
            case "armor" -> renderArmor(g, font, mc, m, rect, bg, border, accent, showBorder);
            case "potions" -> renderPotions(g, font, mc, m, rect, bg, border, accent, showBorder);
            case "reach" -> {
                double reach = client.combat().getActiveReach(nowMs, m.doubleSetting("decay", 3.0));
                String txt = reach > 0.01 ? String.format(Locale.ROOT, "%.2f blocks", reach) : "0.00 blocks";
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, txt, bg, border, reach > 0.01 ? accent : CarbonTheme.TEXT_MUTED, showBorder);
            }
            case "combo" -> {
                int combo = client.combat().getActiveCombo(nowMs, m.doubleSetting("timeout", 3.5));
                String txt = combo > 0 ? (combo + " Combo") : "No Combo";
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, txt, bg, border, combo >= 3 ? accent : CarbonTheme.TEXT_PRIMARY, showBorder);
            }
            case "clock" -> {
                boolean fmt24 = m.boolSetting("format_24h", true);
                String timeStr = LocalTime.now().format(fmt24 ? CLOCK_24 : CLOCK_12);
                if (m.boolSetting("show_session", true)) {
                    long elapsedSec = Math.max(0L, (nowMs - client.sessionStartMs()) / 1000L);
                    long h = elapsedSec / 3600L;
                    long min = (elapsedSec % 3600L) / 60L;
                    timeStr = timeStr + " • " + String.format(Locale.ROOT, "%dh%02dm", h, min);
                }
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, timeStr, bg, border, CarbonTheme.TEXT_PRIMARY, showBorder);
            }
            case "server_ip" -> {
                String host = mc.getCurrentServer() != null ? mc.getCurrentServer().ip : "Singleplayer";
                if (m.boolSetting("hide_port", true) && host.endsWith(":25565")) {
                    host = host.substring(0, host.length() - 6);
                }
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, host, bg, border, CarbonTheme.TEXT_MUTED, showBorder);
            }
            case "memory" -> {
                Runtime rt = Runtime.getRuntime();
                long usedMb = (rt.totalMemory() - rt.freeMemory()) / (1024L * 1024L);
                long maxMb = Math.max(1L, rt.maxMemory() / (1024L * 1024L));
                int pct = (int) Math.min(100L, (usedMb * 100L) / maxMb);
                String txt = m.boolSetting("show_percent", true)
                    ? (usedMb + "/" + maxMb + " MB (" + pct + "%)")
                    : (usedMb + "/" + maxMb + " MB");
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, txt, bg, border, CarbonTheme.TEXT_PRIMARY, showBorder);
            }
            case "togglesprint" -> {
                if (!m.boolSetting("show_hud", true)) return;
                String txt = client.isSprintToggled() ? "[Sprint: ON]" : (client.isSneakToggled() ? "[Sneak: ON]" : "[Sprint: OFF]");
                int col = (client.isSprintToggled() || client.isSneakToggled()) ? accent : CarbonTheme.TEXT_MUTED;
                CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, rect.height, txt, bg, border, col, showBorder);
            }
            case "scoreboard" -> CarbonDraw.hudPill(g, font, rect.x, rect.y, rect.width, 20, "CLEAN SCOREBOARD", bg, border, CarbonTheme.TEXT_MUTED, showBorder);
        }
    }

    private static void renderKeystrokes(GuiGraphics g, Font font, Minecraft mc, ShifterClient client, ShifterModule m, HudRect r, int bg, int border, int accent, boolean showBorder) {
        int gap = 2;
        int keyW = Math.max(18, (r.width - gap * 2) / 3);
        int keyH = 22;
        boolean wDown = mc.options.keyUp.isDown();
        boolean aDown = mc.options.keyLeft.isDown();
        boolean sDown = mc.options.keyDown.isDown();
        boolean dDown = mc.options.keyRight.isDown();
        boolean spDown = mc.options.keyJump.isDown();
        boolean lDown = mc.options.keyAttack.isDown();
        boolean rDown = mc.options.keyUse.isDown();

        int y = r.y;
        drawKeyCap(g, font, r.x + keyW + gap, y, keyW, keyH, "W", wDown, bg, border, accent, showBorder);
        y += keyH + gap;
        drawKeyCap(g, font, r.x, y, keyW, keyH, "A", aDown, bg, border, accent, showBorder);
        drawKeyCap(g, font, r.x + keyW + gap, y, keyW, keyH, "S", sDown, bg, border, accent, showBorder);
        drawKeyCap(g, font, r.x + (keyW + gap) * 2, y, keyW, keyH, "D", dDown, bg, border, accent, showBorder);
        y += keyH + gap;

        if (m.boolSetting("show_mouse", true)) {
            int halfW = (r.width - gap) / 2;
            boolean showCps = m.boolSetting("show_cps", true);
            String lLabel = showCps ? ("LMB " + client.cps().getLeftCps()) : "LMB";
            String rLabel = showCps ? ("RMB " + client.cps().getRightCps()) : "RMB";
            drawKeyCap(g, font, r.x, y, halfW, 20, lLabel, lDown, bg, border, accent, showBorder);
            drawKeyCap(g, font, r.x + halfW + gap, y, r.width - halfW - gap, 20, rLabel, rDown, bg, border, accent, showBorder);
            y += 20 + gap;
        }
        if (m.boolSetting("show_space", true)) {
            drawKeyCap(g, font, r.x, y, r.width, 16, "SPACE", spDown, bg, border, accent, showBorder);
        }
    }

    private static void drawKeyCap(GuiGraphics g, Font font, int x, int y, int w, int h, String label, boolean pressed, int bg, int border, int accent, boolean showBorder) {
        int fill = pressed ? accent : bg;
        int txt = pressed ? CarbonTheme.ACCENT_TEXT : CarbonTheme.TEXT_PRIMARY;
        CarbonDraw.hudPill(g, font, x, y, w, h, label, fill, border, txt, showBorder);
    }

    private static void renderCoords(GuiGraphics g, Font font, Minecraft mc, ShifterModule m, HudRect r, int bg, int border, int accent, boolean showBorder) {
        if (mc.player == null) return;
        if (bg != 0) CarbonDraw.panel(g, r.x, r.y, r.width, r.height, bg, showBorder ? border : 0x00000000, false);
        int px = (int) Math.floor(mc.player.getX());
        int py = (int) Math.floor(mc.player.getY());
        int pz = (int) Math.floor(mc.player.getZ());
        int lineY = r.y + 5;
        g.drawString(font, "X " + px + "  Y " + py + "  Z " + pz, r.x + 6, lineY, CarbonTheme.TEXT_PRIMARY, false);
        lineY += 12;
        if (m.boolSetting("show_direction", true)) {
            String dir = mc.player.getDirection().getName().toUpperCase(Locale.ROOT);
            g.drawString(font, "FACING " + dir, r.x + 6, lineY, accent, false);
            lineY += 12;
        }
        if (m.boolSetting("show_biome", true) && mc.level != null) {
            BlockPos bp = mc.player.blockPosition();
            String biome = mc.level.getBiome(bp).unwrapKey().map(k -> k.location().getPath().replace('_', ' ')).orElse("unknown");
            g.drawString(font, "BIOME " + biome, r.x + 6, lineY, CarbonTheme.TEXT_MUTED, false);
            lineY += 12;
        }
        if (m.boolSetting("show_nether", false)) {
            g.drawString(font, "NETHER " + (px / 8) + ", " + (pz / 8), r.x + 6, lineY, CarbonTheme.STATUS_WARN, false);
        }
    }

    private static void renderCompass(GuiGraphics g, Font font, Minecraft mc, ShifterModule m, HudRect r, int bg, int border, int accent, boolean showBorder) {
        if (mc.player == null) return;
        if (bg != 0) CarbonDraw.panel(g, r.x, r.y, r.width, r.height, bg, showBorder ? border : 0x00000000, true);
        float yaw = ((mc.player.getYRot() % 360.0f) + 360.0f) % 360.0f;
        int idx = Math.round(yaw / 45.0f) % 8;
        String prev = COMPASS_POINTS[(idx + 7) % 8];
        String curr = COMPASS_POINTS[idx];
        String next = COMPASS_POINTS[(idx + 1) % 8];
        String deg = m.boolSetting("show_degrees", true) ? (" " + Math.round(yaw) + "°") : "";
        String line = prev + "  ·  " + curr + deg + "  ·  " + next;
        int tw = font.width(line);
        g.drawString(font, line, r.x + (r.width - tw) / 2, r.y + (r.height - font.lineHeight) / 2 + 1, accent, false);
        // Center indicator notch
        int cx = r.x + r.width / 2;
        g.fill(cx - 1, r.y, cx + 2, r.y + 2, accent);
    }

    private static void renderArmor(GuiGraphics g, Font font, Minecraft mc, ShifterModule m, HudRect r, int bg, int border, int accent, boolean showBorder) {
        if (mc.player == null) return;
        if (bg != 0) CarbonDraw.panel(g, r.x, r.y, r.width, r.height, bg, showBorder ? border : 0x00000000, false);
        int y = r.y + 4;
        boolean showPct = m.boolSetting("show_percent", true);
        // Helmet -> Boots (indices 3 down to 0)
        for (int i = 3; i >= 0; i--) {
            ItemStack stack = mc.player.getInventory().getArmor(i);
            if (stack.isEmpty()) continue;
            drawItemDurabilityRow(g, font, stack, r.x + 4, y, showPct, accent);
            y += 18;
        }
        if (m.boolSetting("show_mainhand", true)) {
            ItemStack hand = mc.player.getMainHandItem();
            if (!hand.isEmpty()) {
                drawItemDurabilityRow(g, font, hand, r.x + 4, y, showPct, accent);
            }
        }
    }

    private static void drawItemDurabilityRow(GuiGraphics g, Font font, ItemStack stack, int x, int y, boolean showPct, int accent) {
        g.renderItem(stack, x, y);
        if (showPct && stack.isDamageableItem()) {
            int max = Math.max(1, stack.getMaxDamage());
            int rem = Math.max(0, max - stack.getDamageValue());
            int pct = (rem * 100) / max;
            int col = pct > 50 ? accent : (pct > 20 ? CarbonTheme.STATUS_WARN : CarbonTheme.STATUS_DANGER);
            g.drawString(font, pct + "%", x + 20, y + 4, col, false);
        } else if (stack.getCount() > 1) {
            g.drawString(font, "x" + stack.getCount(), x + 20, y + 4, CarbonTheme.TEXT_PRIMARY, false);
        }
    }

    private static void renderPotions(GuiGraphics g, Font font, Minecraft mc, ShifterModule m, HudRect r, int bg, int border, int accent, boolean showBorder) {
        if (mc.player == null) return;
        Collection<MobEffectInstance> effects = mc.player.getActiveEffects();
        if (effects.isEmpty()) return;
        int rowH = 14;
        int totalH = Math.max(20, effects.size() * rowH + 8);
        if (bg != 0) CarbonDraw.panel(g, r.x, r.y, r.width, totalH, bg, showBorder ? border : 0x00000000, false);
        int y = r.y + 4;
        boolean showTimers = m.boolSetting("show_timers", true);
        boolean showAmp = m.boolSetting("show_amplifier", true);
        for (MobEffectInstance inst : effects) {
            String name = inst.getEffect().value().getDisplayName().getString();
            if (showAmp && inst.getAmplifier() > 0) {
                name = name + " " + toRoman(inst.getAmplifier() + 1);
            }
            if (showTimers) {
                int sec = Math.max(0, inst.getDuration() / 20);
                name = name + " " + (sec / 60) + ":" + String.format(Locale.ROOT, "%02d", sec % 60);
            }
            g.drawString(font, name, r.x + 6, y, accent, false);
            y += rowH;
        }
    }

    private static void renderCustomCrosshair(GuiGraphics g, Minecraft mc, int cx, int cy, int accent, ShifterModule ch) {
        String style = ch != null ? ch.stringSetting("style", "cross") : "cross";
        int size = ch != null ? (int) Math.round(ch.doubleSetting("size", 4.0)) : 4;
        int gap = ch != null ? (int) Math.round(ch.doubleSetting("gap", 2.0)) : 2;
        boolean outline = ch == null || ch.boolSetting("outline", true);
        boolean dynTarget = ch != null && ch.boolSetting("dynamic_target", true);

        int col = accent;
        if (dynTarget && mc.hitResult != null && mc.hitResult.getType() == HitResult.Type.ENTITY) {
            col = CarbonTheme.STATUS_DANGER;
        }

        switch (style) {
            case "dot" -> {
                if (outline) g.fill(cx - 2, cy - 2, cx + 3, cy + 3, 0xCC000000);
                g.fill(cx - 1, cy - 1, cx + 2, cy + 2, col);
            }
            case "circle" -> {
                int r = Math.max(3, size);
                for (int dx = -r; dx <= r; dx++) {
                    int dy = (int) Math.round(Math.sqrt(r * r - dx * dx));
                    g.fill(cx + dx, cy + dy, cx + dx + 1, cy + dy + 1, col);
                    g.fill(cx + dx, cy - dy, cx + dx + 1, cy - dy + 1, col);
                }
                g.fill(cx, cy, cx + 1, cy + 1, CarbonTheme.TEXT_PRIMARY);
            }
            case "chevron" -> {
                for (int i = 0; i <= size; i++) {
                    g.fill(cx - i, cy + i, cx - i + 1, cy + i + 1, col);
                    g.fill(cx + i, cy + i, cx + i + 1, cy + i + 1, col);
                }
            }
            default -> { // cross
                if (outline) {
                    g.fill(cx - gap - size - 1, cy - 1, cx - gap + 1, cy + 2, 0xAA000000);
                    g.fill(cx + gap, cy - 1, cx + gap + size + 2, cy + 2, 0xAA000000);
                    g.fill(cx - 1, cy - gap - size - 1, cx + 2, cy - gap + 1, 0xAA000000);
                    g.fill(cx - 1, cy + gap, cx + 2, cy + gap + size + 2, 0xAA000000);
                }
                g.fill(cx - gap - size, cy, cx - gap, cy + 1, col);
                g.fill(cx + gap + 1, cy, cx + gap + size + 1, cy + 1, col);
                g.fill(cx, cy - gap - size, cx + 1, cy - gap, col);
                g.fill(cx, cy + gap + 1, cx + 1, cy + gap + size + 1, col);
                g.fill(cx, cy, cx + 1, cy + 1, CarbonTheme.TEXT_PRIMARY);
            }
        }
    }

    private static String toRoman(int n) {
        return switch (n) {
            case 1 -> "I";
            case 2 -> "II";
            case 3 -> "III";
            case 4 -> "IV";
            case 5 -> "V";
            default -> String.valueOf(n);
        };
    }

    private static int readPing(Minecraft mc) {
        if (mc.player == null || mc.getConnection() == null) return 0;
        PlayerInfo info = mc.getConnection().getPlayerInfo(mc.player.getUUID());
        return info != null ? info.getLatency() : 0;
    }
}
