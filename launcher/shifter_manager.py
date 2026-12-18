"""ObsidianShifter v2.5 — Clean-room MIT Multi-Loader Shift GUI & HUD Manager.

Synchronizes launcher Carbon Studio settings (20 flagship modules, typed per-module
settings, 6 curated profiles, HUD coordinates/scales, and JSON profile import/export)
atomically with `config/obsidian-shifter.json` and manages `obsidian-shifter-*.jar`
lifecycle in instance `mods/` directories. Never injects `-javaagent` or legacy
`obsidianclient-core-internal.jar`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

SHIFTER_VERSION = "2.5.0"
SHIFTER_SCHEMA_VERSION = 2
SHIFTER_CONFIG_FILENAME = "obsidian-shifter.json"
SHIFTER_JAR_PREFIX = "obsidian-shifter-"

CARBON_ACCENT_SWATCHES: tuple[str, ...] = (
    "#C8F560",
    "#D6FA82",
    "#38BDF8",
    "#4ADE80",
    "#FBBF24",
    "#F87171",
    "#F2F4F8",
)

# Canonical 20 Wave-1 flagship modules + typed settings — synced 1:1 with ModuleRegistry.java
SHIFTER_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "fps", "name": "FPS Counter", "desc": "Live frame rate + 1% Low stability readout",
        "category": "hud", "hud": True, "default_enabled": True,
        "x": 0.015, "y": 0.02, "anchor": "top_left", "w": 96, "h": 20,
        "settings": [
            {"key": "show_low", "label": "Show 1% Low FPS", "kind": "toggle", "default": True},
            {"key": "style", "label": "Display Style", "kind": "choice", "default": "pill", "choices": ["pill", "minimal", "brackets"]},
        ],
    },
    {
        "id": "cps", "name": "CPS Counter", "desc": "Zero-GC left & right clicks per second tracker",
        "category": "pvp", "hud": True, "default_enabled": True,
        "x": 0.015, "y": 0.065, "anchor": "top_left", "w": 86, "h": 20,
        "settings": [
            {"key": "show_rmb", "label": "Show Right Click", "kind": "toggle", "default": True},
            {"key": "separator", "label": "Separator", "kind": "choice", "default": "|", "choices": ["|", "/", "-"]},
        ],
    },
    {
        "id": "keystrokes", "name": "Keystrokes", "desc": "WASD, Space & LMB/RMB live input caps with CPS",
        "category": "pvp", "hud": True, "default_enabled": True,
        "x": 0.015, "y": 0.12, "anchor": "top_left", "w": 102, "h": 104,
        "settings": [
            {"key": "show_mouse", "label": "Show LMB / RMB", "kind": "toggle", "default": True},
            {"key": "show_space", "label": "Show Spacebar", "kind": "toggle", "default": True},
            {"key": "show_cps", "label": "Embed CPS in LMB/RMB", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "coords", "name": "Coordinates", "desc": "X / Y / Z position, facing direction, biome & Nether coords",
        "category": "hud", "hud": True, "default_enabled": True,
        "x": 0.015, "y": 0.34, "anchor": "top_left", "w": 146, "h": 54,
        "settings": [
            {"key": "show_biome", "label": "Show Biome", "kind": "toggle", "default": True},
            {"key": "show_direction", "label": "Show Facing", "kind": "toggle", "default": True},
            {"key": "show_nether", "label": "Show Nether Coords", "kind": "toggle", "default": False},
        ],
    },
    {
        "id": "direction", "name": "Compass HUD", "desc": "Sleek top-bar cardinal compass with degree markers",
        "category": "hud", "hud": True, "default_enabled": False,
        "x": 0.36, "y": 0.015, "anchor": "top_center", "w": 170, "h": 22,
        "settings": [
            {"key": "show_degrees", "label": "Show Degrees", "kind": "toggle", "default": True},
            {"key": "width", "label": "Bar Width", "kind": "slider", "default": 170.0, "min": 120.0, "max": 260.0, "step": 10.0},
        ],
    },
    {
        "id": "ping", "name": "Ping", "desc": "Live multiplayer latency with color-coded quality indicator",
        "category": "pvp", "hud": True, "default_enabled": True,
        "x": 0.88, "y": 0.02, "anchor": "top_right", "w": 74, "h": 20,
        "settings": [
            {"key": "color_coded", "label": "Color-Coded Ping", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "armor", "name": "Armor & Durability", "desc": "Live equipped armor pieces & held item durability %",
        "category": "pvp", "hud": True, "default_enabled": True,
        "x": 0.86, "y": 0.66, "anchor": "bottom_right", "w": 86, "h": 92,
        "settings": [
            {"key": "show_percent", "label": "Show Durability %", "kind": "toggle", "default": True},
            {"key": "show_mainhand", "label": "Include Mainhand", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "potions", "name": "Status Effects", "desc": "Active potion effects with Roman amplifiers & timers",
        "category": "hud", "hud": True, "default_enabled": False,
        "x": 0.82, "y": 0.10, "anchor": "top_right", "w": 128, "h": 64,
        "settings": [
            {"key": "show_timers", "label": "Show Remaining Time", "kind": "toggle", "default": True},
            {"key": "show_amplifier", "label": "Show Level (I/II/III)", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "reach", "name": "Reach Display", "desc": "Live attack hit distance in blocks with decay timer",
        "category": "pvp", "hud": True, "default_enabled": False,
        "x": 0.015, "y": 0.78, "anchor": "bottom_left", "w": 96, "h": 20,
        "settings": [
            {"key": "decay", "label": "Decay Seconds", "kind": "slider", "default": 3.0, "min": 1.0, "max": 8.0, "step": 0.5},
        ],
    },
    {
        "id": "combo", "name": "Combo Counter", "desc": "Consecutive PvP hit streak counter",
        "category": "pvp", "hud": True, "default_enabled": False,
        "x": 0.015, "y": 0.82, "anchor": "bottom_left", "w": 92, "h": 20,
        "settings": [
            {"key": "timeout", "label": "Reset Seconds", "kind": "slider", "default": 3.5, "min": 1.5, "max": 8.0, "step": 0.5},
        ],
    },
    {
        "id": "scoreboard", "name": "Clean Scoreboard", "desc": "Carbon Studio sidebar styling with red-numbers toggle",
        "category": "hud", "hud": True, "default_enabled": False,
        "x": 0.84, "y": 0.34, "anchor": "top_right", "w": 120, "h": 88,
        "settings": [
            {"key": "hide_numbers", "label": "Hide Red Numbers", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "clock", "name": "Clock & Session", "desc": "Local 12h/24h clock and active session playtime",
        "category": "hud", "hud": True, "default_enabled": False,
        "x": 0.86, "y": 0.065, "anchor": "top_right", "w": 108, "h": 20,
        "settings": [
            {"key": "format_24h", "label": "24-Hour Format", "kind": "toggle", "default": True},
            {"key": "show_session", "label": "Show Session Timer", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "server_ip", "name": "Server Address", "desc": "Current multiplayer host or Singleplayer badge",
        "category": "utility", "hud": True, "default_enabled": False,
        "x": 0.42, "y": 0.065, "anchor": "top_center", "w": 134, "h": 20,
        "settings": [
            {"key": "hide_port", "label": "Hide Default Port", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "memory", "name": "JVM Memory", "desc": "Live heap usage in megabytes with utilization %",
        "category": "hud", "hud": True, "default_enabled": False,
        "x": 0.015, "y": 0.92, "anchor": "bottom_left", "w": 110, "h": 20,
        "settings": [
            {"key": "show_percent", "label": "Show Percentage", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "togglesprint", "name": "Toggle Sprint", "desc": "Persistent toggleable sprint & sneak with HUD indicator",
        "category": "pvp", "hud": True, "default_enabled": True,
        "x": 0.015, "y": 0.87, "anchor": "bottom_left", "w": 112, "h": 20,
        "settings": [
            {"key": "toggle_sneak", "label": "Enable Toggle Sneak", "kind": "toggle", "default": False},
            {"key": "show_hud", "label": "Show Status Pill", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "zoom", "name": "Smooth Zoom", "desc": "Exponential smooth camera zoom on C key + scroll wheel",
        "category": "render", "hud": False, "default_enabled": True,
        "x": 0.50, "y": 0.50, "anchor": "top_center", "w": 0, "h": 0,
        "settings": [
            {"key": "zoom_fov", "label": "Target FOV", "kind": "slider", "default": 24.0, "min": 10.0, "max": 50.0, "step": 2.0},
            {"key": "scroll_zoom", "label": "Scroll Wheel Zoom", "kind": "toggle", "default": True},
            {"key": "smooth_cam", "label": "Smooth Sensitivity", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "fullbright", "name": "Fullbright", "desc": "Non-destructive max gamma lighting in caves & night",
        "category": "render", "hud": False, "default_enabled": True,
        "x": 0.50, "y": 0.50, "anchor": "top_center", "w": 0, "h": 0,
        "settings": [
            {"key": "gamma", "label": "Brightness Boost", "kind": "slider", "default": 15.0, "min": 2.0, "max": 15.0, "step": 1.0},
        ],
    },
    {
        "id": "crosshair", "name": "Custom Crosshair", "desc": "Crisp vector reticle (Cross, Dot, Circle, Chevron)",
        "category": "pvp", "hud": False, "default_enabled": False,
        "x": 0.50, "y": 0.50, "anchor": "top_center", "w": 0, "h": 0,
        "settings": [
            {"key": "style", "label": "Reticle Style", "kind": "choice", "default": "cross", "choices": ["cross", "dot", "circle", "chevron"]},
            {"key": "size", "label": "Arm Length", "kind": "slider", "default": 4.0, "min": 2.0, "max": 12.0, "step": 1.0},
            {"key": "gap", "label": "Center Gap", "kind": "slider", "default": 2.0, "min": 0.0, "max": 8.0, "step": 1.0},
            {"key": "outline", "label": "Dark Outline", "kind": "toggle", "default": True},
            {"key": "dynamic_target", "label": "Highlight on Entity", "kind": "toggle", "default": True},
        ],
    },
    {
        "id": "freelook", "name": "360° Freelook", "desc": "Hold Left Alt to orbit camera without turning your body",
        "category": "utility", "hud": False, "default_enabled": False,
        "x": 0.50, "y": 0.50, "anchor": "top_center", "w": 0, "h": 0,
        "settings": [
            {"key": "hold_mode", "label": "Hold Key Mode", "kind": "toggle", "default": True},
            {"key": "invert_pitch", "label": "Invert Vertical", "kind": "toggle", "default": False},
        ],
    },
    {
        "id": "timechanger", "name": "Time & Weather", "desc": "Client-side Day / Sunset / Midnight & Clear Sky override",
        "category": "render", "hud": False, "default_enabled": False,
        "x": 0.50, "y": 0.50, "anchor": "top_center", "w": 0, "h": 0,
        "settings": [
            {"key": "time_preset", "label": "Sky Time", "kind": "choice", "default": "sunset", "choices": ["day", "noon", "sunset", "midnight"]},
            {"key": "clear_weather", "label": "Force Clear Weather", "kind": "toggle", "default": True},
        ],
    },
)

SHIFTER_MODULE_MAP: dict[str, dict[str, Any]] = {m["id"]: m for m in SHIFTER_MODULES}

# 6 Curated presets — synced 1:1 with ProfilePresets.java
SHIFTER_PRESETS: dict[str, tuple[str, ...]] = {
    "pvp": ("fps", "cps", "keystrokes", "ping", "armor", "reach", "combo", "togglesprint", "zoom", "fullbright", "crosshair"),
    "bedwars": ("fps", "cps", "keystrokes", "ping", "armor", "potions", "direction", "togglesprint", "zoom", "fullbright", "freelook"),
    "crystal": ("fps", "cps", "ping", "armor", "potions", "combo", "scoreboard", "togglesprint", "fullbright", "crosshair"),
    "fps": ("fps", "memory", "fullbright", "togglesprint"),
    "survival": ("fps", "coords", "direction", "clock", "armor", "potions", "zoom", "fullbright", "timechanger"),
    "minimal": ("fps", "togglesprint", "zoom"),
}

_WAVE1_LOADERS = frozenset({"fabric", "neoforge", "forge"})
_VALID_ANCHORS = frozenset({"top_left", "top_center", "top_right", "bottom_left", "bottom_center", "bottom_right"})
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def parse_mc_version_tuple(mc_version: str) -> tuple[int, int, int] | None:
    """Parse MC version string (e.g. '1.21.4', '26.4', '1.20.1-fabric') into (major, minor, patch)."""
    raw = str(mc_version or "").strip()
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", raw)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def get_shifter_support(mc_version: str, loader: str) -> dict[str, Any]:
    """Evaluate whether ObsidianShifter Wave 1 supports (mc_version, loader)."""
    ldr = str(loader or "vanilla").strip().lower()
    ver = str(mc_version or "").strip()
    vt = parse_mc_version_tuple(ver)

    if ldr == "vanilla" or not ldr:
        return {
            "supported": False,
            "wave": "wave1",
            "loader": "vanilla",
            "mc_version": ver,
            "reason": "vanilla_requires_loader",
            "message": "ObsidianShifter requires Fabric, NeoForge, or Forge.",
        }

    if vt is None:
        return {
            "supported": False,
            "wave": "unknown",
            "loader": ldr,
            "mc_version": ver,
            "reason": "unknown_version",
            "message": f"Unrecognized Minecraft version: {ver}",
        }

    if (vt[0] == 1 and vt[1] == 8) or (vt[0] == 1 and vt[1] == 16):
        return {
            "supported": False,
            "wave": "wave2",
            "loader": ldr,
            "mc_version": ver,
            "reason": "wave2_planned",
            "message": f"Minecraft {ver} is scheduled for ObsidianShifter Wave 2 (v2.5.1).",
        }

    in_wave1_range = (
        (vt[0] == 1 and vt[1] == 20 and vt[2] >= 1)
        or (vt[0] == 1 and vt[1] >= 21)
        or (26 <= vt[0] <= 26 and vt[1] <= 4)
    )
    if not in_wave1_range:
        return {
            "supported": False,
            "wave": "unsupported",
            "loader": ldr,
            "mc_version": ver,
            "reason": "unsupported_version",
            "message": f"ObsidianShifter Wave 1 supports Minecraft 1.20.1–26.4 (got {ver}).",
        }

    if ldr not in _WAVE1_LOADERS:
        return {
            "supported": False,
            "wave": "wave1",
            "loader": ldr,
            "mc_version": ver,
            "reason": "unsupported_loader",
            "message": f"Loader '{ldr}' is not supported by ObsidianShifter Wave 1.",
        }

    if ldr == "forge" and vt >= (1, 21, 0):
        return {
            "supported": False,
            "wave": "wave1",
            "loader": ldr,
            "mc_version": ver,
            "reason": "use_neoforge_or_fabric",
            "message": f"Use NeoForge or Fabric for ObsidianShifter on Minecraft {ver}.",
        }
    if ldr == "neoforge" and vt < (1, 20, 4):
        return {
            "supported": False,
            "wave": "wave1",
            "loader": ldr,
            "mc_version": ver,
            "reason": "use_forge_or_fabric",
            "message": f"Use Forge or Fabric for ObsidianShifter on Minecraft {ver}.",
        }

    return {
        "supported": True,
        "wave": "wave1",
        "loader": ldr,
        "mc_version": ver,
        "reason": "ready",
        "message": f"ObsidianShifter v{SHIFTER_VERSION} ready for {ldr.title()} {ver}.",
    }


def _default_settings_for_module(mod_spec: dict[str, Any]) -> dict[str, Any]:
    return {s["key"]: s["default"] for s in mod_spec.get("settings", [])}


def default_shifter_config() -> dict[str, Any]:
    """Return a clean Carbon Studio schema v2 configuration dictionary."""
    modules: dict[str, dict[str, Any]] = {}
    for m in SHIFTER_MODULES:
        modules[m["id"]] = {
            "enabled": bool(m["default_enabled"]),
            "x": float(m["x"]),
            "y": float(m["y"]),
            "anchor": str(m["anchor"]),
            "scale": 1.0,
            "show_background": True,
            "settings": _default_settings_for_module(m),
        }
    return {
        "schema_version": SHIFTER_SCHEMA_VERSION,
        "enabled": True,
        "menu_key": "RSHIFT",
        "zoom_key": "C",
        "active_profile": "pvp",
        "accent_color": "#C8F560",
        "bg_opacity": 0.86,
        "show_border": True,
        "snap_grid": True,
        "grid_size": 4,
        "hide_in_f3": True,
        "zoom_fov": 24.0,
        "modules": modules,
    }


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        f = float(val)
        if f != f:  # NaN
            return default
        return max(lo, min(hi, round(f, 4)))
    except (TypeError, ValueError):
        return default


def normalize_shifter_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Sanitize and fill defaults for any partial or external obsidian-shifter.json."""
    base = default_shifter_config()
    if not isinstance(raw, dict):
        return base

    base["enabled"] = bool(raw.get("enabled", base["enabled"]))
    menu_key = str(raw.get("menu_key") or base["menu_key"]).strip().upper()[:24]
    base["menu_key"] = menu_key or "RSHIFT"
    zoom_key = str(raw.get("zoom_key") or base["zoom_key"]).strip().upper()[:24]
    base["zoom_key"] = zoom_key or "C"

    profile = str(raw.get("active_profile") or base["active_profile"]).strip().lower()
    base["active_profile"] = profile if profile in SHIFTER_PRESETS or profile == "custom" else "custom"

    accent = str(raw.get("accent_color") or base["accent_color"]).strip().upper()
    base["accent_color"] = accent if _HEX_RE.match(accent) else "#C8F560"

    base["bg_opacity"] = _clamp_float(raw.get("bg_opacity"), 0.15, 1.0, base["bg_opacity"])
    base["show_border"] = bool(raw.get("show_border", base["show_border"]))
    base["snap_grid"] = bool(raw.get("snap_grid", base["snap_grid"]))
    try:
        base["grid_size"] = max(1, min(32, int(raw.get("grid_size", base["grid_size"]))))
    except (TypeError, ValueError):
        base["grid_size"] = 4
    base["hide_in_f3"] = bool(raw.get("hide_in_f3", base["hide_in_f3"]))
    base["zoom_fov"] = _clamp_float(raw.get("zoom_fov"), 10.0, 60.0, base["zoom_fov"])

    raw_mods = raw.get("modules")
    if isinstance(raw_mods, dict):
        for mid, defaults in base["modules"].items():
            entry = raw_mods.get(mid)
            if not isinstance(entry, dict):
                continue
            defaults["enabled"] = bool(entry.get("enabled", defaults["enabled"]))
            defaults["x"] = _clamp_float(entry.get("x"), 0.0, 1.0, defaults["x"])
            defaults["y"] = _clamp_float(entry.get("y"), 0.0, 1.0, defaults["y"])
            anchor = str(entry.get("anchor") or defaults["anchor"]).strip().lower()
            defaults["anchor"] = anchor if anchor in _VALID_ANCHORS else defaults["anchor"]
            defaults["scale"] = _clamp_float(entry.get("scale"), 0.5, 2.5, defaults["scale"])
            defaults["show_background"] = bool(entry.get("show_background", defaults["show_background"]))

            raw_settings = entry.get("settings")
            spec = SHIFTER_MODULE_MAP[mid]
            if isinstance(raw_settings, dict):
                for s in spec.get("settings", []):
                    k = s["key"]
                    if k not in raw_settings:
                        continue
                    v = raw_settings[k]
                    if s["kind"] == "toggle":
                        defaults["settings"][k] = bool(v)
                    elif s["kind"] == "slider":
                        defaults["settings"][k] = _clamp_float(v, float(s["min"]), float(s["max"]), float(s["default"]))
                    elif s["kind"] == "choice":
                        choices = s.get("choices", [])
                        sv = str(v).strip()
                        matched = next((c for c in choices if c.lower() == sv.lower()), None)
                        if matched is not None:
                            defaults["settings"][k] = matched

    return base


def config_path_for_game_dir(game_dir: Path) -> Path:
    return Path(game_dir) / "config" / SHIFTER_CONFIG_FILENAME


def load_shifter_config(game_dir: Path) -> dict[str, Any]:
    path = config_path_for_game_dir(game_dir)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(data, dict):
                return normalize_shifter_config(data)
        except (OSError, ValueError):
            pass
    return default_shifter_config()


def save_shifter_config(game_dir: Path, data: dict[str, Any]) -> dict[str, Any]:
    """Atomically write normalized obsidian-shifter.json inside game_dir/config/."""
    normalized = normalize_shifter_config(data)
    path = config_path_for_game_dir(game_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="obsidian-shifter-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(normalized, fh, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return normalized


def apply_shifter_preset(game_dir: Path, preset_name: str) -> dict[str, Any]:
    """Apply a built-in profile preset (pvp, bedwars, crystal, fps, survival, minimal) while keeping HUD positions."""
    key = str(preset_name or "").strip().lower()
    if key not in SHIFTER_PRESETS:
        raise ValueError(f"Unknown ObsidianShifter preset: {preset_name}")
    cfg = load_shifter_config(game_dir)
    active_set = set(SHIFTER_PRESETS[key])
    cfg["active_profile"] = key
    for mid, mstate in cfg["modules"].items():
        mstate["enabled"] = mid in active_set
    return save_shifter_config(game_dir, cfg)


def reset_shifter_layout(game_dir: Path) -> dict[str, Any]:
    """Reset all HUD widget coordinates, anchors, backgrounds, and scales to Carbon Studio defaults."""
    cfg = load_shifter_config(game_dir)
    for m in SHIFTER_MODULES:
        mid = m["id"]
        if mid in cfg["modules"]:
            cfg["modules"][mid]["x"] = float(m["x"])
            cfg["modules"][mid]["y"] = float(m["y"])
            cfg["modules"][mid]["anchor"] = str(m["anchor"])
            cfg["modules"][mid]["scale"] = 1.0
            cfg["modules"][mid]["show_background"] = True
    return save_shifter_config(game_dir, cfg)


def export_shifter_profile(game_dir: Path) -> str:
    """Export current ObsidianShifter profile as a clean, shareable JSON string."""
    cfg = load_shifter_config(game_dir)
    return json.dumps(cfg, indent=2)


def import_shifter_profile(game_dir: Path, json_text: str) -> dict[str, Any]:
    """Validate, sanitize, and save an imported ObsidianShifter JSON profile."""
    raw = json.loads(str(json_text or ""))
    if not isinstance(raw, dict):
        raise ValueError("Imported profile must be a JSON object.")
    return save_shifter_config(game_dir, raw)


def get_shifter_catalog() -> dict[str, Any]:
    """Return full module metadata, typed settings schema, 6 presets, swatches, and Wave 1 matrix."""
    return {
        "version": SHIFTER_VERSION,
        "schema_version": SHIFTER_SCHEMA_VERSION,
        "modules": [dict(m) for m in SHIFTER_MODULES],
        "presets": {k: list(v) for k, v in SHIFTER_PRESETS.items()},
        "swatches": list(CARBON_ACCENT_SWATCHES),
        "wave1_loaders": ["fabric", "neoforge", "forge"],
        "wave1_range": "1.20.1–26.4",
    }


def _default_jar_search_dirs() -> list[Path]:
    root = Path(__file__).resolve().parent.parent
    return [
        root / "launcher" / "assets" / "shifter",
        root / "obsidian-shifter" / "build" / "libs",
    ]


def resolve_shifter_jar(
    mc_version: str,
    loader: str,
    search_dirs: list[Path] | None = None,
) -> Path | None:
    """Locate a compiled ObsidianShifter JAR matching (mc_version, loader) if available."""
    ver = str(mc_version or "").strip().lower()
    ldr = str(loader or "").strip().lower()
    if not ver or not ldr or ldr == "vanilla":
        return None

    dirs = search_dirs if search_dirs is not None else _default_jar_search_dirs()
    candidates: list[Path] = []
    for d in dirs:
        if not d.is_dir():
            continue
        for jar in sorted(d.glob(f"{SHIFTER_JAR_PREFIX}*.jar")):
            name = jar.name.lower()
            if "-sources" in name or "-dev" in name:
                continue
            candidates.append(jar)

    for jar in candidates:
        name = jar.name.lower()
        if ver in name and ldr in name:
            return jar

    vt = parse_mc_version_tuple(ver)
    if vt is not None:
        minor_tag = f"{vt[0]}.{vt[1]}"
        for jar in candidates:
            name = jar.name.lower()
            if minor_tag in name and ldr in name:
                return jar

    return None


def _remove_existing_shifter_jars(mods_dir: Path) -> list[str]:
    """Remove only obsidian-shifter-*.jar files from mods_dir; never touch user mods."""
    removed: list[str] = []
    if not mods_dir.is_dir():
        return removed
    for jar in list(mods_dir.glob(f"{SHIFTER_JAR_PREFIX}*.jar")):
        try:
            jar.unlink()
            removed.append(jar.name)
        except OSError:
            pass
    return removed


def sync_shifter_for_launch(
    game_dir: Path,
    mc_version: str,
    loader: str,
    enabled_override: bool | None = None,
    jar_search_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """Prepare ObsidianShifter config & mod JAR for a Minecraft launch."""
    game_path = Path(game_dir)
    mods_dir = game_path / "mods"
    support = get_shifter_support(mc_version, loader)
    cfg = load_shifter_config(game_path)
    is_enabled = bool(cfg["enabled"]) if enabled_override is None else bool(enabled_override)

    if not is_enabled:
        removed = _remove_existing_shifter_jars(mods_dir)
        return {
            "active": False,
            "enabled": False,
            "supported": support["supported"],
            "reason": "disabled_by_user",
            "removed_jars": removed,
            "jar_path": None,
            "config_path": str(config_path_for_game_dir(game_path)),
        }

    if not support["supported"]:
        removed = _remove_existing_shifter_jars(mods_dir)
        return {
            "active": False,
            "enabled": True,
            "supported": False,
            "reason": support["reason"],
            "message": support["message"],
            "removed_jars": removed,
            "jar_path": None,
            "config_path": str(config_path_for_game_dir(game_path)),
        }

    cfg_path = config_path_for_game_dir(game_path)
    if not cfg_path.is_file():
        save_shifter_config(game_path, cfg)

    src_jar = resolve_shifter_jar(mc_version, loader, search_dirs=jar_search_dirs)
    if src_jar is None:
        return {
            "active": False,
            "enabled": True,
            "supported": True,
            "reason": "jar_not_bundled",
            "message": f"Config synced; build or place {SHIFTER_JAR_PREFIX}{SHIFTER_VERSION}+{mc_version}-{loader}.jar to activate in-game.",
            "removed_jars": [],
            "jar_path": None,
            "config_path": str(cfg_path),
        }

    mods_dir.mkdir(parents=True, exist_ok=True)
    target_jar = mods_dir / src_jar.name
    removed: list[str] = []
    for existing in list(mods_dir.glob(f"{SHIFTER_JAR_PREFIX}*.jar")):
        if existing.name != src_jar.name:
            try:
                existing.unlink()
                removed.append(existing.name)
            except OSError:
                pass

    needs_copy = (
        not target_jar.is_file()
        or target_jar.stat().st_size != src_jar.stat().st_size
    )
    if needs_copy:
        shutil.copy2(src_jar, target_jar)

    return {
        "active": True,
        "enabled": True,
        "supported": True,
        "reason": "installed",
        "message": f"ObsidianShifter {src_jar.name} synced for {loader} {mc_version}.",
        "removed_jars": removed,
        "jar_path": str(target_jar),
        "config_path": str(cfg_path),
    }
