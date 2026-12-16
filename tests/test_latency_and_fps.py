import json
import tempfile
import unittest
from pathlib import Path

from launcher import fps_optimizer


class TestLatencyAndFpsImprovements(unittest.TestCase):
    def test_jvm_flags_include_netty_pooled_and_15ms_gc_target(self):
        args = fps_optimizer.build_optimized_jvm_args("obsidian_ultra", 21, 1024, 4096)
        self.assertIn("-Dio.netty.allocator.type=pooled", args)
        self.assertIn("-Dio.netty.noPreferDirect=false", args)
        self.assertIn("-XX:+UseThreadPriorities", args)
        self.assertIn("-XX:MaxGCPauseMillis=15", args)

    def test_linux_env_lowers_audio_and_input_latency(self):
        _cmd, env, _boosts = fps_optimizer.build_linux_launch_env_and_cmd(["java"], force_linux=True)
        self.assertEqual(env.get("PIPEWIRE_LATENCY"), "128/48000")
        self.assertEqual(env.get("PULSE_LATENCY_MSEC"), "15")
        self.assertEqual(env.get("ANV_QUEUE_THREAD_DISABLE"), "0")
        self.assertEqual(env.get("SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS"), "0")

    def test_sodium_render_ahead_limit_reduced_for_low_latency(self):
        with tempfile.TemporaryDirectory() as td:
            fps_optimizer.tune_performance_mod_configs(Path(td), overwrite=True)
            sodium = json.loads((Path(td) / "config" / "sodium-options.json").read_text(encoding="utf-8"))
            self.assertIn(sodium["advanced"]["cpu_render_ahead_limit"], (1, 2))


if __name__ == "__main__":
    unittest.main()
