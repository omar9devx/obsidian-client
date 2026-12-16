"""Exercise the actual javaagent transformer against a local GLFW test double."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from scripts.build_internal_mod import ClassBuilder, CodeAsm

ROOT = Path(__file__).resolve().parent.parent

@unittest.skipUnless(shutil.which('java'), 'Java runtime is required')
class AgentRuntimeTest(unittest.TestCase):
    def test_frame_hook_fps_shift_and_geometry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); package = root / 'org/lwjgl/glfw'; package.mkdir(parents=True)
            cfg = root / 'config'; cfg.mkdir()
            cb = ClassBuilder('org/lwjgl/glfw/GLFW'); cb.add_field(0x0009, 'key', 'I')
            def method(name, desc, ops):
                a = CodeAsm(cb); ops(a)
                cb.add_method(0x0009, name, desc, a.finish(), max_stack=4, max_locals=6)
            method('glfwSwapBuffers', '(J)V', lambda a: a.op(0xb1))
            method('glfwGetKey', '(JI)I', lambda a: (a.getstatic('org/lwjgl/glfw/GLFW', 'key', 'I'), a.op(0xac)))
            method('glfwSetInputMode', '(JII)V', lambda a: a.op(0xb1))
            method('glfwSwapInterval', '(I)V', lambda a: a.op(0xb1))
            method('glfwGetWindowAttrib', '(JI)I', lambda a: (a.bipush(1), a.op(0xac)))
            for name, x, y in [('glfwGetWindowPos', 100, 200), ('glfwGetWindowSize', 800, 600)]:
                def coords(a, x=x, y=y):
                    a.ldc_str('fixture.geometryFails'); a.invokestatic('java/lang/Boolean', 'getBoolean', '(Ljava/lang/String;)Z')
                    a.jump(0x99, 'geometry_ok')
                    a.new_obj('java/lang/IllegalStateException'); a.op(0x59)
                    a.invokespecial('java/lang/IllegalStateException', '<init>', '()V'); a.op(0xbf)
                    a.label('geometry_ok')
                    a.op(0x2c, 0x03); a.bipush(x); a.op(0x4f, 0x2d, 0x03); a.bipush(y); a.op(0x4f, 0xb1)
                method(name, '(J[I[I)V', coords)
            (package / 'GLFW.class').write_bytes(cb.build())
            cb = ClassBuilder('FixtureMain'); a = CodeAsm(cb)
            for _ in range(4):
                a.op(0x0a); a.invokestatic('org/lwjgl/glfw/GLFW', 'glfwSwapBuffers', '(J)V')
                a.ldc_long(200); a.invokestatic('java/lang/Thread', 'sleep', '(J)V')
            a.bipush(1); a.putstatic('org/lwjgl/glfw/GLFW', 'key', 'I')
            a.op(0x0a); a.invokestatic('org/lwjgl/glfw/GLFW', 'glfwSwapBuffers', '(J)V'); a.op(0xb1)
            cb.add_method(0x0009, 'main', '([Ljava/lang/String;)V', a.finish(), max_stack=4, max_locals=1)
            (root / 'FixtureMain.class').write_bytes(cb.build())
            jar = root / 'obsidianclient-core-internal.jar'
            shutil.copy2(ROOT / 'launcher/assets/obsidianclient-core-internal.jar', jar)
            proc = subprocess.run(['java', '-Xverify:all', f'-Dobsidian.shiftgui_config={cfg / "shift.json"}',
                                   f'-javaagent:{jar}', '-cp', str(root), 'FixtureMain'],
                                  cwd=root, capture_output=True, text=True, timeout=20)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads((cfg / 'obsidian-hud-live.json').read_text())
            self.assertGreater(data['fps'], 0)
            self.assertEqual([data[k] for k in ('wx', 'wy', 'ww', 'wh')], [100, 200, 800, 600])
            self.assertTrue((cfg / 'obsidian-shiftgui-toggle.flag').is_file())
            (cfg / 'obsidian-hud-live.json').unlink()
            proc = subprocess.run(['java', '-Xverify:all', '-Dfixture.geometryFails=true',
                                   f'-Dobsidian.shiftgui_config={cfg / "shift.json"}',
                                   f'-javaagent:{jar}', '-cp', str(root), 'FixtureMain'],
                                  cwd=root, capture_output=True, text=True, timeout=20)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads((cfg / 'obsidian-hud-live.json').read_text())
            self.assertGreater(data['fps'], 0)
            self.assertGreater(data['mem_max_mb'], 0)
