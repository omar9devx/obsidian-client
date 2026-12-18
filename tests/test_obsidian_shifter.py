"""Comprehensive unit tests for ObsidianShifter v2.5.0 (MIT clean-room Shift GUI & HUD)."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from launcher import engine
from launcher.shifter_manager import (
    CARBON_ACCENT_SWATCHES,
    SHIFTER_MODULES,
    SHIFTER_PRESETS,
    apply_shifter_preset,
    export_shifter_profile,
    get_shifter_catalog,
    get_shifter_support,
    import_shifter_profile,
    load_shifter_config,
    reset_shifter_layout,
    save_shifter_config,
    sync_shifter_for_launch,
)

ROOT = Path(__file__).resolve().parent.parent


class TestObsidianShifterV25(unittest.TestCase):
    def test_catalog_has_20_modules_6_presets_and_carbon_studio_swatches(self) -> None:
        cat = get_shifter_catalog()
        self.assertEqual(cat["version"], "2.5.0")
        self.assertEqual(len(SHIFTER_MODULES), 20)
        self.assertEqual(len(cat["modules"]), 20)
        self.assertEqual(set(SHIFTER_PRESETS.keys()), {"pvp", "bedwars", "crystal", "fps", "survival", "minimal"})
        self.assertIn("#C8F560", CARBON_ACCENT_SWATCHES)
        for hex_col in CARBON_ACCENT_SWATCHES:
            self.assertNotIn(hex_col.upper(), {"#9161FF", "#A855F7", "#8B5CF6", "#7C3AED"})

    def test_wave1_support_matrix(self) -> None:
        for mc, ldr in [
            ("1.20.1", "fabric"),
            ("1.20.1", "forge"),
            ("1.20.4", "fabric"),
            ("1.21.1", "fabric"),
            ("1.21.1", "neoforge"),
            ("1.21.4", "fabric"),
            ("1.21.4", "neoforge"),
            ("1.21.5", "fabric"),
            ("26.4", "fabric"),
            ("26.4", "neoforge"),
        ]:
            res = get_shifter_support(mc, ldr)
            self.assertTrue(res["supported"], f"Expected supported for {mc}/{ldr}: {res}")
            self.assertEqual(res["reason"], "ready")

        van = get_shifter_support("1.21.4", "vanilla")
        self.assertFalse(van["supported"])
        self.assertEqual(van["reason"], "vanilla_requires_loader")

        for legacy in ("1.8.9", "1.16.5"):
            res = get_shifter_support(legacy, "fabric")
            self.assertFalse(res["supported"])
            self.assertEqual(res["reason"], "wave2_planned")

        fg = get_shifter_support("1.21.4", "forge")
        self.assertFalse(fg["supported"])
        self.assertEqual(fg["reason"], "use_neoforge_or_fabric")

    def test_atomic_config_typed_settings_presets_and_json_export_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gdir = Path(tmp)
            dirty = {
                "enabled": True,
                "accent_color": "not-a-hex",
                "bg_opacity": 99.0,
                "grid_size": 999,
                "modules": {
                    "fps": {"enabled": True, "x": 0.33, "y": 0.44, "scale": 9.5, "show_background": False, "settings": {"show_low": False, "style": "brackets"}},
                    "crosshair": {"enabled": True, "settings": {"style": "chevron", "size": 999.0, "outline": False}},
                },
            }
            saved = save_shifter_config(gdir, dirty)
            self.assertEqual(saved["accent_color"], "#C8F560")
            self.assertEqual(saved["bg_opacity"], 1.0)
            self.assertEqual(saved["grid_size"], 32)
            self.assertEqual(saved["modules"]["fps"]["scale"], 2.5)
            self.assertFalse(saved["modules"]["fps"]["show_background"])
            self.assertFalse(saved["modules"]["fps"]["settings"]["show_low"])
            self.assertEqual(saved["modules"]["fps"]["settings"]["style"], "brackets")
            self.assertEqual(saved["modules"]["crosshair"]["settings"]["style"], "chevron")
            self.assertEqual(saved["modules"]["crosshair"]["settings"]["size"], 12.0)  # clamped to max

            # Export & import into a fresh instance directory
            exported = export_shifter_profile(gdir)
            gdir2 = Path(tmp) / "imported_instance"
            imported = import_shifter_profile(gdir2, exported)
            self.assertEqual(imported["modules"]["crosshair"]["settings"]["style"], "chevron")
            self.assertEqual(imported["modules"]["fps"]["x"], 0.33)

            # Preset switches enabled modules while preserving custom HUD positions
            after_preset = apply_shifter_preset(gdir, "bedwars")
            self.assertEqual(after_preset["active_profile"], "bedwars")
            self.assertTrue(after_preset["modules"]["direction"]["enabled"])
            self.assertTrue(after_preset["modules"]["freelook"]["enabled"])
            self.assertEqual(after_preset["modules"]["fps"]["x"], 0.33)

            # Reset layout restores default coordinates, background & scale
            after_reset = reset_shifter_layout(gdir)
            self.assertEqual(after_reset["modules"]["fps"]["x"], 0.015)
            self.assertEqual(after_reset["modules"]["fps"]["scale"], 1.0)
            self.assertTrue(after_reset["modules"]["fps"]["show_background"])

    def test_sync_shifter_for_launch_installs_replaces_and_preserves_user_mods(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "instance"
            mods_dir = game_dir / "mods"
            mods_dir.mkdir(parents=True)
            jar_repo = root / "jars"
            jar_repo.mkdir()

            user_mod = mods_dir / "sodium-fabric-0.6.0.jar"
            user_mod.write_bytes(b"USER_MOD")
            stale_jar = mods_dir / "obsidian-shifter-2.4.9+1.21.4-fabric.jar"
            stale_jar.write_bytes(b"OLD")

            fresh_jar = jar_repo / "obsidian-shifter-2.5.0+1.21.4-fabric.jar"
            fresh_jar.write_bytes(b"FRESH_SHIFTER_250")

            res = sync_shifter_for_launch(
                game_dir, "1.21.4", "fabric", enabled_override=True, jar_search_dirs=[jar_repo]
            )
            self.assertTrue(res["active"])
            self.assertEqual(res["reason"], "installed")
            self.assertFalse(stale_jar.exists())
            self.assertTrue((mods_dir / fresh_jar.name).is_file())
            self.assertTrue(user_mod.is_file())
            self.assertTrue((game_dir / "config" / "obsidian-shifter.json").is_file())

            off = sync_shifter_for_launch(
                game_dir, "1.21.4", "fabric", enabled_override=False, jar_search_dirs=[jar_repo]
            )
            self.assertFalse(off["active"])
            self.assertFalse((mods_dir / fresh_jar.name).exists())
            self.assertTrue(user_mod.is_file())

    def test_engine_launch_plan_includes_shifter_without_javaagent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            obj = engine.LauncherEngine.__new__(engine.LauncherEngine)
            obj._auth = SimpleNamespace(get_launch_credentials=lambda: {"username": "Test", "uuid": "123", "token": "0"})
            obj._config = MagicMock()
            obj._config.get.side_effect = lambda key, default=None: default
            obj._java = SimpleNamespace(resolve_java_for_launch=lambda version: ("java", 21))
            obj._skins = None
            obj.get_active_instance = lambda: {"id": "fabric-1214"}
            obj.install_vanilla_or_loader = lambda *args, **kwargs: "fabric-loader-0.16.10-1.21.4"
            obj._log = lambda *args, **kwargs: None
            opts: dict = {}

            def make_command(version, directory, options):
                opts.update(options)
                return ["java"]

            lib = SimpleNamespace(command=SimpleNamespace(get_minecraft_command=make_command))
            with patch.object(engine, "MINECRAFT_DIR", Path(tmp)), patch.object(engine, "_mll", return_value=lib):
                plan = obj.build_launch_command("1.21.4", "fabric")

            self.assertIn("shifter", plan)
            self.assertTrue(plan["shifter"]["supported"])
            self.assertFalse(plan["native_gui"])
            self.assertFalse(any(a.startswith("-javaagent:") for a in opts["jvmArguments"]))

    def test_java_core_compiles_and_passes_selftest_when_javac_present(self) -> None:
        if not shutil.which("javac") or not shutil.which("java"):
            self.skipTest("javac/java not available on this host")
        core_dir = ROOT / "obsidian-shifter" / "core"
        java_files = [
            str(p) for p in sorted((core_dir / "src" / "main" / "java").rglob("*.java"))
        ] + [str(core_dir / "src" / "test" / "java" / "com" / "obsidianclient" / "shifter" / "core" / "CoreSelfTest.java")]
        with tempfile.TemporaryDirectory() as out_dir:
            comp = subprocess.run(["javac", "-d", out_dir, *java_files], capture_output=True, text=True, timeout=30)
            self.assertEqual(comp.returncode, 0, f"javac failed:\n{comp.stderr}")
            run = subprocess.run(
                ["java", "-cp", out_dir, "com.obsidianclient.shifter.core.CoreSelfTest"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(run.returncode, 0, f"CoreSelfTest failed:\n{run.stdout}\n{run.stderr}")
            self.assertIn("ALL 31 CHECKS PASSED", run.stdout)

    def test_clean_room_mit_mod_project_and_carbon_studio_assets(self) -> None:
        mod_root = ROOT / "obsidian-shifter"
        self.assertTrue((mod_root / "LICENSE").is_file())
        self.assertIn("MIT License", (mod_root / "LICENSE").read_text(encoding="utf-8"))
        self.assertTrue((mod_root / "settings.gradle.kts").is_file())
        self.assertTrue((mod_root / "stonecutter.gradle.kts").is_file())
        self.assertTrue((mod_root / "src" / "main" / "java" / "com" / "obsidianclient" / "shifter" / "mixin" / "GuiCrosshairMixin.java").is_file())

        css = (ROOT / "ui" / "styles.css").read_text(encoding="utf-8")
        marker = "OBSIDIAN CLIENT v2.5 — OBSIDIANSHIFTER STUDIO"
        self.assertIn(marker, css)
        v25_css = css.split(marker, 1)[1]
        self.assertNotIn("backdrop-filter: blur(", v25_css)
        self.assertNotIn("#9161FF", v25_css.upper())
        self.assertIn("#C8F560", v25_css.upper())


    def test_forensic_audit_polish_and_runtime_hooks(self) -> None:
        mod_res = ROOT / "obsidian-shifter" / "src" / "main" / "resources"
        for lang in ("en_us.json", "ar_sa.json"):
            lp = mod_res / "assets" / "obsidian_shifter" / "lang" / lang
            self.assertTrue(lp.is_file(), f"Missing lang file {lang}")
            data = json.loads(lp.read_text(encoding="utf-8"))
            for key in (
                "category.obsidian_shifter",
                "key.obsidian_shifter.menu",
                "key.obsidian_shifter.zoom",
                "key.obsidian_shifter.togglesprint",
                "key.obsidian_shifter.togglesneak",
                "key.obsidian_shifter.freelook",
            ):
                self.assertIn(key, data)

        mixins = json.loads((mod_res / "obsidian_shifter.mixins.json").read_text(encoding="utf-8"))
        for mx in ("MouseClickMixin", "GameRendererFovMixin", "GuiCrosshairMixin", "CombatAttackMixin", "ClientLevelTimeMixin"):
            self.assertIn(mx, mixins["client"])
            self.assertTrue(
                (ROOT / "obsidian-shifter" / "src" / "main" / "java" / "com" / "obsidianclient" / "shifter" / "mixin" / f"{mx}.java").is_file()
            )

        for ep in ("FabricEntrypoint.java", "NeoForgeEntrypoint.java", "ForgeEntrypoint.java"):
            src = (ROOT / "obsidian-shifter" / "src" / "main" / "java" / "com" / "obsidianclient" / "shifter" / "platform" / ep).read_text(encoding="utf-8")
            self.assertIn("key.obsidian_shifter.freelook", src)
            self.assertIn("key.obsidian_shifter.togglesneak", src)
            self.assertIn("savedGamma", src)

        js = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        shifter_js = js.split("loadShifterStudio", 1)[1]
        self.assertNotIn("window.prompt(", shifter_js)
        self.assertIn("shifter-json-modal", shifter_js)
        self.assertIn("btn-shifter-inspector-reset", shifter_js)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Obsidian Client v2.5", readme)
        self.assertNotIn("# Obsidian Client v2.4", readme)

if __name__ == "__main__":
    unittest.main()
