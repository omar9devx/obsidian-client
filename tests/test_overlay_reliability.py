import json
import tempfile
import unittest
from pathlib import Path
from launcher.shift_overlay import apply_gameplay_options, _save_cfg, _load_cfg

class OverlayReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'options.txt').write_text('gamma:0.7\nbobView:true\nkey_key.jump:space\n')
    def tearDown(self):
        self.tmp.cleanup()
    def options(self):
        return dict(line.split(':', 1) for line in (self.root / 'options.txt').read_text().splitlines())
    def test_apply_then_restore_user_preferences(self):
        apply_gameplay_options(self.root, {'fullbright': {'enabled': True}, 'no_bobbing': {'enabled': True}})
        self.assertEqual(self.options()['gamma'], '15.0')
        self.assertEqual(self.options()['bobView'], 'false')
        apply_gameplay_options(self.root, {})
        self.assertEqual(self.options(), {'gamma': '0.7', 'bobView': 'true', 'key_key.jump': 'space'})
    def test_keep_user_edit_when_disabling(self):
        apply_gameplay_options(self.root, {'fullbright': {'enabled': True}})
        p = self.root / 'options.txt'
        p.write_text(p.read_text().replace('gamma:15.0', 'gamma:0.4'))
        apply_gameplay_options(self.root, {})
        self.assertEqual(self.options()['gamma'], '0.4')
    def test_added_option_removed_on_restore(self):
        apply_gameplay_options(self.root, {'no_autojump': {'enabled': True}})
        self.assertEqual(self.options()['autoJump'], 'false')
        apply_gameplay_options(self.root, {})
        self.assertNotIn('autoJump', self.options())
    def test_config_round_trip(self):
        p = self.root / 'config' / 'overlay.json'
        _save_cfg(p, {'modules': {'fps': {'enabled': True}}})
        self.assertEqual(_load_cfg(p)['modules']['fps']['enabled'], True)
        json.loads(p.read_text())

if __name__ == '__main__':
    unittest.main()

class DownloadVerificationTests(unittest.TestCase):
    def test_jar_and_hash_verification(self):
        import hashlib
        import zipfile
        from launcher.engine import _valid_downloaded_mod
        with tempfile.TemporaryDirectory() as tmp:
            jar = Path(tmp) / 'mod.jar'
            jar.write_text('not a jar')
            self.assertFalse(_valid_downloaded_mod(jar))
            with zipfile.ZipFile(jar, 'w') as z:
                z.writestr('fabric.mod.json', '{}')
            expected = hashlib.sha1(jar.read_bytes()).hexdigest()
            self.assertTrue(_valid_downloaded_mod(jar, expected))
            self.assertFalse(_valid_downloaded_mod(jar, '0' * 40))
    def test_fresh_profile_does_not_enable_unimplemented_features(self):
        from launcher.engine import get_shift_gui_config
        with tempfile.TemporaryDirectory() as tmp:
            modules = get_shift_gui_config(Path(tmp))['modules']
            self.assertEqual({k for k, v in modules.items() if v['enabled']}, {'fps', 'keystrokes'})
