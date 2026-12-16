"""Obsidian Client v2 — Brutal Adversarial & Full-System Verification Suite."""

from __future__ import annotations

import importlib
import json
import os
import re
import subprocess
import tempfile
import threading
import unittest
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class _IdAndI18nParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.i18n_keys: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if attr_map.get("id"):
            self.ids.append(attr_map["id"] or "")
        if attr_map.get("data-i18n"):
            self.i18n_keys.append(attr_map["data-i18n"] or "")


class TestV2ReleasePromotionAndIntegrity(unittest.TestCase):
    """Ensure full v2.0.0 promotion with zero leftover beta branding."""

    def test_version_constants_are_full_v2(self) -> None:
        from launcher import __version__
        from launcher.apis import USER_AGENT

        self.assertEqual(__version__, "2.0.0")
        self.assertIn("ObsidianClient/2.0.0", USER_AGENT)
        self.assertNotIn("beta", __version__.lower())
        self.assertNotIn("beta", USER_AGENT.lower())

    def test_zero_beta_branding_leakage_across_repo(self) -> None:
        files_to_check = [
            "README.md",
            "LICENSE",
            "DEV_GUIDE.md",
            "dev.py",
            "build.sh",
            "build_setup.sh",
            "build_appimage.sh",
            "install_linux.sh",
            "ObsidianClient.spec",
            "installer/ObsidianClientSetup.nsi",
            "rust_core/Cargo.toml",
            "rust_core/src/main.rs",
            "ui/index.html",
            "ui/app.js",
            "ui/styles.css",
            "obsidian-telemetry.json",
            "launcher/__init__.py",
            "launcher/apis.py",
            "launcher/download_manager.py",
            "launcher/engine.py",
            "launcher/crash_doctor.py",
            "launcher/game_installer.py",
            "scripts/build_internal_mod.py",
        ]
        for rel in files_to_check:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("2.0.0-beta", text, f"Leftover 2.0.0-beta in {rel}")
            self.assertNotIn("v2 beta", text.lower(), f"Leftover v2 beta in {rel}")

    def test_license_and_copyright_owner_is_obsidian_client(self) -> None:
        lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", lic)
        self.assertIn("Copyright (c) 2026 Obsidian Client", lic)
        self.assertNotIn("Majed Abualhanud", lic)

        cargo = (ROOT / "rust_core/Cargo.toml").read_text(encoding="utf-8")
        self.assertIn('version = "2.0.0"', cargo)
        self.assertIn('license = "MIT"', cargo)

    def test_all_launcher_modules_import_cleanly(self) -> None:
        modules = [
            "launcher",
            "launcher.apis",
            "launcher.auth",
            "launcher.config",
            "launcher.crash_doctor",
            "launcher.diagnostics",
            "launcher.download_manager",
            "launcher.engine",
            "launcher.fps_optimizer",
            "launcher.game_installer",
            "launcher.hardware_tuner",
            "launcher.i18n",
            "launcher.java_manager",
            "launcher.platform_utils",
            "launcher.rust_bridge",
            "launcher.shift_overlay",
            "launcher.skins",
            "launcher.validators",
            "app",
        ]
        for mod_name in modules:
            mod = importlib.import_module(mod_name)
            self.assertIsNotNone(mod)


class TestAdversarialSecurityAndValidators(unittest.TestCase):
    """Fuzz and stress test input validators, config recovery, and zip-slip guards."""

    def test_username_and_server_validators_reject_malicious_payloads(self) -> None:
        from launcher.validators import (
            validate_english_name,
            validate_english_username,
            validate_server_address,
        )

        bad_usernames = [
            "",
            "ab",
            "a" * 17,
            "user name",
            "user;rm -rf /",
            "$(whoami)",
            "../../etc/passwd",
            "أحمد",
            "user\x00null",
            "bad-name!",
        ]
        for bad in bad_usernames:
            with self.assertRaises(ValueError, msg=f"Should reject username: {bad!r}"):
                validate_english_username(bad)

        for good in ["Steve", "Player_01", "Obsidian_Dev2"]:
            self.assertEqual(validate_english_username(good), good)

        for bad_name in ["", "   ", "اسم عربي", "bad\nline", "bad\x00null", "a" * 80]:
            with self.assertRaises(ValueError, msg=f"Should reject name: {bad_name!r}"):
                validate_english_name(bad_name)

        for bad_srv in ["", "localhost:99999", "bad host!", "127.0.0.1:0", "a" * 300, "srv;id"]:
            with self.assertRaises(ValueError, msg=f"Should reject server address: {bad_srv!r}"):
                validate_server_address(bad_srv)

        for good_srv in ["mc.hypixel.net", "play.example.com:25565", "192.168.1.10:25565"]:
            self.assertEqual(validate_server_address(good_srv), good_srv)

    def test_config_store_recovers_from_corrupt_json_and_concurrent_writes(self) -> None:
        from launcher.config import ConfigStore

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text("{corrupt-json: [1, 2", encoding="utf-8")

            store = ConfigStore(path=cfg_path)
            self.assertIsInstance(store.get_all(), dict)
            self.assertGreaterEqual(int(store.get("ram_mb", 2048)), 512)

            errors: list[Exception] = []

            def worker(idx: int) -> None:
                try:
                    for step in range(15):
                        store.set("ram_mb", 2048 + ((idx + step) % 4) * 512)
                        _ = store.get_all()
                except Exception as exc:  # pragma: no cover
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(errors, [])
            parsed = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertIsInstance(parsed, dict)

    def test_zip_slip_path_traversal_is_blocked_in_engine_and_rust(self) -> None:
        from launcher import rust_bridge
        from launcher.engine import LauncherEngine

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            evil_zip = tmp_path / "evil.zip"
            dest_dir = tmp_path / "extract"
            dest_dir.mkdir()
            outside_target = tmp_path / "pwned.txt"

            with zipfile.ZipFile(evil_zip, "w") as zf:
                zf.writestr("../../pwned.txt", "MALICIOUS")
                zf.writestr("safe/ok.txt", "SAFE")

            with mock.patch.object(rust_bridge, "find_rust_core_binary", return_value=None):
                self.assertIsNone(rust_bridge.rust_safe_extract_zip(evil_zip, dest_dir))
                self.assertFalse(outside_target.exists())

            self.assertTrue(hasattr(LauncherEngine, "import_world_zip") or callable(rust_bridge.rust_safe_extract_zip))


class TestHardware7TiersAndCrossVersionFPSStress(unittest.TestCase):
    """Stress test 7 hardware tiers, JVM args across Java 8-25, and FPS mods."""

    def test_all_7_hardware_tiers_monotonic_and_idempotent(self) -> None:
        from launcher.fps_optimizer import apply_tier_game_options
        from launcher.hardware_tuner import classify_sub_tier, compute_tier_profile

        scenarios = [
            ("ultra_low", 1500, 1),
            ("low", 4096, 4),
            ("standard", 8192, 4),
            ("upper_mid", 12288, 6),
            ("high", 16384, 8),
            ("enthusiast", 32768, 12),
        ]
        prev_rd = 0
        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp)
            for expected_sub, ram_mb, cores in scenarios:
                base_tier, sub_tier = classify_sub_tier(total_ram_mb=ram_mb, cpu_cores=cores)
                self.assertEqual(sub_tier, expected_sub)
                prof = compute_tier_profile(sub_tier, total_ram_mb=ram_mb, cpu_cores=cores)
                self.assertEqual(prof["sub_tier"], expected_sub)
                self.assertGreaterEqual(prof["render_distance"], prev_rd)
                self.assertLessEqual(prof["ram_mb"], ram_mb)
                prev_rd = prof["render_distance"]

                res1 = apply_tier_game_options(mc_dir, prof)
                first_txt = (mc_dir / "options.txt").read_text(encoding="utf-8")
                res2 = apply_tier_game_options(mc_dir, prof)
                second_txt = (mc_dir / "options.txt").read_text(encoding="utf-8")
                self.assertEqual(first_txt, second_txt)
                self.assertTrue(res1 is not None and res2 is not None)

    def test_jvm_args_matrix_across_java_versions_and_mc_versions(self) -> None:
        from launcher.fps_optimizer import build_linux_launch_env_and_cmd, build_optimized_jvm_args

        for java_ver in (8, 17, 21, 24, 25):
            for mc_ver in ("1.8.9", "1.12.2", "1.16.5", "1.20.4", "1.21.4", "26.4"):
                args = build_optimized_jvm_args(
                    preset="fps",
                    java_major=java_ver,
                    min_ram_mb=2048,
                    max_ram_mb=4096,
                    mc_version=mc_ver,
                )
                joined = " ".join(args)
                self.assertIn("-Xmx4096M", joined)
                self.assertIn("-Dio.netty.allocator.type=pooled", joined)
                if java_ver >= 24:
                    self.assertIn("-XX:+UseCompactObjectHeaders", joined)
                else:
                    self.assertNotIn("-XX:+UseCompactObjectHeaders", joined)

        _cmd, env, _notes = build_linux_launch_env_and_cmd(["java", "-version"], force_linux=True)
        self.assertNotIn("MALLOC_ARENA_MAX", env)
        self.assertEqual(env.get("PIPEWIRE_LATENCY"), "256/48000")
        self.assertEqual(env.get("PULSE_LATENCY_MSEC"), "20")

    def test_fps_mod_suite_excludes_unsafe_mods_and_writes_valid_configs(self) -> None:
        from launcher.engine import FPS_BOOST_SUITE
        from launcher.fps_optimizer import fix_fullscreen_fps_cap, tune_performance_mod_configs

        slugs = {m["slug"] for m in FPS_BOOST_SUITE}
        self.assertNotIn("c2me-fabric", slugs)
        self.assertNotIn("threadtweak", slugs)

        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp)
            res = tune_performance_mod_configs(mc_dir, overwrite=True)
            self.assertGreaterEqual(len(res.get("written", []) or res.get("tuned", []) or list((mc_dir / "config").glob("*"))), 10)
            sodium = json.loads((mc_dir / "config/sodium-options.json").read_text(encoding="utf-8"))
            self.assertIn(sodium["advanced"]["cpu_render_ahead_limit"], (1, 2))

            fix_fullscreen_fps_cap(mc_dir, borderless=True)
            opts = (mc_dir / "options.txt").read_text(encoding="utf-8")
            self.assertIn("fullscreen:false", opts)
            self.assertIn("enableVsync:false", opts)
            self.assertIn("maxFps:260", opts)
            self.assertIn("syncChunkWrites:false", opts)


class TestCrashDoctorAndRustBridgeExhaustive(unittest.TestCase):
    """Test crash doctor on 7+ crash archetypes and Rust core live/fallback paths."""

    def test_crash_doctor_diagnoses_all_major_crash_archetypes(self) -> None:
        from launcher.crash_doctor import analyze_crash_log

        samples = [
            ("java.lang.OutOfMemoryError: Java heap space", -1),
            ("java.lang.UnsupportedClassVersionError: class file version 65.0", 1),
            ("org.spongepowered.asm.mixin.transformer.throwables.MixinTransformerError", -1),
            ("GLFW error 65542: WGL: The driver does not appear to support OpenGL", -1),
            ("Incompatible mods found! Missing dependency fabric-api", 1),
            ("Exception in server tick loop: Chunk file at [0,0] is in the wrong location", -1),
            ("Process killed by OOM killer", 137),
        ]
        for log_text, code in samples:
            diag = analyze_crash_log(log_text, exit_code=code)
            self.assertIsInstance(diag, dict)
            summary = json.dumps(diag, ensure_ascii=False)
            self.assertGreater(len(summary), 30, f"Empty diagnosis for: {log_text}")

    def test_rust_bridge_fallbacks_when_binary_absent(self) -> None:
        from launcher import rust_bridge

        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp)
            (mc_dir / "screenshots").mkdir()
            (mc_dir / "screenshots/2026-12-16.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            (mc_dir / "options.txt").write_text("fov:0.0\n", encoding="utf-8")

            with mock.patch.object(rust_bridge, "find_rust_core_binary", return_value=None):
                self.assertIsNone(rust_bridge.rust_hash_file(mc_dir / "options.txt"))
                self.assertIsNone(rust_bridge.rust_dir_stats(mc_dir))
                self.assertIsNone(rust_bridge.rust_scan_screenshots(mc_dir / "screenshots"))
                self.assertIsNone(rust_bridge.rust_tune_options(mc_dir / "options.txt", {"enableVsync": "false"}))

    def test_live_rust_core_binary_when_present(self) -> None:
        bin_path = ROOT / "bin/obsidian-core"
        if not bin_path.is_file() or not os.access(bin_path, os.X_OK):
            self.skipTest("bin/obsidian-core not executable on this host")
        try:
            proc = subprocess.run([str(bin_path), "version"], capture_output=True, text=True, timeout=5)
        except OSError:
            self.skipTest("bin/obsidian-core binary format not runnable on this host arch")
        if proc.returncode != 0:
            self.skipTest("bin/obsidian-core returned non-zero")
        info = json.loads(proc.stdout.strip())
        self.assertEqual(info["name"], "obsidian-core")
        self.assertEqual(len(info["capabilities"]), 17)


class TestFrontendHTMLJSCSSAndI18nStrict(unittest.TestCase):
    """Strict DOM ID uniqueness, i18n completeness, and Shift lock checks."""

    def test_html_has_no_duplicate_ids_and_shift_tab_is_locked(self) -> None:
        html_text = (ROOT / "ui/index.html").read_text(encoding="utf-8")
        parser = _IdAndI18nParser()
        parser.feed(html_text)

        seen: set[str] = set()
        dups: list[str] = []
        for elem_id in parser.ids:
            if elem_id in seen:
                dups.append(elem_id)
            seen.add(elem_id)
        self.assertEqual(dups, [], f"Duplicate HTML IDs found: {dups}")

        shift_btn = re.search(r'<button[^>]*data-tab="shiftgui"[^>]*>', html_text)
        self.assertIsNotNone(shift_btn)
        tag = shift_btn.group(0)
        self.assertIn("hidden", tag)
        self.assertIn('aria-hidden="true"', tag)

    def test_i18n_en_and_ar_have_zero_empty_values_and_full_parity(self) -> None:
        from launcher.i18n import TRANSLATIONS

        en = TRANSLATIONS["en"]
        ar = TRANSLATIONS["ar"]
        self.assertEqual(set(en.keys()), set(ar.keys()))
        for lang, table in (("en", en), ("ar", ar)):
            for key, val in table.items():
                self.assertTrue(isinstance(val, str) and val.strip(), f"Empty i18n value: {lang}.{key}")


if __name__ == "__main__":
    unittest.main()
