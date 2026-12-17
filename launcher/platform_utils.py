"""Cross-platform OS, architecture, XDG directory, and Linux gaming tool detection for Obsidian Client."""

from __future__ import annotations

import functools
import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Any


def is_windows() -> bool:
    return sys.platform.startswith("win") or os.name == "nt"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def is_macos() -> bool:
    return sys.platform == "darwin"


def get_adoptium_os_arch() -> tuple[str, str]:
    """Map current host OS and CPU architecture to Adoptium API parameters."""
    if is_windows():
        os_name = "windows"
    elif is_macos():
        os_name = "mac"
    else:
        os_name = "linux"

    machine = (platform.machine() or "x86_64").lower()
    if machine in ("x86_64", "amd64", "x64"):
        arch = "x64"
    elif machine in ("aarch64", "arm64"):
        arch = "aarch64"
    elif machine.startswith("arm"):
        arch = "arm"
    elif machine in ("i386", "i686", "x86"):
        arch = "x32"
    else:
        arch = "x64"
    return os_name, arch


def get_app_data_root() -> Path:
    """Return the platform-appropriate user data root directory (XDG compliant on Linux)."""
    if is_windows():
        return Path(os.environ.get("APPDATA", Path.home()))
    if is_macos():
        return Path.home() / "Library" / "Application Support"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg:
        return Path(xdg)
    return Path.home() / ".local" / "share"


def get_linux_distro_name() -> str:
    """Read PRETTY_NAME from /etc/os-release on Linux."""
    if not is_linux():
        return ""
    os_release = Path("/etc/os-release")
    if not os_release.exists():
        return "Linux"
    try:
        for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return "Linux"


def get_linux_display_server() -> str:
    """Detect Wayland vs X11 session on Linux."""
    if not is_linux():
        return ""
    session = (os.environ.get("XDG_SESSION_TYPE") or "").strip().lower()
    if session in ("wayland", "x11"):
        return session.upper() if session == "x11" else "Wayland"
    if os.environ.get("WAYLAND_DISPLAY"):
        return "Wayland"
    if os.environ.get("DISPLAY"):
        return "X11"
    return "Headless"


@functools.lru_cache(maxsize=1)
def _detect_platform_info_cached() -> dict[str, Any]:
    os_name, arch = get_adoptium_os_arch()
    gamemode_bin = shutil.which("gamemoderun") if is_linux() else None
    mangohud_bin = shutil.which("mangohud") if is_linux() else None
    distro = get_linux_distro_name()
    display = get_linux_display_server()

    if is_linux():
        label = f"{distro or 'Linux'} ({arch})"
    elif is_windows():
        label = f"Windows ({arch})"
    else:
        label = f"macOS ({arch})"

    return {
        "os": os_name,
        "arch": arch,
        "is_linux": is_linux(),
        "is_windows": is_windows(),
        "is_macos": is_macos(),
        "macos_device": detect_macos_device_family(),
        "distro": distro,
        "display_server": display,
        "label": label,
        "has_gamemode": bool(gamemode_bin),
        "gamemode_path": gamemode_bin or "",
        "has_mangohud": bool(mangohud_bin),
        "mangohud_path": mangohud_bin or "",
    }


def detect_platform_info() -> dict[str, Any]:
    """Return cached platform & Linux gaming capabilities for the UI and launch engine."""
    return dict(_detect_platform_info_cached())


def classify_macos_model(hw_model: str) -> str:
    """Map Apple sysctl hw.model identifier to friendly Mac family (MacBook Pro/Air, iMac, Mac mini, Mac Studio)."""
    m = (hw_model or "").strip().lower()
    if not m:
        return "Mac"
    if "macbookpro" in m:
        return "MacBook Pro"
    if "macbookair" in m:
        return "MacBook Air"
    if "macbook" in m:
        return "MacBook"
    if "imac" in m:
        return "iMac"
    if "macmini" in m:
        return "Mac mini"
    if "macstudio" in m:
        return "Mac Studio"
    if "macpro" in m:
        return "Mac Pro"
    return "Mac"


def detect_macos_device_family() -> str:
    """Detect the current MacBook / iMac / Mac desktop family on macOS."""
    if not is_macos():
        return ""
    try:
        out = subprocess.check_output(
            ["sysctl", "-n", "hw.model"],
            text=True,
            timeout=1.5,
            stderr=subprocess.DEVNULL,
        ).strip()
        return classify_macos_model(out)
    except Exception:
        return "Mac"
