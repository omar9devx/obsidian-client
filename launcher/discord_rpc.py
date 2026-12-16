"""Pure-Python cross-platform Discord Rich Presence (IPC) client for Obsidian Client."""

from __future__ import annotations

import json
import os
import socket
import struct
import threading
import time
import uuid
from typing import Any

DEFAULT_DISCORD_CLIENT_ID = os.environ.get("OBSIDIAN_DISCORD_CLIENT_ID", "1318234567890123456")
GITHUB_REPO_URL = "https://github.com/omar9devx/obsidian-client"
DISCORD_INVITE_URL = "https://discord.gg/zFDwEK6vCb"


def _loader_asset(loader: str) -> tuple[str, str]:
    low = (loader or "vanilla").strip().lower()
    mapping = {
        "fabric": ("fabric", "Fabric"),
        "forge": ("forge", "Forge"),
        "neoforge": ("neoforge", "NeoForge"),
        "quilt": ("quilt", "Quilt"),
        "vanilla": ("vanilla", "Vanilla"),
    }
    return mapping.get(low, ("vanilla", low.title() if low else "Vanilla"))


def build_activity_payload(
    *,
    phase: str = "launcher",
    mc_version: str = "",
    loader: str = "vanilla",
    server: str = "",
    username: str = "",
    show_server: bool = True,
    start_ts: int | None = None,
    app_version: str = "2.2.0",
) -> dict[str, Any]:
    """Build a Discord SET_ACTIVITY payload for launcher/launching/playing phases."""
    p = (phase or "launcher").strip().lower()
    ver = (mc_version or "").strip()
    loader_key, loader_name = _loader_asset(loader)

    if p == "playing":
        details = f"Playing Minecraft {ver} ({loader_name})".strip() if ver else f"Playing Minecraft ({loader_name})"
        if server:
            state = f"Multiplayer: {server}" if show_server else "Playing Multiplayer"
        else:
            state = f"Singleplayer • {username}" if username else "Singleplayer"
    elif p == "launching":
        details = f"Launching Minecraft {ver} ({loader_name})".strip() if ver else "Launching Minecraft"
        state = "Preparing JVM & FPS Engine..."
    else:
        details = "In Launcher — Ready to Play"
        state = f"Selected: {ver} ({loader_name})" if ver else "Managing Mods & Profiles"

    activity: dict[str, Any] = {
        "details": details[:128],
        "state": state[:128],
        "assets": {
            "large_image": "obsidian_logo",
            "large_text": f"Obsidian Client v{app_version}",
            "small_image": loader_key,
            "small_text": loader_name,
        },
        "buttons": [
            {"label": "Obsidian Client", "url": GITHUB_REPO_URL},
            {"label": "Discord Community", "url": DISCORD_INVITE_URL},
        ],
    }
    if start_ts is not None:
        activity["timestamps"] = {"start": int(start_ts)}
    return activity


def _encode_ipc_frame(opcode: int, payload: dict[str, Any]) -> bytes:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return struct.pack("<II", opcode, len(body)) + body


def _find_ipc_candidates() -> list[str]:
    if os.name == "nt":
        return [rf"\\.\pipe\discord-ipc-{i}" for i in range(10)]
    dirs: list[str] = []
    for env_key in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP"):
        val = os.environ.get(env_key)
        if val:
            dirs.append(val)
    dirs.append("/tmp")
    candidates: list[str] = []
    for base in dict.fromkeys(dirs):
        for i in range(10):
            candidates.append(os.path.join(base, f"discord-ipc-{i}"))
            candidates.append(os.path.join(base, "app", "com.discordapp.Discord", f"discord-ipc-{i}"))
            candidates.append(os.path.join(base, "snap.discord", f"discord-ipc-{i}"))
    return candidates


class DiscordRPCManager:
    """Thread-safe non-blocking Discord Rich Presence manager."""

    def __init__(self, client_id: str = DEFAULT_DISCORD_CLIENT_ID, app_version: str = "2.2.0") -> None:
        self.client_id = client_id
        self.app_version = app_version
        self._enabled = True
        self._show_server = True
        self._lock = threading.Lock()
        self._conn: Any = None
        self._connected = False
        self._start_ts = int(time.time())
        self._state: dict[str, Any] = {
            "phase": "launcher",
            "mc_version": "",
            "loader": "vanilla",
            "server": "",
            "username": "",
        }
        self._last_error = ""

    def configure(self, *, enabled: bool = True, show_server: bool = True) -> None:
        with self._lock:
            self._enabled = bool(enabled)
            self._show_server = bool(show_server)
            if not self._enabled:
                self._close_conn_unlocked()

    def _close_conn_unlocked(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
        self._conn = None
        self._connected = False

    def _connect_unlocked(self) -> bool:
        if self._connected and self._conn is not None:
            return True
        for path in _find_ipc_candidates():
            try:
                if os.name == "nt":
                    fh = open(path, "r+b", buffering=0)
                    fh.write(_encode_ipc_frame(0, {"v": 1, "client_id": self.client_id}))
                    self._conn = fh
                else:
                    if not os.path.exists(path):
                        continue
                    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    sock.settimeout(1.5)
                    sock.connect(path)
                    sock.sendall(_encode_ipc_frame(0, {"v": 1, "client_id": self.client_id}))
                    try:
                        sock.recv(1024)
                    except Exception:
                        pass
                    self._conn = sock
                self._connected = True
                self._last_error = ""
                return True
            except Exception as exc:
                self._last_error = str(exc)
        self._connected = False
        return False

    def update_presence(
        self,
        *,
        phase: str = "launcher",
        mc_version: str = "",
        loader: str = "vanilla",
        server: str = "",
        username: str = "",
        reset_timer: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            if reset_timer:
                self._start_ts = int(time.time())
            self._state = {
                "phase": phase,
                "mc_version": mc_version,
                "loader": loader,
                "server": server,
                "username": username,
            }
            if not self._enabled:
                return {"enabled": False, "connected": False}

            activity = build_activity_payload(
                phase=phase,
                mc_version=mc_version,
                loader=loader,
                server=server,
                username=username,
                show_server=self._show_server,
                start_ts=self._start_ts,
                app_version=self.app_version,
            )
            payload = {
                "cmd": "SET_ACTIVITY",
                "args": {"pid": os.getpid(), "activity": activity},
                "nonce": str(uuid.uuid4()),
            }
            if self._connect_unlocked():
                try:
                    frame = _encode_ipc_frame(1, payload)
                    if os.name == "nt":
                        self._conn.write(frame)
                    else:
                        self._conn.sendall(frame)
                    return {"enabled": True, "connected": True, "activity": activity}
                except Exception as exc:
                    self._last_error = str(exc)
                    self._close_conn_unlocked()
            return {"enabled": True, "connected": False, "activity": activity}

    def update_async(self, **kwargs: Any) -> None:
        threading.Thread(target=self.update_presence, kwargs=kwargs, daemon=True).start()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._enabled,
                "show_server": self._show_server,
                "connected": self._connected,
                "state": dict(self._state),
                "last_error": self._last_error,
            }

    def close(self) -> None:
        with self._lock:
            self._close_conn_unlocked()
