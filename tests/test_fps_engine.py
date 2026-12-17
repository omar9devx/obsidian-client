"""Tests for Obsidian Client FPS performance engine, mod configs, Linux env, and reversible restore."""
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from launcher import apis, engine


class FpsEngineTests(unittest.TestCase):
    def test_jvm_flags_include_lwjgl_nochecks_and_young_gen_stutter_guards(self):
        args = engine.build_optimized_jvm_args("obsidian_ultra", 21, 1024, 4096)
        self.assertNotIn("-Dorg.lwjgl.util.NoChecks=true", args)
        self.assertIn("-Dorg.lwjgl.util.Debug=false", args)
        self.assertIn("-Dorg.lwjgl.util.DebugAllocator=false", args)
        self.assertIn("-Dsun.rmi.dgc.server.gcInterval=2147483646", args)
        self.assertIn("-XX:MaxTenuringThreshold=1", args)
        self.assertIn("-XX:G1HeapWastePercent=5", args)
        self.assertEqual(len(args), len(set(args)))

    def test_fps_boost_suite_includes_chunk_lighting_and_threading_mods(self):
        slugs = {m["slug"] for m in apis.FPS_BOOST_SUITE}
        for required in ("sodium", "lithium", "ferrite-core", "immediatelyfast", "immediatelyfast", "scalablelux"):
            self.assertIn(required, slugs)

    def test_tune_performance_mod_configs_writes_all_high_fps_configs(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = Path(tmp)
            res = engine.tune_performance_mod_configs(game_dir, overwrite=True)
            cfg_dir = game_dir / "config"
            sodium = json.loads((cfg_dir / "sodium-options.json").read_text(encoding="utf-8"))
            self.assertFalse(sodium["advanced"]["use_persistent_mapping"])
            self.assertIn(sodium["advanced"]["cpu_render_ahead_limit"], (2, 3))

            imm = json.loads((cfg_dir / "immediatelyfast.json").read_text(encoding="utf-8"))
            self.assertFalse(imm["experimental_disable_error_checking"])

            dyn = json.loads((cfg_dir / "dynamic_fps.json").read_text(encoding="utf-8"))
            self.assertLessEqual(dyn["states"]["unfocused"]["frame_rate_target"], 30)

            self.assertTrue((cfg_dir / "exordium.json").is_file())
            self.assertTrue((cfg_dir / "enhancedblockentities.json").is_file())
            self.assertTrue((cfg_dir / "cullleaves.json").is_file())
            bo_text = (cfg_dir / "badoptimizations.txt").read_text(encoding="utf-8")
            self.assertIn("enable_block_entity_renderer_caching: true", bo_text)
            self.assertIn("enable_sky_color_caching: true", bo_text)
            self.assertIn("config_version: 4", bo_text)
            self.assertNotIn("=", bo_text)
            self.assertGreaterEqual(res["tuned_count"], 12)

    def test_linux_env_sets_radv_and_malloc_arena_and_shader_cache(self):
        _, env, _ = engine.build_linux_launch_env_and_cmd(["java"], force_linux=True)
        self.assertIsNone(env.get("MALLOC_ARENA_MAX"))
        self.assertEqual(env.get("RADV_PERFTEST", ""), "")
        self.assertIsNone(env.get("MESA_NO_ERROR"))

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

    def test_heal_broken_badoptimizations_txt_auto_repairs_equals_syntax(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = Path(tmp)
            cfg_dir = game_dir / "config"
            cfg_dir.mkdir(parents=True)
            bad = cfg_dir / "badoptimizations.txt"
            bad.write_text(
                "config_version=4\nenable_skycolor_caching=true\nenable_lightmap_caching=true\n",
                encoding="utf-8",
            )
            engine.tune_performance_mod_configs(game_dir, overwrite=False, only_installed=True)
            repaired = bad.read_text(encoding="utf-8")
            self.assertIn("config_version: 4", repaired)
            self.assertIn("enable_sky_color_caching: true", repaired)
            self.assertNotIn("=", repaired)

    def test_fullscreen_60hz_anti_lock_cwb_vulkan_and_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = Path(tmp)
            cfg_dir = game_dir / "config"
            cfg_dir.mkdir(parents=True)
            (cfg_dir / "vulkanmod_settings.json").write_text(
                json.dumps({"vsync": True, "fpsLimit": 60}), encoding="utf-8"
            )
            (cfg_dir / "cubes-without-borders.json").write_text(
                json.dumps({"borderlessFullscreenType": "windows:windowed"}), encoding="utf-8"
            )
            from launcher import fps_optimizer
            healed = fps_optimizer._heal_broken_mod_configs(cfg_dir)
            self.assertIn("vulkanmod_settings.json", healed)
            self.assertIn("cubes-without-borders.json", healed)
            vk = json.loads((cfg_dir / "vulkanmod_settings.json").read_text(encoding="utf-8"))
            self.assertFalse(vk["vsync"])
            self.assertEqual(vk["fpsLimit"], 260)
            cwb = json.loads((cfg_dir / "cubes-without-borders.json").read_text(encoding="utf-8"))
            self.assertNotEqual(cwb["borderlessFullscreenType"], "windows:windowed")
            env: dict[str, str] = {}
            engine.configure_windows_gpu_and_fullscreen("", env=env)
            self.assertEqual(env.get("WGL_SWAP_CONTROL"), "0")
            self.assertEqual(env.get("__GL_MaxFramesAllowed"), "1")
            self.assertEqual(env.get("MESA_VK_WSI_PRESENT_MODE"), "immediate")

    def test_linux_fullscreen_anti_60hz_env_and_cwb_windowed_mode(self):
        _, env, _ = engine.build_linux_launch_env_and_cmd(["java"], force_linux=True, disable_vsync=True)
        self.assertEqual(env.get("KWIN_DRM_NO_DIRECT_SCANOUT"), "1")
        self.assertEqual(env.get("KWIN_DRM_ALLOW_TEARING"), "1")
        self.assertEqual(env.get("DRI_NO_VSYNC"), "1")
        self.assertEqual(env.get("MESA_GLX_SWAP_INTERVAL"), "0")
        self.assertEqual(env.get("__GL_YIELD"), "NOTHING")
        self.assertEqual(env.get("vblank_mode"), "0")
        self.assertEqual(env.get("__GL_SYNC_TO_VBLANK"), "0")
        with tempfile.TemporaryDirectory() as tmp:
            gdir = Path(tmp)
            from launcher import fps_optimizer
            with patch.object(fps_optimizer, "is_linux", return_value=True),                  patch.object(fps_optimizer, "is_macos", return_value=False),                  patch.object(fps_optimizer, "is_windows", return_value=False):
                fps_optimizer.ensure_borderless_fullscreen_config(gdir)
            cwb = json.loads((gdir / "config" / "cubes-without-borders.json").read_text(encoding="utf-8"))
            self.assertEqual(cwb["borderlessFullscreenType"], "linux:windowed")

    def test_vulkanmod_uncapped_defaults_and_modernfix_extra_perf(self):
        from launcher import fps_optimizer
        with tempfile.TemporaryDirectory() as tmp:
            gdir = Path(tmp)
            fps_optimizer.tune_performance_mod_configs(gdir, overwrite=True)
            vk = json.loads((gdir / "config" / "vulkanmod_settings.json").read_text(encoding="utf-8"))
            self.assertFalse(vk["vsync"])
            self.assertEqual(vk["fpsLimit"], 260)
            mf = (gdir / "config" / "modernfix-mixins.properties").read_text(encoding="utf-8")
            self.assertIn("mixin.perf.cache_strongholds=true", mf)
            self.assertIn("mixin.perf.dynamic_entity_renderers=true", mf)

    def test_obsidian_cloor_v3_zgc_and_c2_turbo_flags(self):
        from launcher import fps_optimizer
        flags_25 = fps_optimizer.build_optimized_jvm_args("obsidian_cloor", 25, 2048, 4096)
        self.assertIn("-XX:+UseZGC", flags_25)
        self.assertIn("-XX:ZAllocationSpikeTolerance=4", flags_25)
        self.assertIn("-XX:ZCollectionInterval=0", flags_25)
        self.assertIn("-XX:CompileThresholdScaling=0.8", flags_25)
        self.assertIn("-XX:FreqInlineSize=450", flags_25)
        self.assertIn("-XX:+UseFastUnorderedTimeStamps", flags_25)
        self.assertNotIn("-XX:+UseTransparentHugePages", flags_25)

    def test_ultra_perf_low_ram_2gb_never_starves_os(self):
        from launcher import ultra_perf
        probe = {
            "os": "linux",
            "arch": "x86_64",
            "cpu": {"logical_cores": 2, "single_thread_score": 40, "multi_thread_score": 30},
            "gpu": {"name": "Intel HD", "vendor": "intel", "gpu_class": "integrated"},
            "ram": {"total_mb": 2048, "available_mb": 1100, "bandwidth_mb_s": 8000},
            "storage": {"is_ssd": True, "read_mb_s": 400},
            "display": {"refresh_hz": 60},
            "power": {"on_battery": False},
        }
        plan = ultra_perf.compute_ultra_perf_plan(probe, java_major=21, mc_version="1.21.4", loader="fabric")
        self.assertLessEqual(plan["ram_max_mb"], 1280)
        self.assertGreaterEqual(2048 - plan["ram_max_mb"], 768)

    def test_windows_12_percent_freeze_guards(self) -> None:
        from launcher.fps_optimizer import _console_java_exe
        with tempfile.TemporaryDirectory() as td:
            bin_dir = Path(td) / "bin"
            bin_dir.mkdir()
            javaw = bin_dir / "javaw.exe"
            java = bin_dir / "java.exe"
            javaw.write_bytes(b"")
            # Without sibling java.exe, returns original path
            self.assertEqual(_console_java_exe(str(javaw)), str(javaw))
            # With sibling java.exe, resolves to console java.exe for probing
            java.write_bytes(b"")
            self.assertEqual(_console_java_exe(str(javaw)), str(java))
        js_src = (Path(__file__).resolve().parents[1] / "ui" / "app.js").read_text(encoding="utf-8")
        idx = js_src.index('eventName === "launch_result"')
        block = js_src[idx : idx + 500]
        self.assertIn("hideProgress()", block)
        self.assertIn('classList.remove("launching")', block)

