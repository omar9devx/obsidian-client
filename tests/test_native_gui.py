import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
@unittest.skipUnless(shutil.which('java'), 'Java required')
class NativeGuiIntegration(unittest.TestCase):
 def test_agent_drives_native_renderer_and_persists_click(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); cfg=root/'config'; cfg.mkdir()
   sources=[str(p) for p in (ROOT/'tests/native_stubs').rglob('*.java')]
   compile_run=subprocess.run(['java','-m','jdk.compiler/com.sun.tools.javac.Main','-source','8','-target','8','-Xlint:-options','-d',str(root)]+sources,capture_output=True,text=True,timeout=30)
   if compile_run.returncode and 'jdk.compiler' in compile_run.stderr:
    self.skipTest('Java compiler unavailable')
   self.assertEqual(compile_run.returncode,0,compile_run.stdout+compile_run.stderr)
   agent=root/'obsidianclient-core-internal.jar'; shutil.copy2(ROOT/'launcher/assets/obsidianclient-core-internal.jar', agent)
   run=subprocess.run(['java','-Djava.awt.headless=true','-Xverify:all','-Dobsidian.native_gui=true',f'-Dobsidian.shiftgui_config={cfg / "overlay.json"}',f'-javaagent:{agent}','-cp',str(root),'NativeFixture'],cwd=root,capture_output=True,text=True,timeout=30)
   self.assertEqual(run.returncode,0,run.stdout+run.stderr)
   self.assertIn('NATIVE_GUI_DRAWN',run.stdout)
   self.assertNotIn('Native GUI disabled',run.stderr)
   self.assertIn('fps=false',(cfg/'obsidian-native-ui.properties').read_text())
   self.assertIn('keystrokes=true',(cfg/'obsidian-native-ui.properties').read_text())
