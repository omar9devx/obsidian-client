"""Strict input validators (minimum 3 characters, English ASCII only) and server address validation."""

from __future__ import annotations

import re

ENGLISH_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")
ENGLISH_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{2,31}$")
SERVER_HOST_RE = re.compile(r"^[A-Za-z0-9.-]{2,253}(?::(\d{1,5}))?$")


def validate_english_username(username: str) -> str:
    """Validate Minecraft username: 3-16 English letters, digits, or underscore only."""
    clean = (username or "").strip()
    if not ENGLISH_USERNAME_RE.match(clean):
        raise ValueError(
            "Username must be 3 to 16 English characters only (A-Z, a-z, 0-9, _)."
        )
    return clean


def validate_english_name(name: str, label: str = "Name") -> str:
    """Validate profile/instance/skin name: minimum 3 characters, English ASCII only."""
    clean = (name or "").strip()
    if len(clean) < 3:
        raise ValueError(f"{label} must be at least 3 English characters.")
    if not ENGLISH_NAME_RE.match(clean):
        raise ValueError(
            f"{label} must use English characters only (A-Z, a-z, 0-9, space, _, -, .) and start with a letter or digit."
        )
    return clean


def validate_server_address(address: str) -> str:
    """Validate a Minecraft server host[:port] string (e.g. mc.hypixel.net or 127.0.0.1:25565)."""
    clean = (address or "").strip()
    match = SERVER_HOST_RE.match(clean)
    if not match or clean.startswith(".") or clean.endswith(".") or ".." in clean:
        raise ValueError("Server address must be a valid hostname or IP (e.g. mc.hypixel.net:25565).")
    port_str = match.group(1)
    if port_str is not None:
        port = int(port_str)
        if not (1 <= port <= 65535):
            raise ValueError("Server port must be between 1 and 65535.")
    return clean
