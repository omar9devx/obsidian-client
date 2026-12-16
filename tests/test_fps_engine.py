"""Tests for Obsidian Client FPS performance engine, mod configs, Linux env, and reversible restore."""
import json
import tempfile
import unittest
from pathlib import Path

from launcher import apis, engine


class FpsEngineTests(unittest.TestCase):
    def test_jvm_flags_include_lwjgl_nochecks_and_young_gen_stutter_guards(self):
        args = engine.build_optimized_jvm_args("obsidian_ultra", 21, 1024, 4096)
        self.assertIn("-Dorg.lwjgl.util.NoChecks=true", args)
        self.assertIn("-Dorg.lwjgl.util.Debug=false", args)
        self.assertIn("-Dorg.lwjgl.util.DebugAllocator=false", args)
        self.assertIn("-Dsun.rmi.dgc.server.gcInterval=2147483646", args)
        self.assertIn("-XX:MaxTenuringThreshold=1", args)
        self.assertIn("-XX:G1HeapWastePercent=5", args)
        self.assertEqual(len(args), len(set(args)))

    def test_fps_boost_suite_includes_chunk_lighting_and_threading_mods(self):
        slugs = {m["slug"] for m in apis.FPS_BOOST_SUITE}
        for required in ("sodium", "lithium", "ferrite-core", "immediatelyfast", "exordium", "scalablelux"):
            self.assertIn(required, slugs)

    def test_tune_performance_mod_configs_writes_all_high_fps_configs(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = Path(tmp)
            res = engine.tune_performance_mod_configs(game_dir, overwrite=True)
            cfg_dir = game_dir / "config"
            sodium = json.loads((cfg_dir / "sodium-options.json").read_text(encoding="utf-8"))
            self.assertTrue(sodium["advanced"]["use_persistent_mapping"])
            self.assertIn(sodium["advanced"]["cpu_render_ahead_limit"], (1, 2))

            imm = json.loads((cfg_dir / "immediatelyfast.json").read_text(encoding="utf-8"))
            self.assertTrue(imm["experimental_disable_error_checking"])

            dyn = json.loads((cfg_dir / "dynamic_fps.json").read_text(encoding="utf-8"))
            self.assertLessEqual(dyn["states"]["unfocused"]["frame_rate_target"], 30)

            self.assertTrue((cfg_dir / "exordium.json").is_file())
            self.assertTrue((cfg_dir / "enhancedblockentities.json").is_file())
            self.assertTrue((cfg_dir / "cullleaves.json").is_file())
            self.assertIn("enable_block_entity_renderer_caching=true", (cfg_dir / "badoptimizations.txt").read_text(encoding="utf-8"))
            self.assertGreaterEqual(res["tuned_count"], 12)

    def test_linux_env_sets_radv_and_malloc_arena_and_shader_cache(self):
        _, env, _ = engine.build_linux_launch_env_and_cmd(["java"], force_linux=True)
        self.assertIsNone(env.get("MALLOC_ARENA_MAX"))
        self.assertIn("gpl", env.get("RADV_PERFTEST", ""))
        self.assertEqual(env.get("MESA_NO_ERROR"), "1")

    def test_restore_options_backup_reverts_options_and_mod_configs(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = Path(tmp)
            opts = game_dir / "options.txt"
            opts.write_text("enableVsync:true\nmaxFps:60\n", encoding="utf-8")
            cfg_dir = game_dir / "config"
            cfg_dir.mkdir(parents=True)
            sodium = cfg_dir / "sodium-options.json"
            sodium.write_text('{"user": true}', encoding="utf-8")

            engine.apply_safe_game_optimizations(game_dir, extreme=True, force_update=True)
            engine.tune_performance_mod_configs(game_dir, overwrite=True)
            self.assertIn("enableVsync:false", opts.read_text(encoding="utf-8"))

            restored = engine.restore_options_backup(game_dir)
            self.assertEqual(restored["count"], 2)
            self.assertEqual(opts.read_text(encoding="utf-8"), "enableVsync:true\nmaxFps:60\n")
            self.assertEqual(sodium.read_text(encoding="utf-8"), '{"user": true}')
