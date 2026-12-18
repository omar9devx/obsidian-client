package com.obsidianclient.shifter.core;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

/**
 * Dependency-free JVM verification harness for obsidian-shifter core.
 * Can be compiled & executed directly with `javac` + `java` in any JDK 17+ environment.
 */
public final class CoreSelfTest {
    private static int passed = 0;

    private static void check(boolean cond, String name) {
        if (!cond) throw new AssertionError("FAILED: " + name);
        passed++;
    }

    public static void main(String[] args) throws Exception {
        // 1. CarbonTheme invariants
        check(CarbonTheme.ACCENT == 0xFFC8F560, "Acid Lime accent");
        check("#C8F560".equals(CarbonTheme.toHexRgb(CarbonTheme.ACCENT)), "Hex format");
        for (String sw : CarbonTheme.ACCENT_SWATCHES) {
            check(!sw.equalsIgnoreCase("#9161FF"), "Zero purple swatch: " + sw);
        }

        // 2. ModuleRegistry has all 20 flagship modules + 6 presets
        ModuleRegistry reg = new ModuleRegistry();
        check(reg.all().size() == 20, "20 flagship modules registered");
        check(ProfilePresets.presetNames().size() == 6, "6 curated presets");
        check(reg.get("crosshair").setting("style") != null, "Crosshair style setting");
        check(reg.get("fps").setting("show_low") != null, "FPS 1% low setting");
        check(reg.get("direction") != null, "Compass HUD registered");
        check(reg.get("reach") != null && reg.get("combo") != null, "PvP Reach & Combo registered");
        check(reg.get("freelook") != null && reg.get("timechanger") != null, "Freelook & TimeChanger registered");

        // 3. FpsTracker ring buffer (240 FPS + 1% Low)
        FpsTracker fps = new FpsTracker();
        long t = 1_000_000_000L;
        for (int i = 0; i < 100; i++) {
            fps.recordFrame(t);
            t += (i == 50) ? 10_000_000L : 4_000_000L; // 99 frames at 250 FPS, 1 spike at 100 FPS
        }
        check(fps.getAverageFps() > 200, "Average FPS > 200");
        check(fps.getOnePercentLowFps() <= 110 && fps.getOnePercentLowFps() >= 90, "1% Low FPS ~100");

        // 4. CpsTracker sliding window
        CpsTracker cps = new CpsTracker();
        long c0 = 5_000_000_000L;
        cps.recordLeftClick(c0);
        cps.recordLeftClick(c0 + 250_000_000L);
        cps.recordRightClick(c0 + 300_000_000L);
        check(cps.getLeftCps(c0 + 800_000_000L) == 2, "LMB CPS == 2");
        check(cps.getRightCps(c0 + 800_000_000L) == 1, "RMB CPS == 1");
        check(cps.getLeftCps(c0 + 1_100_000_000L) == 1, "LMB expired after 1s");

        // 5. CombatTracker reach & combo
        CombatTracker combat = new CombatTracker();
        combat.recordAttackHit(42, 2.87, 1000L);
        combat.recordAttackHit(42, 2.91, 1500L);
        combat.recordAttackHit(42, 2.75, 2000L);
        check(combat.getActiveCombo(2500L, 3.5) == 3, "Combo streak == 3");
        check(Math.abs(combat.getActiveReach(2500L, 3.0) - 2.75) < 0.001, "Active reach == 2.75");
        combat.recordDamageTaken();
        check(combat.getActiveCombo(2600L, 3.5) == 0, "Combo resets on damage taken");

        // 6. HudLayoutEngine snap & center magnetic guides
        HudLayoutEngine.SnapResult snap = HudLayoutEngine.snapDragPosition(
            478, 290, 44, 20, 1000, 600, true, 4, List.of()
        );
        check(snap.guideX == 500 && snap.guideY == 300, "Center X & Y magnetic guides");

        // 7. ConfigManager atomic round-trip including per-module typed settings
        Path tmpDir = Files.createTempDirectory("shifter-core-test-");
        Path cfgFile = tmpDir.resolve("obsidian-shifter.json");
        ConfigManager mgr = new ConfigManager(cfgFile);
        ShifterConfig cfg = new ShifterConfig();
        cfg.activeProfile = "bedwars";
        cfg.registry.applyPreset("bedwars");
        cfg.registry.get("crosshair").setting("style").setString("chevron");
        cfg.registry.get("crosshair").setting("size").setDouble(7.0);
        cfg.registry.get("fps").setting("show_low").setBool(false);
        cfg.registry.get("fps").x = 0.22;
        cfg.registry.get("fps").scale = 1.4f;
        mgr.save(cfg);

        ShifterConfig loaded = mgr.load();
        check("bedwars".equals(loaded.activeProfile), "Loaded profile bedwars");
        check("chevron".equals(loaded.registry.get("crosshair").stringSetting("style", "")), "Loaded crosshair style chevron");
        check(Math.abs(loaded.registry.get("crosshair").doubleSetting("size", 0) - 7.0) < 0.01, "Loaded crosshair size 7.0");
        check(!loaded.registry.get("fps").boolSetting("show_low", true), "Loaded fps show_low false");
        check(Math.abs(loaded.registry.get("fps").x - 0.22) < 0.001, "Loaded fps x 0.22");
        check(Math.abs(loaded.registry.get("fps").scale - 1.4f) < 0.01f, "Loaded fps scale 1.4");
        Files.deleteIfExists(cfgFile);
        Files.deleteIfExists(tmpDir);

        System.out.println("CoreSelfTest: ALL " + passed + " CHECKS PASSED.");
    }
}
