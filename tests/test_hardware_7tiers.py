import tempfile
import unittest
from pathlib import Path

from launcher import fps_optimizer, hardware_tuner


class TestSevenHardwareTiers(unittest.TestCase):
    def test_detects_all_seven_hardware_tiers(self):
        cases = [
            (2048, 2, "ultra_low", "low"),
            (4096, 4, "low", "low"),
            (8192, 4, "standard", "medium"),
            (8192, 6, "medium", "medium"),
            (12288, 6, "upper_mid", "medium"),
            (16384, 8, "high", "high"),
            (32768, 16, "enthusiast", "high"),
        ]
        for ram, cores, exp_sub, exp_coarse in cases:
            prof = hardware_tuner.detect_hardware_profile(total_ram_mb=ram, cpu_cores=cores)
            self.assertEqual(prof["sub_tier"], exp_sub, f"Failed for {ram}MB/{cores}c")
            self.assertEqual(prof["detected_tier"], exp_coarse, f"Failed coarse for {ram}MB/{cores}c")
            self.assertLessEqual(prof["ram_mb"], 8192)
            self.assertGreaterEqual(prof["ram_mb"], 1024)

    def test_apply_tier_game_options_writes_exact_render_and_sim_distance(self):
        with tempfile.TemporaryDirectory() as td:
            gdir = Path(td)
            ultra_low = hardware_tuner.compute_tier_profile("ultra_low", total_ram_mb=3072, cpu_cores=2)
            fps_optimizer.apply_tier_game_options(gdir, ultra_low)
            txt = (gdir / "options.txt").read_text(encoding="utf-8")
            self.assertIn("renderDistance:5", txt)
            self.assertIn("simulationDistance:4", txt)
            self.assertIn("entityDistanceScaling:0.35", txt)

            enthusiast = hardware_tuner.compute_tier_profile("enthusiast", total_ram_mb=32768, cpu_cores=16)
            fps_optimizer.apply_tier_game_options(gdir, enthusiast)
            txt2 = (gdir / "options.txt").read_text(encoding="utf-8")
            self.assertIn("renderDistance:14", txt2)
            self.assertIn("simulationDistance:10", txt2)
            self.assertIn("entityDistanceScaling:1.00", txt2)


if __name__ == "__main__":
    unittest.main()
