"""Tests for expanded native Rust obsidian-core capabilities and seamless Python fallbacks."""
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from launcher import crash_doctor, engine, game_installer, rust_bridge


class RustExpansionTests(unittest.TestCase):
    def test_status_lists_all_14_rust_capabilities(self):
        status = rust_bridge.get_rust_core_status()
        caps = set(status.get("capabilities") or [])
        expected = {
            "download-batch",
            "ping-servers",
            "scan-mods",
            "verify-files",
            "fetch-url",
            "hash-file",
            "hash-batch",
            "scan-packs",
            "scan-worlds",
            "archive-dir",
            "safe-extract-zip",
            "extract-natives",
            "dir-stats",
            "analyze-crash",
        }
        self.assertTrue(expected.issubset(caps), f"Missing capabilities: {expected - caps}")

    def test_rust_hash_batch_and_dir_stats_wrappers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f1 = root / "mod.jar"
            f1.write_bytes(b"abc")
            fake_bin = root / "obsidian-core"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")

            fake_hash_out = json.dumps([{"path": str(f1), "sha1": "a999", "sha256": "ba78", "size": 3, "ok": True}])
            with patch.object(rust_bridge, "find_rust_core_binary", return_value=fake_bin), \
                 patch.object(subprocess, "check_output", return_value=fake_hash_out) as mock_co:
                res = rust_bridge.rust_hash_batch([f1], workers=4)
                self.assertEqual(len(res), 1)
                self.assertEqual(res[0]["sha256"], "ba78")
                self.assertIn("hash-batch", mock_co.call_args[0][0])

            fake_stats_out = json.dumps({"bytes": 4096, "files": 12, "mods_count": 3, "worlds_count": 2})
            with patch.object(rust_bridge, "find_rust_core_binary", return_value=fake_bin), \
                 patch.object(subprocess, "check_output", return_value=fake_stats_out):
                stats = rust_bridge.rust_dir_stats(root)
                self.assertEqual(stats["mods_count"], 3)
                self.assertEqual(stats["worlds_count"], 2)

    def test_rust_safe_extract_zip_propagates_security_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            z = root / "evil.zip"
            z.write_bytes(b"PK")
            fake_bin = root / "obsidian-core"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")

            rejected = MagicMock(returncode=1, stdout="", stderr="Unsafe archive entry path: ../escape.txt")
            with patch.object(rust_bridge, "find_rust_core_binary", return_value=fake_bin), \
                 patch.object(subprocess, "run", return_value=rejected):
                with self.assertRaises(ValueError):
                    rust_bridge.rust_safe_extract_zip(z, root / "out")

    def test_engine_list_worlds_and_backup_world_use_rust_when_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = Path(tmp) / "game"
            world_dir = game_dir / "saves" / "Survival1"
            world_dir.mkdir(parents=True)
            (world_dir / "level.dat").write_bytes(b"data")

            eng = engine.LauncherEngine.__new__(engine.LauncherEngine)
            eng._active_game_dir = lambda: game_dir

            rust_worlds_payload = [
                {"name": "Survival1", "size_mb": 4.25, "size_bytes": 4456448, "mtime": 1700000000, "has_level_dat": True, "icon_uri": ""}
            ]
            with patch.object(engine, "rust_scan_worlds", return_value=rust_worlds_payload):
                worlds = eng.list_worlds()
                self.assertEqual(len(worlds), 1)
                self.assertEqual(worlds[0]["name"], "Survival1")
                self.assertEqual(worlds[0]["size_mb"], 4.25)

            def fake_archive(src, dst, prefix=""):
                self.assertEqual(prefix, "Survival1")
                with zipfile.ZipFile(dst, "w") as zf:
                    zf.writestr(f"{prefix}/level.dat", b"data")
                return {"files": 1, "bytes": dst.stat().st_size}

            with patch.object(engine, "MINECRAFT_DIR", Path(tmp) / "mc"), \
                 patch.object(engine, "rust_archive_dir", side_effect=fake_archive) as mock_arch:
                binfo = eng.backup_world("Survival1")
                mock_arch.assert_called_once()
                self.assertEqual(binfo["files"], 1)
                self.assertTrue(Path(binfo["path"]).is_file())

    def test_extract_natives_delegates_to_rust_when_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jar = root / "n.jar"
            jar.write_bytes(b"PK")
            nat_dir = root / "natives"
            with patch.object(game_installer, "rust_extract_natives", return_value={"extracted": 2, "skipped": 0}) as mock_rust:
                game_installer._extract_natives([(jar, ["META-INF/"])], nat_dir)
                mock_rust.assert_called_once()

    def test_crash_doctor_uses_rust_when_available(self):
        fake_diag = {
            "exit_code": 1,
            "title": "Out of Memory (RAM Exhausted)",
            "advice": "Increase RAM",
            "action_id": "auto_ram",
            "action_label": "Auto-Tune Optimal RAM",
        }
        with patch.object(crash_doctor, "rust_analyze_crash", return_value=fake_diag) as mock_cr:
            res = crash_doctor.analyze_crash_log(["java.lang.OutOfMemoryError"], 1)
            mock_cr.assert_called_once()
            self.assertEqual(res["action_id"], "auto_ram")

    def test_rust_source_contains_all_new_subcommands(self):
        rs = (Path(__file__).resolve().parent.parent / "rust_core" / "src" / "main.rs").read_text(encoding="utf-8")
        for sub in (
            '"hash-batch"',
            '"safe-extract-zip"',
            '"extract-natives"',
            '"scan-worlds"',
            '"dir-stats"',
            '"analyze-crash"',
            'is_safe_png_favicon',
            'parse_server_host_port',
        ):
            self.assertIn(sub, rs)
