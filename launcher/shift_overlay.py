"""Desktop Shift GUI and HUD overlay for supported Minecraft profiles.

Display-server, fullscreen, and input support depend on the local environment.
"""

from __future__ import annotations

import ctypes
try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
import glob
import json
import math
import os
import re
import sys
import threading
import tempfile
import time
from collections import deque
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


# Features currently implemented by the desktop overlay.
HUD_MODULES: dict[str, tuple[str, str, str]] = {
    # id: (title, subtitle, glyph_kind)
    "fps": ("FPS", "Live frame rate from engine", "fps"),
    "keystrokes": ("Keystrokes", "WASD, mouse & spacebar", "keys"),
    "cps": ("CPS", "Left & right clicks per second", "cps"),
    "memory": ("Memory", "Live JVM RAM usage", "ram"),
    "cpu_hud": ("CPU", "Live processor load", "cpu"),
    "clock": ("Clock", "Local system time", "clock"),
    "playtime": ("Session", "Active gameplay timer", "timer"),
    "togglesprint": ("Toggle Sprint", "Enable Minecraft toggle sprint on next launch", "sprint"),
    "togglesneak": ("Toggle Sneak", "Enable Minecraft toggle sneak on next launch", "sneak"),
    "crosshair": ("Crosshair", "Precision vector reticle", "crosshair"),
}

GAMEPLAY_MODULES: dict[str, tuple[str, str, str]] = {
    "fullbright": ("Fullbright", "Max gamma brightness (15.0)", "sun"),
    "no_bobbing": ("No View Bobbing", "Steady crosshair while moving", "steady"),
    "no_autojump": ("Disable Auto-Jump", "Prevents unwanted jumps", "jump"),
    "no_distortion": ("No Screen Shake", "Zero nausea & FOV distortion", "shield"),
    "min_particles": ("Minimal Particles", "Boosts FPS in combat", "spark"),
    "no_clouds": ("Disable Clouds", "Clean sky & higher FPS", "cloud"),
    "no_shadows": ("No Entity Shadows", "Reduces GPU draw overhead", "shadow"),
    "raw_mouse": ("Raw Mouse Input", "Direct hardware pointer", "mouse"),
}

ALL_MODULES: dict[str, tuple[str, str, str]] = {**HUD_MODULES, **GAMEPLAY_MODULES}

PRESETS: dict[str, set[str]] = {
    "pvp": {"fps", "keystrokes", "cps", "togglesprint", "crosshair", "fullbright", "no_bobbing", "no_autojump", "no_distortion"},
    "fps": {"fps", "memory", "fullbright", "min_particles", "no_clouds", "no_shadows"},
    "minimal": {"fps", "clock", "togglesprint"},
    "clear": set(),
}

ACCENT_SWATCHES = ["#9161FF", "#FFFFFF", "#22D3EE", "#22C55E", "#F43F5E", "#F59E0B"]

_OPTIONS_SYNC_MAP: dict[str, list[tuple[str, str, str]]] = {
    "fullbright": [("gamma", "15.0", "1.0")],
    "togglesprint": [("toggleSprint", "true", "false")],
    "togglesneak": [("toggleSneak", "true", "false")],
    "no_bobbing": [("bobView", "false", "true")],
    "no_autojump": [("autoJump", "false", "true")],
    "no_distortion": [
        ("distortionEffectScale", "0.0", "1.0"),
        ("fovEffectScale", "0.0", "1.0"),
        ("darknessEffectScale", "0.0", "1.0"),
        ("screenEffectScale", "0.0", "1.0"),
    ],
    "min_particles": [("particles", "2", "0")],
    "no_clouds": [("renderClouds", '"false"', '"fast"'), ("clouds", "false", "true")],
    "no_shadows": [("entityShadows", "false", "true")],
    "raw_mouse": [("rawMouseInput", "true", "false")],
}


def _load_cfg(cfg_path: Path) -> dict[str, Any]:
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {
        "menu_key": "RSHIFT",
        "accent_color": "#9161FF",
        "bg_opacity": 0.58,
        "hud_border": False,
        "snap_grid": True,
        "global_chroma": False,
        "modules": {},
    }


def _save_cfg(cfg_path: Path, data: dict[str, Any]) -> None:
    try:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=cfg_path.parent, delete=False) as f:
            temp_path = Path(f.name)
            json.dump(data, f, indent=2)
        os.replace(temp_path, cfg_path)
    except OSError:
        pass


def apply_gameplay_options(game_dir: Path, modules: dict[str, Any]) -> None:
    """Apply selected options before launch, restoring values we previously changed.

    Minecraft owns options.txt while running, so changes made in the overlay are
    queued until the next launch. Never overwrite an option the user changed.
    """
    opt_path = game_dir / "options.txt"
    backup_path = game_dir / "config" / "obsidian-options-backup.json"
    if not opt_path.is_file():
        return
    lines = opt_path.read_text(encoding="utf-8", errors="replace").splitlines()
    current = dict(line.split(":", 1) for line in lines if ":" in line)
    try:
        backup = json.loads(backup_path.read_text(encoding="utf-8"))
        if not isinstance(backup, dict):
            backup = {}
    except (OSError, ValueError):
        backup = {}
    wanted = {}
    for mid, pairs in _OPTIONS_SYNC_MAP.items():
        if (modules.get(mid) or {}).get("enabled", False):
            wanted.update({key: on for key, on, _off in pairs})
    updates = {}
    for key, record in list(backup.items()):
        if not isinstance(record, dict):
            backup.pop(key, None)
            continue
        if key not in wanted:
            if current.get(key) == record.get("applied"):
                updates[key] = record.get("original")
            backup.pop(key, None)
    for key, value in wanted.items():
        if key not in backup:
            backup[key] = {"original": current.get(key), "applied": value}
        else:
            if current.get(key) != backup[key].get("applied"):
                backup[key]["original"] = current.get(key)
            backup[key]["applied"] = value
        updates[key] = value
    seen = set()
    out = []
    for line in lines:
        key = line.split(":", 1)[0] if ":" in line else None
        if key in updates:
            if key not in seen and updates[key] is not None:
                out.append(f"{key}:{updates[key]}")
            seen.add(key)
        else:
            out.append(line)
    out.extend(f"{k}:{v}" for k, v in updates.items() if k not in seen and v is not None)
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=backup_path.parent, delete=False) as f:
        backup_temp = Path(f.name)
        json.dump(backup, f, indent=2)
    os.replace(backup_temp, backup_path)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=game_dir, delete=False) as f:
        temp_path = Path(f.name)
        f.write("\n".join(out) + "\n")
    os.replace(temp_path, opt_path)


def _chroma_hex(phase_offset: float = 0.0) -> str:
    t = (time.monotonic() * 1.35 + phase_offset) % (2.0 * math.pi)
    r = int(145 + 105 * math.sin(t))
    g = int(145 + 105 * math.sin(t + 2.094))
    b = int(145 + 105 * math.sin(t + 4.188))
    return f"#{r:02X}{g:02X}{b:02X}"


def _read_latest_server_ip(game_dir: Path) -> str:
    log_file = game_dir / "logs" / "latest.log"
    if not log_file.is_file():
        return "Singleplayer"
    try:
        raw = log_file.read_text(encoding="utf-8", errors="ignore")[-16000:]
        matches = re.findall(r"Connecting to ([A-Za-z0-9._-]+)(?:,\s*(\d+))?", raw)
        if matches:
            host, port = matches[-1]
            return f"{host}:{port}" if port and port != "25565" else host
    except OSError:
        pass
    return "Singleplayer"


def _process_alive(pid: int) -> bool:
    """Check liveness without sending a termination signal on Windows."""
    if pid <= 0:
        return True
    if os.name == "nt":
        try:
            import psutil
            return psutil.pid_exists(pid)
        except ImportError:
            kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
            kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
            kernel.OpenProcess.restype = ctypes.c_void_p
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
            handle = kernel.OpenProcess(0x1000, 0, pid)
            if not handle:
                return kernel.GetLastError() == 5  # Access denied is not proof of exit.
            try:
                code = ctypes.c_ulong()
                return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
            finally:
                kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except ProcessLookupError:
        return False


class _CpuSampler:
    def __init__(self) -> None:
        self._prev_idle = 0
        self._prev_total = 0
        try:
            import psutil
            self._psutil = psutil
            psutil.cpu_percent(interval=None)  # Prime the non-blocking sampler.
        except ImportError:
            self._psutil = None

    def sample_pct(self) -> int | None:
        if self._psutil is not None:
            try:
                return max(0, min(100, round(self._psutil.cpu_percent(interval=None))))
            except Exception:
                pass
        try:
            vals = [int(x) for x in Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0].split()[1:9]]
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            total = sum(vals)
            d_idle = idle - self._prev_idle
            d_total = total - self._prev_total
            self._prev_idle, self._prev_total = idle, total
            if d_total <= 0:
                return None
            return max(0, min(100, int(100 * (d_total - d_idle) / d_total)))
        except (OSError, ValueError, IndexError):
            return None


class _InputTracker:
    """Lightweight multi-backend tracker for Right Shift, WASD/Space keystrokes, and LMB/RMB CPS."""

    KEY_RIGHTSHIFT = 54
    KEY_W = 17
    KEY_A = 30
    KEY_S = 31
    KEY_D = 32
    KEY_SPACE = 57
    BTN_LEFT = 272
    BTN_RIGHT = 273

    def __init__(self) -> None:
        self._win32 = False
        self._user32 = None
        self._evdev_fds: list[int] = []
        self._x11 = None
        self._display = None
        self._root_win = 0
        self._keymap_buf = None
        self._x11_kcs: dict[str, int] = {}
        self.backends: list[str] = []
        self._evdev_buf = bytearray(96)
        self._lmb_times: deque[float] = deque(maxlen=64)
        self._rmb_times: deque[float] = deque(maxlen=64)
        self._prev_lmb = False
        self._prev_rmb = False
        self.keys_down: dict[str, bool] = {"W": False, "A": False, "S": False, "D": False, "SPACE": False, "LMB": False, "RMB": False}

        if os.name == "nt":
            try:
                self._user32 = ctypes.windll.user32  # type: ignore[attr-defined]
                self._win32 = True
                self.backends.append("win32")
            except Exception:
                pass
        else:
            self._init_evdev()
            self._init_x11()

    def _init_evdev(self) -> None:
        for dev in sorted(glob.glob("/dev/input/event*")):
            fd = None
            try:
                fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
                buf = bytearray(96)
                fcntl.ioctl(fd, 0x80604518, buf)
                self._evdev_fds.append(fd)
            except Exception:
                try:
                    if fd is not None:
                        os.close(fd)
                except Exception:
                    pass
        if self._evdev_fds:
            self.backends.append(f"evdev({len(self._evdev_fds)})")

    def _init_x11(self) -> None:
        if not os.environ.get("DISPLAY"):
            return
        for lib_name in ("libX11.so.6", "libX11.so"):
            try:
                x11 = ctypes.cdll.LoadLibrary(lib_name)
                x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
                x11.XOpenDisplay.restype = ctypes.c_void_p
                x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
                x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
                x11.XDefaultRootWindow.restype = ctypes.c_ulong
                x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                x11.XKeysymToKeycode.restype = ctypes.c_uint
                x11.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.c_char * 32]
                x11.XQueryKeymap.restype = ctypes.c_int
                x11.XQueryPointer.argtypes = [
                    ctypes.c_void_p, ctypes.c_ulong,
                    ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
                    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                    ctypes.POINTER(ctypes.c_uint),
                ]
                x11.XQueryPointer.restype = ctypes.c_int

                disp = x11.XOpenDisplay(None)
                if not disp:
                    continue
                for k, sym in (("RSHIFT", 0xFFE2), ("W", 0x0077), ("A", 0x0061), ("S", 0x0073), ("D", 0x0064), ("SPACE", 0x0020)):
                    kc = int(x11.XKeysymToKeycode(disp, sym))
                    if 0 < kc < 256:
                        self._x11_kcs[k] = kc
                self._x11 = x11
                self._display = disp
                self._root_win = int(x11.XDefaultRootWindow(disp))
                self._keymap_buf = (ctypes.c_char * 32)()
                self.backends.append("x11")
                return
            except Exception:
                continue

    def _evdev_bit(self, code: int) -> bool:
        idx = code >> 3
        bit = 1 << (code & 7)
        return idx < len(self._evdev_buf) and bool(self._evdev_buf[idx] & bit)

    def poll(self, track_keys_and_cps: bool = False) -> bool:
        rshift = False
        now = time.monotonic()
        lmb = False
        rmb = False
        kd = self.keys_down
        if track_keys_and_cps:
            kd["W"] = kd["A"] = kd["S"] = kd["D"] = kd["SPACE"] = False

        if self._win32 and self._user32 is not None:
            rshift = bool(self._user32.GetAsyncKeyState(0xA1) & 0x8000)
            if track_keys_and_cps:
                kd["W"] = bool(self._user32.GetAsyncKeyState(0x57) & 0x8000)
                kd["A"] = bool(self._user32.GetAsyncKeyState(0x41) & 0x8000)
                kd["S"] = bool(self._user32.GetAsyncKeyState(0x53) & 0x8000)
                kd["D"] = bool(self._user32.GetAsyncKeyState(0x44) & 0x8000)
                kd["SPACE"] = bool(self._user32.GetAsyncKeyState(0x20) & 0x8000)
                lmb = bool(self._user32.GetAsyncKeyState(0x01) & 0x8000)
                rmb = bool(self._user32.GetAsyncKeyState(0x02) & 0x8000)
        else:
            for fd in self._evdev_fds:
                try:
                    fcntl.ioctl(fd, 0x80604518, self._evdev_buf)
                    if self._evdev_bit(self.KEY_RIGHTSHIFT):
                        rshift = True
                    if track_keys_and_cps:
                        if self._evdev_bit(self.KEY_W):
                            kd["W"] = True
                        if self._evdev_bit(self.KEY_A):
                            kd["A"] = True
                        if self._evdev_bit(self.KEY_S):
                            kd["S"] = True
                        if self._evdev_bit(self.KEY_D):
                            kd["D"] = True
                        if self._evdev_bit(self.KEY_SPACE):
                            kd["SPACE"] = True
                        if self._evdev_bit(self.BTN_LEFT):
                            lmb = True
                        if self._evdev_bit(self.BTN_RIGHT):
                            rmb = True
                except Exception:
                    pass

            if self._x11 is not None and self._display is not None and self._keymap_buf is not None:
                try:
                    self._x11.XQueryKeymap(self._display, self._keymap_buf)
                    raw = bytes(self._keymap_buf)
                    kc_r = self._x11_kcs.get("RSHIFT", 0)
                    if kc_r and (raw[kc_r >> 3] & (1 << (kc_r & 7))):
                        rshift = True
                    if track_keys_and_cps:
                        for k in ("W", "A", "S", "D", "SPACE"):
                            kc = self._x11_kcs.get(k, 0)
                            if kc and (raw[kc >> 3] & (1 << (kc & 7))):
                                kd[k] = True
                        r_ret, c_ret = ctypes.c_ulong(), ctypes.c_ulong()
                        rx, ry, wx, wy = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
                        mask = ctypes.c_uint()
                        self._x11.XQueryPointer(
                            self._display, self._root_win,
                            ctypes.byref(r_ret), ctypes.byref(c_ret),
                            ctypes.byref(rx), ctypes.byref(ry),
                            ctypes.byref(wx), ctypes.byref(wy),
                            ctypes.byref(mask),
                        )
                        if mask.value & (1 << 8):
                            lmb = True
                        if mask.value & (1 << 10):
                            rmb = True
                except Exception:
                    pass

        if track_keys_and_cps:
            kd["LMB"] = lmb
            kd["RMB"] = rmb
            if lmb and not self._prev_lmb:
                self._lmb_times.append(now)
            if rmb and not self._prev_rmb:
                self._rmb_times.append(now)
            self._prev_lmb = lmb
            self._prev_rmb = rmb
            cutoff = now - 1.0
            while self._lmb_times and self._lmb_times[0] < cutoff:
                self._lmb_times.popleft()
            while self._rmb_times and self._rmb_times[0] < cutoff:
                self._rmb_times.popleft()

        return rshift

    def get_cps(self) -> tuple[int, int]:
        return len(self._lmb_times), len(self._rmb_times)

    def close(self) -> None:
        for fd in self._evdev_fds:
            try:
                os.close(fd)
            except Exception:
                pass
        self._evdev_fds.clear()
        if self._x11 is not None and self._display is not None:
            try:
                self._x11.XCloseDisplay(self._display)
            except Exception:
                pass
            self._display = None


def run_overlay(cfg_path_str: str, mc_pid: int = 0) -> int:
    """Start Obsidian Client Shift GUI + Canvas HUD Editor."""
    try:
        from PySide6 import QtCore, QtGui, QtWidgets  # type: ignore[import-not-found]
    except Exception:
        try:
            from PyQt6 import QtCore, QtGui, QtWidgets  # type: ignore[import-not-found]
        except Exception:
            print("Shift overlay requires PySide6 or PyQt6; install requirements.txt", file=sys.stderr)
            return 1

    cfg_path = Path(cfg_path_str)
    game_dir = cfg_path.parent.parent
    flag_path = cfg_path.parent / "obsidian-shiftgui-toggle.flag"
    live_hud_path = cfg_path.parent / "obsidian-hud-live.json"
    state = _load_cfg(cfg_path)
    tracker = _InputTracker()
    cpu_sampler = _CpuSampler()
    session_start = time.monotonic()

    app = QtWidgets.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    screen = app.primaryScreen().geometry()
    is_xcb = app.platformName() == "xcb"

    live_stats: dict[str, Any] = {
        "fps": 0,
        "mem_used_mb": 0,
        "mem_max_mb": 0,
        "ping_ms": 0,
        "cpu_pct": None,
        "server_ip": "Singleplayer",
        "focused": 1,
        "wx": screen.x(),
        "wy": screen.y(),
        "ww": screen.width(),
        "wh": screen.height(),
    }
    stop_evt = threading.Event()

    def _bg_worker() -> None:
        tick = 0
        while not stop_evt.is_set():
            live_stats["cpu_pct"] = cpu_sampler.sample_pct()
            tick += 1
            stop_evt.wait(2.0)

    threading.Thread(target=_bg_worker, daemon=True).start()

    def _mc_rect() -> tuple[int, int, int, int]:
        ww = int(live_stats.get("ww") or 0)
        wh = int(live_stats.get("wh") or 0)
        if ww >= 320 and wh >= 240:
            return int(live_stats.get("wx") or 0), int(live_stats.get("wy") or 0), ww, wh
        return screen.x(), screen.y(), screen.width(), screen.height()

    def _overlay_flags(click_through: bool) -> Any:
        if is_xcb:
            fl = (
                QtCore.Qt.WindowType.BypassWindowManagerHint
                | QtCore.Qt.WindowType.FramelessWindowHint
                | QtCore.Qt.WindowType.WindowStaysOnTopHint
                | QtCore.Qt.WindowType.Tool
            )
        else:
            fl = (
                QtCore.Qt.WindowType.Window
                | QtCore.Qt.WindowType.FramelessWindowHint
                | QtCore.Qt.WindowType.WindowStaysOnTopHint
                | QtCore.Qt.WindowType.Tool
            )
        if click_through:
            fl |= QtCore.Qt.WindowType.WindowTransparentForInput
            fl |= QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        return fl

    class VectorGlyph(QtWidgets.QWidget):
        """Minimalist vector icon drawn with QPainter (zero emojis)."""

        def __init__(self, kind: str, color: str = "#C4B5FD", size: int = 20) -> None:
            super().__init__()
            self._kind = kind
            self._color = color
            self.setFixedSize(size, size)

        def paintEvent(self, _e: Any) -> None:
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
            pen = QtGui.QPen(QtGui.QColor(self._color), 1.8)
            pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            w, h = self.width(), self.height()
            cx, cy = w / 2, h / 2
            k = self._kind

            if k == "logo":
                pts = [QtCore.QPointF(cx, 2), QtCore.QPointF(w - 2, cy), QtCore.QPointF(cx, h - 2), QtCore.QPointF(2, cy)]
                p.setBrush(QtGui.QColor(self._color))
                p.drawPolygon(QtGui.QPolygonF(pts))
            elif k == "fps":
                p.drawLine(4, h - 5, 8, int(cy + 1))
                p.drawLine(8, int(cy + 1), 12, int(cy + 3))
                p.drawLine(12, int(cy + 3), w - 4, 4)
            elif k == "keys":
                p.drawRoundedRect(QtCore.QRectF(7, 3, 6, 6), 1.5, 1.5)
                p.drawRoundedRect(QtCore.QRectF(2, 11, 5, 6), 1.5, 1.5)
                p.drawRoundedRect(QtCore.QRectF(7.5, 11, 5, 6), 1.5, 1.5)
                p.drawRoundedRect(QtCore.QRectF(13, 11, 5, 6), 1.5, 1.5)
            elif k in ("cps", "mouse"):
                p.drawRoundedRect(QtCore.QRectF(5, 3, 10, 14), 5, 5)
                p.drawLine(10, 3, 10, 9)
            elif k == "ping":
                p.drawLine(4, 15, 4, 13)
                p.drawLine(8, 15, 8, 10)
                p.drawLine(12, 15, 12, 7)
                p.drawLine(16, 15, 16, 4)
            elif k in ("ram", "cpu"):
                p.drawRoundedRect(QtCore.QRectF(5, 5, 10, 10), 2, 2)
                for off in (7, 13):
                    p.drawLine(off, 2, off, 5)
                    p.drawLine(off, 15, off, 18)
            elif k in ("clock", "timer"):
                p.drawEllipse(QtCore.QPointF(cx, cy), 7, 7)
                p.drawLine(int(cx), int(cy), int(cx), 6)
                p.drawLine(int(cx), int(cy), 14, int(cy))
            elif k == "crosshair":
                p.drawLine(3, int(cy), 7, int(cy))
                p.drawLine(13, int(cy), 17, int(cy))
                p.drawLine(int(cx), 3, int(cx), 7)
                p.drawLine(int(cx), 13, int(cx), 17)
            elif k == "sun":
                p.drawEllipse(QtCore.QPointF(cx, cy), 4, 4)
                for ang in range(0, 360, 60):
                    rad = math.radians(ang)
                    p.drawLine(
                        QtCore.QPointF(cx + 6 * math.cos(rad), cy + 6 * math.sin(rad)),
                        QtCore.QPointF(cx + 8 * math.cos(rad), cy + 8 * math.sin(rad)),
                    )
            else:
                p.drawRoundedRect(QtCore.QRectF(4, 4, 12, 12), 3, 3)
                p.drawEllipse(QtCore.QPointF(cx, cy), 2, 2)
            p.end()

    class PillSwitch(QtWidgets.QWidget):
        """Sleek Lunar/iOS-style animated pill toggle switch."""

        toggled = QtCore.Signal(bool) if hasattr(QtCore, "Signal") else QtCore.pyqtSignal(bool)  # type: ignore[attr-defined]

        def __init__(self, checked: bool = False, accent: str = "#9161FF") -> None:
            super().__init__()
            self._checked = checked
            self._accent = accent
            self.setFixedSize(40, 22)
            self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

        def set_state(self, checked: bool, accent: str) -> None:
            self._checked = checked
            self._accent = accent
            self.update()

        def mousePressEvent(self, event: Any) -> None:
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                self._checked = not self._checked
                self.update()
                self.toggled.emit(self._checked)

        def paintEvent(self, _e: Any) -> None:
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
            bg = QtGui.QColor(self._accent) if self._checked else QtGui.QColor(255, 255, 255, 34)
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(0, 0, self.width(), self.height(), 11, 11)
            knob_x = self.width() - 19 if self._checked else 3
            p.setBrush(QtGui.QColor("#0B0D14") if (self._checked and self._accent.upper() == "#FFFFFF") else QtGui.QColor("#FFFFFF"))
            p.drawEllipse(knob_x, 3, 16, 16)
            p.end()

    # ---- HUD WIDGETS (click-through during gameplay; seamlessly reparented into EditHudCanvas when editing) ----
    class CleanTextHud(QtWidgets.QWidget):
        """Ultra-clean Lunar-style typographic HUD pill."""

        def __init__(self, mod_id: str) -> None:
            super().__init__()
            self.mod_id = mod_id
            self._last_text = ""
            self._last_style = ""
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setWindowFlags(_overlay_flags(click_through=True))
            lay = QtWidgets.QVBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            self.lbl = QtWidgets.QLabel(self)
            self.lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(self.lbl)

        def render_hud(self, text: str, mcfg: dict[str, Any], accent: str, bg_op: float, chroma: bool, border_on: bool) -> None:
            scale = max(0.75, min(1.75, float(mcfg.get("scale", 1.0))))
            use_bg = bool(mcfg.get("bg", True))
            use_ch = chroma or bool(mcfg.get("chroma", False))
            fg = _chroma_hex(hash(self.mod_id) % 5) if use_ch else "#F8F7FC"
            alpha = int(max(0.0, min(1.0, bg_op)) * 225) if use_bg else 0
            bg_css = f"rgba(8, 9, 13, {alpha})" if use_bg else "transparent"
            bdr_css = f"1px solid {accent}" if (border_on and use_bg) else ("1px solid rgba(255,255,255,0.07)" if use_bg else "none")
            fs = max(10, int(12.5 * scale))
            pv, ph = max(3, int(5 * scale)), max(7, int(11 * scale))
            style = (
                f"QLabel {{ background: {bg_css}; color: {fg}; border: {bdr_css}; border-radius: 6px; "
                f"padding: {pv}px {ph}px; font-family: 'Inter', 'Segoe UI', sans-serif; font-size: {fs}px; font-weight: 700; }}"
            )
            if style != self._last_style:
                self._last_style = style
                self.lbl.setStyleSheet(style)
            if text != self._last_text:
                self._last_text = text
                self.lbl.setText(text)
            self.adjustSize()

    class CleanKeystrokesHud(QtWidgets.QWidget):
        """Authentic Lunar-style flat translucent glass keycaps (W A S D, LMB/RMB + CPS, SPACE)."""

        def __init__(self) -> None:
            super().__init__()
            self.mod_id = "keystrokes"
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setWindowFlags(_overlay_flags(click_through=True))
            self._tiles: dict[str, QtWidgets.QLabel] = {}
            self._last_render_key: Any = None
            grid = QtWidgets.QGridLayout(self)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(3)

            def _mk(key: str, txt: str) -> QtWidgets.QLabel:
                l = QtWidgets.QLabel(txt)
                l.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self._tiles[key] = l
                return l

            grid.addWidget(_mk("W", "W"), 0, 2, 1, 2)
            grid.addWidget(_mk("A", "A"), 1, 0, 1, 2)
            grid.addWidget(_mk("S", "S"), 1, 2, 1, 2)
            grid.addWidget(_mk("D", "D"), 1, 4, 1, 2)
            grid.addWidget(_mk("LMB", "LMB\n0 CPS"), 2, 0, 1, 3)
            grid.addWidget(_mk("RMB", "RMB\n0 CPS"), 2, 3, 1, 3)
            grid.addWidget(_mk("SPACE", "━━━━"), 3, 0, 1, 6)

        def render_hud(self, mcfg: dict[str, Any], accent: str, bg_op: float, chroma: bool) -> None:
            scale = max(0.75, min(1.5, float(mcfg.get("scale", 1.0))))
            use_ch = chroma or bool(mcfg.get("chroma", False))
            active_bg = _chroma_hex(0.0) if use_ch else "#FFFFFF"
            alpha = int(max(0.25, min(1.0, bg_op)) * 215)
            kd = tracker.keys_down
            lmb_c, rmb_c = tracker.get_cps()
            render_key = (scale, active_bg, alpha, tuple(sorted(kd.items())), lmb_c, rmb_c)
            if render_key == self._last_render_key:
                return
            self._last_render_key = render_key
            self._tiles["LMB"].setText(f"LMB\n{lmb_c} CPS")
            self._tiles["RMB"].setText(f"RMB\n{rmb_c} CPS")

            ks = int(38 * scale)
            mw, mh = int(59 * scale), int(30 * scale)
            sh = int(20 * scale)
            fk = max(10, int(12.5 * scale))
            fm = max(8, int(9 * scale))

            for k, lbl in self._tiles.items():
                down = bool(kd.get(k, False))
                bg = active_bg if down else f"rgba(8, 9, 13, {alpha})"
                fg = "#08090D" if down else "#F8F7FC"
                bdr = "1px solid rgba(255,255,255,0.08)" if not down else "none"
                if k in ("W", "A", "S", "D"):
                    lbl.setFixedSize(ks, ks)
                    fs = fk
                elif k in ("LMB", "RMB"):
                    lbl.setFixedSize(mw, mh)
                    fs = fm
                else:
                    lbl.setFixedSize(ks * 3 + 6, sh)
                    fs = max(8, int(10 * scale))
                lbl.setStyleSheet(
                    f"QLabel {{ background: {bg}; color: {fg}; border: {bdr}; border-radius: 5px; "
                    f"font-family: 'Inter', 'Segoe UI', sans-serif; font-size: {fs}px; font-weight: 700; }}"
                )
            self.adjustSize()

    class CleanCrosshairHud(QtWidgets.QWidget):
        """Precision anti-aliased vector crosshair centered strictly on Minecraft."""

        def __init__(self) -> None:
            super().__init__()
            self.mod_id = "crosshair"
            self._color = "#FFFFFF"
            self._arm = 7
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setWindowFlags(_overlay_flags(click_through=True))
            self.setFixedSize(30, 30)

        def render_hud(self, mcfg: dict[str, Any], accent: str, chroma: bool) -> None:
            scale = max(0.7, min(1.7, float(mcfg.get("scale", 1.0))))
            self._arm = max(4, min(12, int(7 * scale)))
            self._color = _chroma_hex(0.0) if (chroma or mcfg.get("chroma")) else "#FFFFFF"
            self.update()

        def paintEvent(self, _e: Any) -> None:
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
            cx, cy = self.width() // 2, self.height() // 2
            gap, arm = 2, self._arm
            for pw, col in ((3.2, QtGui.QColor(0, 0, 0, 210)), (1.6, QtGui.QColor(self._color))):
                pen = QtGui.QPen(col, pw)
                pen.setCapStyle(QtCore.Qt.PenCapStyle.FlatCap)
                p.setPen(pen)
                p.drawLine(cx - gap - arm, cy, cx - gap, cy)
                p.drawLine(cx + gap, cy, cx + gap + arm, cy)
                p.drawLine(cx, cy - gap - arm, cx, cy - gap)
                p.drawLine(cx, cy + gap, cx, cy + gap + arm)
            p.end()

    class EditHudCanvas(QtWidgets.QWidget):
        """Full-MC-window interactive HUD editor canvas — captures pointer focus so Minecraft NEVER grabs/locks mouse!"""

        def __init__(self, manager: Any) -> None:
            super().__init__()
            self.mgr = manager
            self._drag_mid: str | None = None
            self._drag_off: Any = None
            self._snap_cx = False
            self._snap_cy = False
            self._boxes: dict[str, QtCore.QRect] = {}

            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setWindowFlags(_overlay_flags(click_through=False))
            self.setMouseTracking(True)

            # Bottom-center sleek floating dock inside canvas
            self.dock = QtWidgets.QFrame(self)
            self.dock.setStyleSheet(
                "QFrame { background: rgba(11, 13, 21, 242); border: 1px solid rgba(255,255,255,0.12); border-radius: 12px; }"
                "QPushButton { background: rgba(255,255,255,0.07); color: #F5F3FA; border: 1px solid rgba(255,255,255,0.10); "
                "border-radius: 8px; padding: 7px 14px; font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 700; }"
                "QPushButton:hover { background: rgba(255,255,255,0.14); }"
            )
            dl = QtWidgets.QHBoxLayout(self.dock)
            dl.setContentsMargins(10, 8, 10, 8)
            dl.setSpacing(8)

            self.snap_btn = QtWidgets.QPushButton("Snap: ON")
            self.snap_btn.clicked.connect(self.mgr._toggle_snap_grid)
            dl.addWidget(self.snap_btn)

            reset_btn = QtWidgets.QPushButton("Reset Positions")
            reset_btn.clicked.connect(self.mgr._reset_hud_positions)
            dl.addWidget(reset_btn)

            mods_btn = QtWidgets.QPushButton("Mods Menu")
            mods_btn.clicked.connect(self.mgr.exit_edit_hud_to_menu)
            dl.addWidget(mods_btn)

            done_btn = QtWidgets.QPushButton("Done")
            done_btn.setStyleSheet(
                "QPushButton { background: #9161FF; color: #FFFFFF; border: none; border-radius: 8px; padding: 7px 18px; font-weight: 800; }"
                "QPushButton:hover { background: #7C4DFF; }"
            )
            done_btn.clicked.connect(self.mgr.exit_edit_hud_to_game)
            dl.addWidget(done_btn)
            self.dock.adjustSize()

        def open_over_mc(self) -> None:
            wx, wy, ww, wh = _mc_rect()
            self.setGeometry(wx, wy, ww, wh)
            self.snap_btn.setText("Snap: ON" if state.get("snap_grid", True) else "Snap: OFF")
            self.dock.adjustSize()
            self.dock.move((ww - self.dock.width()) // 2, wh - self.dock.height() - 22)
            self.rebuild_boxes()
            self.showNormal()
            self.raise_()
            self.activateWindow()
            self.setFocus()
            self.update()

        def rebuild_boxes(self) -> None:
            self._boxes.clear()
            mods = state.get("modules") or {}
            ww, wh = self.width(), self.height()
            for mid in HUD_MODULES:
                if mid == "crosshair":
                    continue
                mcfg = mods.get(mid) or {}
                if not mcfg.get("enabled"):
                    continue
                win = self.mgr.hud_windows.get(mid)
                bw = win.width() if win is not None and win.width() > 20 else 110
                bh = win.height() if win is not None and win.height() > 16 else 28
                rx = max(4, min(max(4, ww - bw - 4), int(ww * float(mcfg.get("x", 2)) / 100.0)))
                ry = max(4, min(max(4, wh - bh - 4), int(wh * float(mcfg.get("y", 3)) / 100.0)))
                self._boxes[mid] = QtCore.QRect(rx, ry, bw, bh)

        def paintEvent(self, _e: Any) -> None:
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
            # Sleek translucent backdrop covering ONLY the Minecraft window
            p.fillRect(self.rect(), QtGui.QColor(8, 9, 13, 128))
            accent = QtGui.QColor(state.get("accent_color") or "#9161FF")

            # Subtle center snap guide lines when near center
            if self._snap_cx:
                p.setPen(QtGui.QPen(accent, 1.2, QtCore.Qt.PenStyle.DashLine))
                p.drawLine(self.width() // 2, 0, self.width() // 2, self.height())
            if self._snap_cy:
                p.setPen(QtGui.QPen(accent, 1.2, QtCore.Qt.PenStyle.DashLine))
                p.drawLine(0, self.height() // 2, self.width(), self.height() // 2)

            # Draw crisp interactive drag frames around every enabled HUD widget
            for mid, rect in self._boxes.items():
                selected = mid == self._drag_mid
                fill = QtGui.QColor(145, 97, 255, 55) if selected else QtGui.QColor(15, 18, 28, 175)
                bdr = accent if selected else QtGui.QColor(255, 255, 255, 120)
                p.setBrush(fill)
                p.setPen(QtGui.QPen(bdr, 1.6 if selected else 1.1, QtCore.Qt.PenStyle.SolidLine if selected else QtCore.Qt.PenStyle.DashLine))
                p.drawRoundedRect(rect, 6, 6)

                # Clean title + live label preview inside drag box
                p.setPen(QtGui.QColor("#F8F7FC"))
                font = QtGui.QFont("Inter", 10, QtGui.QFont.Weight.Bold)
                p.setFont(font)
                label = HUD_MODULES[mid][0].upper() if mid == "keystrokes" else self.mgr._format_hud_text(mid)
                p.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, label)
            p.end()

        def mousePressEvent(self, event: Any) -> None:
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                pos = event.position().toPoint()
                for mid, rect in reversed(list(self._boxes.items())):
                    if rect.contains(pos):
                        self._drag_mid = mid
                        self._drag_off = pos - rect.topLeft()
                        self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
                        self.update()
                        return

        def mouseMoveEvent(self, event: Any) -> None:
            pos = event.position().toPoint()
            if self._drag_mid is None:
                hover = any(r.contains(pos) for r in self._boxes.values())
                self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor if hover else QtCore.Qt.CursorShape.ArrowCursor)
                return
            rect = self._boxes[self._drag_mid]
            nx = max(0, min(self.width() - rect.width(), pos.x() - self._drag_off.x()))
            ny = max(0, min(self.height() - rect.height(), pos.y() - self._drag_off.y()))
            self._snap_cx = False
            self._snap_cy = False
            if state.get("snap_grid", True):
                # Magnetic center snap (within 10px)
                if abs((nx + rect.width() // 2) - self.width() // 2) < 10:
                    nx = (self.width() - rect.width()) // 2
                    self._snap_cx = True
                if abs((ny + rect.height() // 2) - self.height() // 2) < 10:
                    ny = (self.height() - rect.height()) // 2
                    self._snap_cy = True
                if not self._snap_cx:
                    sx = max(1, self.width() // 50)
                    nx = round(nx / sx) * sx
                if not self._snap_cy:
                    sy = max(1, self.height() // 50)
                    ny = round(ny / sy) * sy
            rect.moveTo(nx, ny)
            self.update()

        def mouseReleaseEvent(self, event: Any) -> None:
            if self._drag_mid is not None:
                mid = self._drag_mid
                rect = self._boxes[mid]
                xp = round((rect.x() / max(1, self.width())) * 100.0, 1)
                yp = round((rect.y() / max(1, self.height())) * 100.0, 1)
                self.mgr._on_hud_moved(mid, max(0.0, min(98.0, xp)), max(0.0, min(98.0, yp)))
                self._drag_mid = None
                self._snap_cx = False
                self._snap_cy = False
                self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
                self.update()

        def keyPressEvent(self, event: Any) -> None:
            if event.key() == QtCore.Qt.Key.Key_Escape:
                self.mgr.exit_edit_hud_to_game()

    class ObsidianShiftMenu(QtWidgets.QWidget):
        """Clean Lunar/Feather Black Diamond Shift GUI Menu + Live HUD Engine."""

        def __init__(self) -> None:
            super().__init__()
            self.menu_open = False
            self.edit_hud_mode = False
            self.active_tab = "hud"
            self._prev_rshift = False
            self._last_toggle_at = 0.0
            self._last_cfg_mtime = cfg_path.stat().st_mtime if cfg_path.is_file() else 0.0
            self._menu_built = False

            self.hud_windows: dict[str, QtWidgets.QWidget] = {}
            self.card_widgets: dict[str, QtWidgets.QFrame] = {}
            self.switches: dict[str, PillSwitch] = {}
            self.tab_btns: dict[str, QtWidgets.QPushButton] = {}

            self.setWindowTitle("Obsidian Client")
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setWindowFlags(_overlay_flags(click_through=False))
            self._fit_to_mc()
            self.hide()

            self.edit_canvas = EditHudCanvas(self)
            self.edit_canvas.hide()

            self._sync_hud_windows()

            self._input_timer = QtCore.QTimer(self)
            self._input_timer.timeout.connect(self._poll_inputs)
            self._input_timer.start(25)

            self._hud_timer = QtCore.QTimer(self)
            self._hud_timer.timeout.connect(self._refresh_live_huds)
            self._hud_timer.start(90)

            self._pid_timer = QtCore.QTimer(self)
            self._pid_timer.timeout.connect(self._tick_housekeeping)
            self._pid_timer.start(2000)

        def _fit_to_mc(self) -> None:
            wx, wy, ww, wh = _mc_rect()
            w = min(880, max(540, int(ww * 0.78)))
            h = min(560, max(360, int(wh * 0.78)))
            self.setGeometry(wx + max(0, (ww - w) // 2), wy + max(0, (wh - h) // 2), w, h)

        def _ensure_mod(self, mid: str) -> dict[str, Any]:
            mods = state.setdefault("modules", {})
            if mid not in mods or not isinstance(mods[mid], dict):
                mods[mid] = {"id": mid, "enabled": False, "x": 2, "y": 3, "scale": 1.0, "bg": True, "chroma": False}
            return mods[mid]

        def _on_hud_moved(self, mid: str, xp: float, yp: float) -> None:
            m = self._ensure_mod(mid)
            m["x"] = xp
            m["y"] = yp
            _save_cfg(cfg_path, state)
            self._last_cfg_mtime = cfg_path.stat().st_mtime if cfg_path.is_file() else 0.0

        def _should_show_huds(self) -> bool:
            # Hide individual floating pills while EditHudCanvas draws them cleanly, OR when user Alt-Tabs away
            if self.edit_hud_mode:
                return False
            return bool(live_stats.get("focused", 1)) or self.menu_open

        def _format_hud_text(self, mid: str) -> str:
            fps = int(live_stats.get("fps", 0))
            used = int(live_stats.get("mem_used_mb", 0))
            maxm = int(live_stats.get("mem_max_mb", 0))
            ping = int(live_stats.get("ping_ms", 0))
            cpu = live_stats.get("cpu_pct")
            lmb, rmb = tracker.get_cps()
            if mid == "fps":
                return f"{fps} FPS" if fps > 0 else "-- FPS"
            if mid == "cps":
                return f"{lmb} | {rmb} CPS"
            if mid == "ping":
                return f"{ping} ms" if ping > 0 else "-- ms"
            if mid == "memory":
                pct = int((used * 100) / maxm) if maxm > 0 else 0
                return f"RAM {pct}%" if maxm > 0 else "RAM --"
            if mid == "cpu_hud":
                return f"CPU {cpu}%" if cpu is not None else "CPU --"
            if mid == "clock":
                return time.strftime("%H:%M")
            if mid == "playtime":
                el = int(time.monotonic() - session_start)
                hh, rem = divmod(el, 3600)
                mm, ss = divmod(rem, 60)
                return f"{hh:02d}:{mm:02d}:{ss:02d}"
            if mid == "server_ip":
                return str(live_stats.get("server_ip", "Singleplayer"))
            if mid == "togglesprint":
                return "Sprint: toggle mode (restart to apply)"
            if mid == "togglesneak":
                return "Sneak: toggle mode (restart to apply)"
            return HUD_MODULES.get(mid, (mid, "", ""))[0]

        def _sync_hud_windows(self) -> None:
            show_any = self._should_show_huds()
            mods = state.get("modules") or {}
            accent = state.get("accent_color") or "#9161FF"
            bg_op = float(state.get("bg_opacity", 0.58))
            chroma = bool(state.get("global_chroma", False))
            bdr = bool(state.get("hud_border", False))
            wx, wy, ww, wh = _mc_rect()

            for mid in HUD_MODULES:
                mcfg = mods.get(mid) or {}
                enabled = bool(mcfg.get("enabled", False))
                win = self.hud_windows.get(mid)
                if enabled:
                    if win is None:
                        if mid == "keystrokes":
                            win = CleanKeystrokesHud()
                        elif mid == "crosshair":
                            win = CleanCrosshairHud()
                        else:
                            win = CleanTextHud(mid)
                        self.hud_windows[mid] = win
                    self._render_one_hud(mid, win, mcfg, accent, bg_op, chroma, bdr)
                    if mid == "crosshair":
                        win.move(wx + (ww - win.width()) // 2, wy + (wh - win.height()) // 2)
                    else:
                        nx = wx + max(4, min(max(4, ww - win.width() - 4), int(ww * float(mcfg.get("x", 2)) / 100.0)))
                        ny = wy + max(4, min(max(4, wh - win.height() - 4), int(wh * float(mcfg.get("y", 3)) / 100.0)))
                        win.move(nx, ny)
                    if show_any:
                        if not win.isVisible():
                            win.show()
                        win.raise_()
                    elif win.isVisible():
                        win.hide()
                elif win is not None and win.isVisible():
                    win.hide()

        def _render_one_hud(self, mid: str, win: QtWidgets.QWidget, mcfg: dict[str, Any], accent: str, bg_op: float, chroma: bool, bdr: bool) -> None:
            if isinstance(win, CleanKeystrokesHud):
                win.render_hud(mcfg, accent, bg_op, chroma)
            elif isinstance(win, CleanCrosshairHud):
                win.render_hud(mcfg, accent, chroma)
            elif isinstance(win, CleanTextHud):
                win.render_hud(self._format_hud_text(mid), mcfg, accent, bg_op, chroma, bdr)

        def _refresh_live_huds(self) -> None:
            prev_rect = _mc_rect()
            prev_foc = bool(live_stats.get("focused", 1))
            if live_hud_path.is_file():
                try:
                    raw = json.loads(live_hud_path.read_text(encoding="utf-8", errors="ignore"))
                    if isinstance(raw, dict):
                        live_stats["fps"] = int(raw.get("fps", 0) or 0)
                        live_stats["mem_used_mb"] = int(raw.get("mem_used_mb", 0) or 0)
                        live_stats["mem_max_mb"] = int(raw.get("mem_max_mb", 0) or 0)
                        if "focused" in raw:
                            live_stats["focused"] = int(raw.get("focused", 1) or 0)
                        if int(raw.get("ww", 0) or 0) >= 320 and int(raw.get("wh", 0) or 0) >= 240:
                            live_stats["wx"] = int(raw.get("wx", 0) or 0)
                            live_stats["wy"] = int(raw.get("wy", 0) or 0)
                            live_stats["ww"] = int(raw.get("ww", 0) or 0)
                            live_stats["wh"] = int(raw.get("wh", 0) or 0)
                except Exception:
                    pass

            cur_rect = _mc_rect()
            cur_foc = bool(live_stats.get("focused", 1))
            if cur_rect != prev_rect:
                if self.menu_open:
                    self._fit_to_mc()
                if self.edit_hud_mode:
                    self.edit_canvas.open_over_mc()
            if cur_foc != prev_foc or cur_rect != prev_rect:
                self._sync_hud_windows()

            if not self._should_show_huds():
                return

            mods = state.get("modules") or {}
            accent = state.get("accent_color") or "#9161FF"
            bg_op = float(state.get("bg_opacity", 0.58))
            chroma = bool(state.get("global_chroma", False))
            bdr = bool(state.get("hud_border", False))
            wx, wy, ww, wh = _mc_rect()
            for mid, win in self.hud_windows.items():
                if not win.isVisible():
                    continue
                self._render_one_hud(mid, win, mods.get(mid) or {}, accent, bg_op, chroma, bdr)
                if mid == "crosshair":
                    win.move(wx + (ww - win.width()) // 2, wy + (wh - win.height()) // 2)

        def _poll_inputs(self) -> None:
            now = time.monotonic()
            mods = state.get("modules") or {}
            need_keys = bool((mods.get("keystrokes") or {}).get("enabled")) or bool((mods.get("cps") or {}).get("enabled"))
            r_down = tracker.poll(track_keys_and_cps=need_keys)
            active_here = bool(live_stats.get("focused", 1)) or self.menu_open or self.edit_hud_mode
            if r_down and not self._prev_rshift and active_here:
                if (now - self._last_toggle_at) > 0.40:
                    self._last_toggle_at = now
                    self.toggle_menu()
            self._prev_rshift = r_down

            if flag_path.is_file():
                try:
                    flag_path.unlink(missing_ok=True)
                    if (now - self._last_toggle_at) > 0.40:
                        self._last_toggle_at = now
                        self.toggle_menu()
                except OSError:
                    pass

        def _tick_housekeeping(self) -> None:
            if mc_pid > 0 and not _process_alive(mc_pid):
                stop_evt.set()
                tracker.close()
                app.quit()
                return
            if cfg_path.is_file():
                try:
                    mt = cfg_path.stat().st_mtime
                    if mt > self._last_cfg_mtime:
                        self._last_cfg_mtime = mt
                        fresh = _load_cfg(cfg_path)
                        state.clear()
                        state.update(fresh)
                        self._sync_hud_windows()
                        if self._menu_built:
                            self._sync_switches()
                except OSError:
                    pass

        def _build_menu_ui(self) -> None:
            accent = state.get("accent_color") or "#9161FF"
            outer = QtWidgets.QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)

            self.shell = QtWidgets.QFrame(self)
            self.shell.setObjectName("Shell")
            self._apply_css(accent)
            outer.addWidget(self.shell)

            root = QtWidgets.QVBoxLayout(self.shell)
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(0)

            # ---- CLEAN TOP HEADER ----
            top = QtWidgets.QFrame()
            top.setObjectName("TopBar")
            top.setFixedHeight(58)
            tl = QtWidgets.QHBoxLayout(top)
            tl.setContentsMargins(20, 0, 18, 0)
            tl.setSpacing(12)

            logo = VectorGlyph("logo", accent, 20)
            brand = QtWidgets.QLabel("OBSIDIAN")
            brand.setStyleSheet("font-size: 14px; font-weight: 900; letter-spacing: 2.2px; color: #FFFFFF;")
            tl.addWidget(logo)
            tl.addWidget(brand)
            tl.addStretch(1)

            # Centered segmented nav
            seg = QtWidgets.QFrame()
            seg.setObjectName("SegBar")
            sl = QtWidgets.QHBoxLayout(seg)
            sl.setContentsMargins(4, 4, 4, 4)
            sl.setSpacing(4)
            for tid, tlabel in (("hud", "HUD MODS"), ("gameplay", "FPS & GAMEPLAY"), ("style", "APPEARANCE")):
                tb = QtWidgets.QPushButton(tlabel)
                tb.setProperty("segBtn", True)
                tb.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                tb.clicked.connect(lambda _=False, t=tid: self._select_tab(t))
                sl.addWidget(tb)
                self.tab_btns[tid] = tb
            tl.addWidget(seg)
            tl.addStretch(1)

            edit_btn = QtWidgets.QPushButton("EDIT HUD")
            edit_btn.setObjectName("PrimaryBtn")
            edit_btn.setFixedHeight(32)
            edit_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            edit_btn.clicked.connect(self.enter_edit_hud)
            tl.addWidget(edit_btn)

            close_btn = QtWidgets.QPushButton("×")
            close_btn.setObjectName("CloseBtn")
            close_btn.setFixedSize(32, 32)
            close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            close_btn.clicked.connect(self.toggle_menu)
            tl.addWidget(close_btn)
            root.addWidget(top)

            # ---- STACKED BODY ----
            self.stack = QtWidgets.QStackedWidget()
            root.addWidget(self.stack, 1)

            # Page 0: Mods Grid (HUD + Gameplay filtered by tab)
            mods_page = QtWidgets.QWidget()
            ml = QtWidgets.QVBoxLayout(mods_page)
            ml.setContentsMargins(20, 14, 20, 16)
            ml.setSpacing(12)

            sub_bar = QtWidgets.QHBoxLayout()
            sub_bar.setSpacing(8)
            self.search_box = QtWidgets.QLineEdit()
            self.search_box.setObjectName("SearchBox")
            self.search_box.setPlaceholderText("Search modules...")
            self.search_box.setFixedHeight(34)
            self.search_box.textChanged.connect(self._reflow_cards)
            sub_bar.addWidget(self.search_box, 1)

            for pid, plabel in (("pvp", "PvP"), ("fps", "FPS"), ("minimal", "Minimal"), ("clear", "Clear")):
                pb = QtWidgets.QPushButton(plabel)
                pb.setProperty("chipBtn", True)
                pb.setFixedHeight(30)
                pb.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                pb.clicked.connect(lambda _=False, p=pid: self._apply_preset(p))
                sub_bar.addWidget(pb)
            ml.addLayout(sub_bar)
            self.gameplay_note = QtWidgets.QLabel("Gameplay options apply on next launch. Server latency is not available yet.")
            self.gameplay_note.setWordWrap(True)
            self.gameplay_note.setStyleSheet("color: #A6A9BF; font-size: 11px;")
            ml.addWidget(self.gameplay_note)

            scroll = QtWidgets.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
            scroll.setStyleSheet("background: transparent;")
            grid_host = QtWidgets.QWidget()
            grid_host.setStyleSheet("background: transparent;")
            self.grid = QtWidgets.QGridLayout(grid_host)
            self.grid.setContentsMargins(0, 0, 4, 0)
            self.grid.setSpacing(10)

            for mid, (title, desc, glyph) in ALL_MODULES.items():
                self._ensure_mod(mid)
                is_hud = mid in HUD_MODULES
                card = QtWidgets.QFrame()
                card.setObjectName("ModCard")
                cl = QtWidgets.QVBoxLayout(card)
                cl.setContentsMargins(14, 12, 14, 12)
                cl.setSpacing(10)

                row1 = QtWidgets.QHBoxLayout()
                row1.setSpacing(10)
                ico_wrap = QtWidgets.QFrame()
                ico_wrap.setFixedSize(36, 36)
                ico_wrap.setStyleSheet("background: rgba(255,255,255,0.05); border-radius: 9px; border: 1px solid rgba(255,255,255,0.07);")
                iwl = QtWidgets.QVBoxLayout(ico_wrap)
                iwl.setContentsMargins(8, 8, 8, 8)
                iwl.addWidget(VectorGlyph(glyph, "#D8D2F8", 20))

                tcol = QtWidgets.QVBoxLayout()
                tcol.setSpacing(2)
                t_lbl = QtWidgets.QLabel(title)
                t_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #F5F3FA;")
                d_lbl = QtWidgets.QLabel(desc)
                d_lbl.setWordWrap(True)
                d_lbl.setStyleSheet("font-size: 11px; color: #A6A9BF;")
                tcol.addWidget(t_lbl)
                tcol.addWidget(d_lbl)

                sw = PillSwitch(bool(self._ensure_mod(mid).get("enabled", False)), accent)
                sw.toggled.connect(lambda val, m=mid: self._set_module_enabled(m, val))

                row1.addWidget(ico_wrap)
                row1.addLayout(tcol, 1)
                row1.addWidget(sw)
                cl.addLayout(row1)

                if is_hud:
                    row2 = QtWidgets.QHBoxLayout()
                    row2.setSpacing(6)
                    sc_btn = QtWidgets.QPushButton(f"{float(self._ensure_mod(mid).get('scale', 1.0)):.2g}x")
                    sc_btn.setProperty("miniBtn", True)
                    sc_btn.setFixedHeight(24)
                    sc_btn.clicked.connect(lambda _=False, m=mid, b=sc_btn: self._cycle_scale(m, b))
                    row2.addWidget(sc_btn)
                    if mid != "crosshair":
                        bg_btn = QtWidgets.QPushButton("BG")
                        bg_btn.setProperty("miniBtn", True)
                        bg_btn.setFixedHeight(24)
                        bg_btn.clicked.connect(lambda _=False, m=mid: self._toggle_mod_bg(m))
                        row2.addWidget(bg_btn)
                    row2.addStretch(1)
                    cl.addLayout(row2)

                self.card_widgets[mid] = card
                self.switches[mid] = sw

            scroll.setWidget(grid_host)
            ml.addWidget(scroll, 1)
            self.stack.addWidget(mods_page)

            # Page 1: Appearance Settings
            style_page = QtWidgets.QWidget()
            stl = QtWidgets.QVBoxLayout(style_page)
            stl.setContentsMargins(28, 22, 28, 22)
            stl.setSpacing(18)

            acc_lbl = QtWidgets.QLabel("ACCENT COLOR")
            acc_lbl.setStyleSheet("font-size: 11px; font-weight: 800; letter-spacing: 1.4px; color: #8A8EA6;")
            stl.addWidget(acc_lbl)
            sw_row = QtWidgets.QHBoxLayout()
            sw_row.setSpacing(10)
            for col in ACCENT_SWATCHES:
                sb = QtWidgets.QPushButton("")
                sb.setFixedSize(30, 30)
                sb.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                sb.setStyleSheet(f"QPushButton {{ background: {col}; border-radius: 15px; border: 2px solid rgba(255,255,255,0.28); }}")
                sb.clicked.connect(lambda _=False, c=col: self._set_accent(c))
                sw_row.addWidget(sb)
            sw_row.addStretch(1)
            stl.addLayout(sw_row)

            op_row = QtWidgets.QHBoxLayout()
            op_lbl = QtWidgets.QLabel("HUD Background Opacity")
            op_lbl.setStyleSheet("font-size: 13px; font-weight: 600;")
            self.op_val = QtWidgets.QLabel(f"{int(float(state.get('bg_opacity', 0.58)) * 100)}%")
            self.op_val.setStyleSheet("font-size: 12px; font-weight: 700; color: #9E8CFC;")
            op_row.addWidget(op_lbl)
            op_row.addStretch(1)
            op_row.addWidget(self.op_val)
            stl.addLayout(op_row)

            op_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
            op_slider.setRange(0, 100)
            op_slider.setValue(int(float(state.get("bg_opacity", 0.58)) * 100))
            op_slider.valueChanged.connect(self._set_opacity)
            stl.addWidget(op_slider)

            bdr_row = QtWidgets.QHBoxLayout()
            bdr_row.addWidget(QtWidgets.QLabel("Accent Border on HUD Pills"))
            bdr_row.addStretch(1)
            self.bdr_sw = PillSwitch(bool(state.get("hud_border", False)), accent)
            self.bdr_sw.toggled.connect(self._set_hud_border)
            bdr_row.addWidget(self.bdr_sw)
            stl.addLayout(bdr_row)

            ch_row = QtWidgets.QHBoxLayout()
            ch_row.addWidget(QtWidgets.QLabel("Global Chroma RGB"))
            ch_row.addStretch(1)
            self.ch_sw = PillSwitch(bool(state.get("global_chroma", False)), accent)
            self.ch_sw.toggled.connect(self._set_global_chroma)
            ch_row.addWidget(self.ch_sw)
            stl.addLayout(ch_row)

            stl.addStretch(1)
            self.stack.addWidget(style_page)

            self._menu_built = True
            self._select_tab("hud")

        def _apply_css(self, accent: str) -> None:
            self.shell.setStyleSheet(
                "#Shell { background: rgba(9, 11, 17, 248); border: 1px solid rgba(255,255,255,0.11); border-radius: 16px; }"
                "#TopBar { background: rgba(14, 17, 26, 240); border-top-left-radius: 15px; border-top-right-radius: 15px; border-bottom: 1px solid rgba(255,255,255,0.07); }"
                "#SegBar { background: rgba(255,255,255,0.04); border-radius: 9px; border: 1px solid rgba(255,255,255,0.06); }"
                "QLabel { background: transparent; border: none; color: #F5F3FA; font-family: 'Inter', 'Segoe UI', sans-serif; }"
                "#SearchBox { background: rgba(255,255,255,0.05); color: #FFFFFF; border: 1px solid rgba(255,255,255,0.09); border-radius: 9px; padding: 0 12px; font-size: 12.5px; }"
                f"#SearchBox:focus {{ border-color: {accent}; }}"
                f"#PrimaryBtn {{ background: {accent}; color: {'#08090D' if accent.upper() == '#FFFFFF' else '#FFFFFF'}; border: none; border-radius: 8px; padding: 0 14px; font-size: 11.5px; font-weight: 800; letter-spacing: 0.6px; }}"
                "#CloseBtn { background: rgba(255,255,255,0.06); color: #D4D6E4; border: 1px solid rgba(255,255,255,0.09); border-radius: 8px; font-size: 16px; font-weight: 700; }"
                "#CloseBtn:hover { background: rgba(244, 63, 94, 0.28); border-color: #F43F5E; color: #FFFFFF; }"
                "#ModCard { background: rgba(17, 20, 30, 230); border: 1px solid rgba(255,255,255,0.065); border-radius: 12px; }"
                "#ModCard:hover { background: rgba(23, 27, 40, 242); border-color: rgba(255,255,255,0.14); }"
                "QPushButton[segBtn='true'] { background: transparent; color: #8E93AB; border: none; border-radius: 7px; padding: 6px 12px; font-size: 11px; font-weight: 800; letter-spacing: 0.8px; }"
                "QPushButton[segBtn='true']:hover { color: #FFFFFF; }"
                "QPushButton[chipBtn='true'] { background: rgba(255,255,255,0.05); color: #C8CBE0; border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 0 12px; font-size: 11.5px; font-weight: 700; }"
                f"QPushButton[chipBtn='true']:hover {{ border-color: {accent}; color: #FFFFFF; }}"
                "QPushButton[miniBtn='true'] { background: rgba(255,255,255,0.05); color: #A6AAC2; border: 1px solid rgba(255,255,255,0.08); border-radius: 6px; padding: 0 9px; font-size: 10.5px; font-weight: 700; }"
                f"QPushButton[miniBtn='true']:hover {{ border-color: {accent}; color: #FFFFFF; }}"
                "QScrollBar:vertical { background: transparent; width: 5px; }"
                "QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 2px; }"
            )

        def _select_tab(self, tab: str) -> None:
            self.active_tab = tab
            accent = state.get("accent_color") or "#9161FF"
            for tid, tb in self.tab_btns.items():
                if tid == tab:
                    tb.setStyleSheet(
                        f"background: rgba(145, 97, 255, 0.22); color: #FFFFFF; border: 1px solid {accent}; "
                        "border-radius: 7px; padding: 6px 12px; font-size: 11px; font-weight: 800; letter-spacing: 0.8px;"
                    )
                else:
                    tb.setStyleSheet("")
            if hasattr(self, "gameplay_note"):
                self.gameplay_note.setVisible(tab == "gameplay")
            if tab == "style":
                self.stack.setCurrentIndex(1)
            else:
                self.stack.setCurrentIndex(0)
                self._reflow_cards()

        def _reflow_cards(self) -> None:
            q = self.search_box.text().strip().lower() if hasattr(self, "search_box") else ""
            target_pool = HUD_MODULES if self.active_tab == "hud" else GAMEPLAY_MODULES
            visible = []
            for mid, card in self.card_widgets.items():
                in_tab = mid in target_pool
                title, desc, _g = ALL_MODULES[mid]
                q_ok = (not q) or (q in mid.lower()) or (q in title.lower()) or (q in desc.lower())
                show = in_tab and q_ok
                card.setVisible(show)
                if show:
                    visible.append(card)
            cols = 1 if self.width() < 650 else (2 if self.width() < 1000 else 3)
            for idx, card in enumerate(visible):
                self.grid.addWidget(card, idx // cols, idx % cols)

        def _sync_switches(self) -> None:
            mods = state.get("modules") or {}
            accent = state.get("accent_color") or "#9161FF"
            for mid, sw in self.switches.items():
                sw.set_state(bool((mods.get(mid) or {}).get("enabled", False)), accent)
            if hasattr(self, "bdr_sw"):
                self.bdr_sw.set_state(bool(state.get("hud_border", False)), accent)
            if hasattr(self, "ch_sw"):
                self.ch_sw.set_state(bool(state.get("global_chroma", False)), accent)

        def _set_module_enabled(self, mid: str, enabled: bool) -> None:
            m = self._ensure_mod(mid)
            m["enabled"] = bool(enabled)
            _save_cfg(cfg_path, state)
            self._last_cfg_mtime = cfg_path.stat().st_mtime if cfg_path.is_file() else 0.0
            self._sync_hud_windows()

        def _cycle_scale(self, mid: str, btn: QtWidgets.QPushButton) -> None:
            m = self._ensure_mod(mid)
            cur = float(m.get("scale", 1.0))
            nxt = 1.25 if cur < 1.05 else (0.85 if cur > 1.1 else 1.0)
            m["scale"] = nxt
            btn.setText(f"{nxt:.2g}x")
            _save_cfg(cfg_path, state)
            self._sync_hud_windows()

        def _toggle_mod_bg(self, mid: str) -> None:
            m = self._ensure_mod(mid)
            m["bg"] = not bool(m.get("bg", True))
            _save_cfg(cfg_path, state)
            self._sync_hud_windows()

        def _apply_preset(self, preset_id: str) -> None:
            enabled_set = PRESETS.get(preset_id, set())
            for mid in ALL_MODULES:
                m = self._ensure_mod(mid)
                en = mid in enabled_set
                m["enabled"] = en
            _save_cfg(cfg_path, state)
            self._last_cfg_mtime = cfg_path.stat().st_mtime if cfg_path.is_file() else 0.0
            self._sync_switches()
            self._sync_hud_windows()

        def _set_accent(self, color: str) -> None:
            state["accent_color"] = color
            _save_cfg(cfg_path, state)
            self._apply_css(color)
            self._select_tab(self.active_tab)
            self._sync_switches()
            self._sync_hud_windows()

        def _set_opacity(self, val: int) -> None:
            state["bg_opacity"] = round(val / 100.0, 2)
            self.op_val.setText(f"{val}%")
            _save_cfg(cfg_path, state)
            self._sync_hud_windows()

        def _set_hud_border(self, on: bool) -> None:
            state["hud_border"] = bool(on)
            _save_cfg(cfg_path, state)
            self._sync_hud_windows()

        def _set_global_chroma(self, on: bool) -> None:
            state["global_chroma"] = bool(on)
            _save_cfg(cfg_path, state)
            self._sync_hud_windows()

        def _toggle_snap_grid(self) -> None:
            cur = not bool(state.get("snap_grid", True))
            state["snap_grid"] = cur
            self.edit_canvas.snap_btn.setText("Snap: ON" if cur else "Snap: OFF")
            _save_cfg(cfg_path, state)

        def _reset_hud_positions(self) -> None:
            defaults = {
                "fps": (2, 3), "cps": (2, 9), "ping": (2, 15), "memory": (2, 21),
                "cpu_hud": (2, 27), "server_ip": (2, 33), "playtime": (2, 39),
                "clock": (88, 3), "keystrokes": (82, 10), "togglesprint": (2, 91),
                "togglesneak": (2, 85),
            }
            for mid, (dx, dy) in defaults.items():
                m = self._ensure_mod(mid)
                m["x"] = dx
                m["y"] = dy
            _save_cfg(cfg_path, state)
            if self.edit_hud_mode:
                self.edit_canvas.rebuild_boxes()
                self.edit_canvas.update()
            self._sync_hud_windows()

        def enter_edit_hud(self) -> None:
            self.edit_hud_mode = True
            self.menu_open = False
            self.hide()
            self._sync_hud_windows()  # hides click-through pills while EditHudCanvas takes over
            self.edit_canvas.open_over_mc()

        def exit_edit_hud_to_menu(self) -> None:
            self.edit_hud_mode = False
            self.edit_canvas.hide()
            self.menu_open = True
            self._fit_to_mc()
            self.showNormal()
            self.raise_()
            self.activateWindow()
            self._sync_hud_windows()

        def exit_edit_hud_to_game(self) -> None:
            self.edit_hud_mode = False
            self.edit_canvas.hide()
            self.menu_open = False
            self.hide()
            self._sync_hud_windows()

        def toggle_menu(self) -> None:
            if self.edit_hud_mode:
                self.exit_edit_hud_to_game()
                return
            self.menu_open = not self.menu_open
            if self.menu_open:
                if not self._menu_built:
                    self._build_menu_ui()
                self._fit_to_mc()
                self._reflow_cards()
                self._sync_switches()
                self.showNormal()
                self.raise_()
                self.activateWindow()
                if hasattr(self, "search_box"):
                    self.search_box.setFocus()
                self._sync_hud_windows()
            else:
                self.hide()
                self._sync_hud_windows()

        def keyPressEvent(self, event: Any) -> None:
            if event.key() == QtCore.Qt.Key.Key_Escape:
                self._last_toggle_at = time.monotonic()
                if self.edit_hud_mode:
                    self.exit_edit_hud_to_game()
                elif self.menu_open:
                    self.toggle_menu()

    menu = ObsidianShiftMenu()
    _ = menu
    try:
        return app.exec()
    finally:
        stop_evt.set()
        tracker.close()


if __name__ == "__main__":
    cfg_arg = sys.argv[1] if len(sys.argv) > 1 else ""
    pid_arg = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 0
    if cfg_arg:
        sys.exit(run_overlay(cfg_arg, pid_arg))
