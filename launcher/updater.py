"""Safe GitHub Release checker & non-destructive self-updater for Obsidian Client."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

import requests

from . import __version__
from .config import APP_DIR, CONFIG_PATH

BACKUPS_DIR = APP_DIR / "backups"

GITHUB_OWNER = "omar9devx"
GITHUB_REPO = "obsidian-client"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"


def parse_semver(raw: str) -> tuple[int, ...]:
    """Parse tag strings like 'v2.1.0', 'V2.1', or '2.1.0-stable' into comparable int tuples."""
    cleaned = re.sub(r"^[vV]+", "", (raw or "").strip())
    core = cleaned.split("-", 1)[0].split("+", 1)[0]
    nums = [int(x) for x in re.findall(r"\d+", core)]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:3])


def is_windows_installed_mode() -> bool:
    """Return True when running from a Windows NSIS-installed directory (Uninstall.exe present)."""
    if not sys.platform.startswith("win") or not getattr(sys, "frozen", False):
        return False
    exe_dir = Path(sys.executable).resolve().parent
    return (exe_dir / "Uninstall.exe").is_file()


def _select_platform_asset(
    assets: list[dict[str, Any]],
    *,
    is_win: bool | None = None,
    win_installed: bool | None = None,
) -> dict[str, Any] | None:
    if not assets:
        return None
    on_win = sys.platform.startswith("win") if is_win is None else is_win
    arch = "aarch64" if ("aarch64" in os.uname().machine.lower() if hasattr(os, "uname") else False) else "x86_64"

    if on_win:
        installed = is_windows_installed_mode() if win_installed is None else win_installed
        if installed:
            for asset in assets:
                name = str(asset.get("name") or "").lower()
                if name.endswith(".exe") and "setup" in name:
                    return asset
        else:
            for asset in assets:
                name = str(asset.get("name") or "").lower()
                if name.endswith(".exe") and "setup" not in name:
                    return asset
        for asset in assets:
            if str(asset.get("name") or "").lower().endswith(".exe"):
                return asset
    else:
        for asset in assets:
            name = str(asset.get("name") or "")
            low = name.lower()
            if low.endswith(".appimage") and "installer" not in low and (arch in low or "x86_64" in low):
                return asset
        for asset in assets:
            if str(asset.get("name") or "").lower().endswith(".appimage"):
                return asset
    return assets[0]


def check_for_launcher_update(timeout: float = 10.0) -> dict[str, Any]:
    """Check GitHub Releases for a newer Obsidian Client release."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"ObsidianClient/{__version__}",
    }
    resp = requests.get(LATEST_RELEASE_API, headers=headers, timeout=timeout)
    if resp.status_code == 404:
        return {
            "ok": True,
            "up_to_date": True,
            "update_available": False,
            "current_version": __version__,
            "latest_version": __version__,
            "release_url": RELEASES_PAGE_URL,
            "release_notes": "",
        }
    resp.raise_for_status()
    data = resp.json()

    tag = str(data.get("tag_name") or __version__).strip()
    latest_tuple = parse_semver(tag)
    current_tuple = parse_semver(__version__)
    is_newer = latest_tuple > current_tuple
    asset = _select_platform_asset(data.get("assets") or [])

    return {
        "ok": True,
        "up_to_date": not is_newer,
        "update_available": is_newer,
        "current_version": __version__,
        "latest_version": tag.lstrip("vV") or __version__,
        "tag_name": tag,
        "release_name": str(data.get("name") or tag),
        "release_url": str(data.get("html_url") or RELEASES_PAGE_URL),
        "release_notes": str(data.get("body") or "")[:4000],
        "published_at": str(data.get("published_at") or ""),
        "asset_name": str(asset.get("name") or "") if asset else "",
        "asset_url": str(asset.get("browser_download_url") or "") if asset else "",
        "asset_size": int(asset.get("size") or 0) if asset else 0,
    }


def backup_user_config_before_update() -> Path:
    """Create a safety backup of config.json in BACKUPS_DIR before applying any update."""
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_zip = BACKUPS_DIR / f"pre-update-v{__version__}-{stamp}.zip"
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        if CONFIG_PATH.is_file():
            zf.write(CONFIG_PATH, "config.json")
    return out_zip


def _build_windows_portable_swap_script(staged_exe: Path, target_exe: Path, pid: int) -> str:
    """Generate a self-deleting Windows batch script to swap a running portable .exe after exit."""
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        f":waitloop\r\n"
        f'tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul\r\n'
        "if not errorlevel 1 (\r\n"
        "  ping -n 2 127.0.0.1 >nul\r\n"
        "  goto waitloop\r\n"
        ")\r\n"
        f'move /Y "{staged_exe}" "{target_exe}" >nul\r\n'
        f'start "" "{target_exe}"\r\n'
        'del "%~f0"\r\n'
    )


def apply_launcher_update(asset_url: str, asset_name: str = "") -> dict[str, Any]:
    """Download and apply an update safely without touching user data, profiles, or worlds."""
    url = (asset_url or "").strip()
    if not url.startswith("https://github.com/") and not url.startswith("https://objects.githubusercontent.com/"):
        raise ValueError("Invalid GitHub release download URL.")

    backup_path = backup_user_config_before_update()
    updates_dir = APP_DIR / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(asset_name or "ObsidianClient-update").name
    tmp_file = Path(tempfile.mkdtemp(dir=str(updates_dir))) / safe_name

    with requests.get(url, stream=True, timeout=60, headers={"User-Agent": f"ObsidianClient/{__version__}"}) as resp:
        resp.raise_for_status()
        with open(tmp_file, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=65536):
                if chunk:
                    fh.write(chunk)

    appimage_env = os.environ.get("APPIMAGE", "").strip()
    installed_appimage = APP_DIR / "ObsidianClient.AppImage"

    if not sys.platform.startswith("win") and safe_name.lower().endswith(".appimage"):
        target = Path(appimage_env) if appimage_env and Path(appimage_env).parent.exists() else installed_appimage
        staged = target.with_suffix(".AppImage.new")
        shutil.copy2(tmp_file, staged)
        staged.chmod(staged.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(staged, target)
        return {
            "ok": True,
            "applied": True,
            "restart_required": True,
            "target_path": str(target),
            "backup_path": str(backup_path),
            "message": f"Updated AppImage in place ({target}). All worlds, mods, and settings are preserved.",
        }

    if sys.platform.startswith("win") and safe_name.lower().endswith(".exe"):
        final_exe = updates_dir / safe_name
        shutil.move(str(tmp_file), str(final_exe))
        if "setup" in safe_name.lower():
            subprocess.Popen([str(final_exe)], close_fds=True)
            return {
                "ok": True,
                "applied": True,
                "restart_required": True,
                "target_path": str(final_exe),
                "backup_path": str(backup_path),
                "message": f"Update installer launched ({final_exe}). User data in AppData is preserved.",
            }
        if getattr(sys, "frozen", False):
            target_exe = Path(sys.executable).resolve()
            swap_cmd = updates_dir / "apply_portable_update.cmd"
            swap_cmd.write_text(
                _build_windows_portable_swap_script(final_exe, target_exe, os.getpid()),
                encoding="utf-8",
            )
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(["cmd", "/c", str(swap_cmd)], close_fds=True, creationflags=creationflags)
            return {
                "ok": True,
                "applied": True,
                "portable_mode": True,
                "restart_required": True,
                "target_path": str(target_exe),
                "backup_path": str(backup_path),
                "message": f"Portable update staged ({target_exe}). Close Obsidian Client to finish swapping automatically.",
            }

    final_pkg = updates_dir / safe_name
    shutil.move(str(tmp_file), str(final_pkg))
    return {
        "ok": True,
        "applied": False,
        "restart_required": False,
        "target_path": str(final_pkg),
        "backup_path": str(backup_path),
        "message": f"Downloaded update package to {final_pkg}. User data is preserved.",
    }
