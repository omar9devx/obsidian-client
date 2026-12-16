"""Obsidian Client — Modular FPS & Performance Optimization Engine.

All JVM flag tuning, Linux/GPU launch environment boosters, Minecraft options.txt
optimization (with automatic .orig.bak/.bak safety backups), and hardware-aware
performance mod config generation live here so the core launcher engine stays
clean and easy to maintain.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from launcher.config import (
    CACHE_DIR,
    DEFAULT_SYSTEM_RAM_MB,
)

AIKAR_FLAGS = [
    "-XX:+UseG1GC",
            "-XX:+UseStringDeduplication",
    "-XX:+ParallelRefProcEnabled",
    "-XX:MaxGCPauseMillis=200",
    "-XX:+UnlockExperimentalVMOptions",
    "-XX:+DisableExplicitGC",
    "-XX:+AlwaysPreTouch",
    "-XX:+UseStringDeduplication",
    "-XX:G1NewSizePercent=30",
    "-XX:G1MaxNewSizePercent=40",
    "-XX:G1HeapRegionSize=8M",
    "-XX:G1ReservePercent=20",
    "-XX:G1HeapWastePercent=5",
    "-XX:G1MixedGCCountTarget=4",
    "-XX:InitiatingHeapOccupancyPercent=15",
    "-XX:G1MixedGCLiveThresholdPercent=90",
    "-XX:G1RSetUpdatingPauseTimePercent=5",
    "-XX:SurvivorRatio=32",
            "-XX:CompileThreshold=1500",
]

FPS_FLAGS = [
    "-XX:+UseG1GC",
            "-XX:+UseStringDeduplication",
    "-XX:+ParallelRefProcEnabled",
    "-XX:+AlwaysPreTouch",
    "-XX:+DisableExplicitGC",
    "-XX:+UseStringDeduplication",
    "-XX:MaxGCPauseMillis=35",
    "-XX:G1NewSizePercent=25",
    "-XX:G1ReservePercent=15",
]

from launcher.platform_utils import is_linux, is_windows
from launcher.rust_bridge import rust_tune_options


def _dedupe_flags(flags: list[str]) -> list[str]:
    """Preserve order while removing exact duplicate JVM flags."""
    seen: set[str] = set()
    out: list[str] = []
    for f in flags:
        if f and f not in seen:
            seen.add(f)
            out.append(f)
    return out


def _write_text_atomic(path: Path, text: str) -> None:
    """Atomically write UTF-8 text via temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".tmp-", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(text)
        os.replace(tmp_path, path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _backup_options_file(options_path: Path) -> None:
    """Preserve original pre-Obsidian options.txt once (.orig.bak) plus latest backup (.bak)."""
    if not options_path.is_file():
        return
    orig_bak = options_path.with_name(options_path.name + ".orig.bak")
    latest_bak = options_path.with_name(options_path.name + ".bak")
    try:
        if not orig_bak.exists():
            shutil.copy2(options_path, orig_bak)
        shutil.copy2(options_path, latest_bak)
    except OSError:
        pass


def _is_classic_mc(mc_version: str) -> bool:
    """Lightweight check for classic Minecraft versions (<= 1.12.x) without circular imports."""
    m = re.match(r"^(\d+)\.(\d+)", str(mc_version or "").strip())
    if not m:
        return False
    major, minor = int(m.group(1)), int(m.group(2))
    return major == 1 and minor <= 12


def build_optimized_jvm_args(
    preset: str,
    java_major: int,
    min_ram_mb: int,
    max_ram_mb: int,
    custom_args: str = "",
    mc_version: str = "",
) -> list[str]:
    """Build Java-version-safe, zero-crash JVM flags for the selected Obsidian Boost preset."""
    safe_max = max(512, int(max_ram_mb))
    safe_min = max(256, min(int(min_ram_mb), safe_max))
    base = [
        f"-Xms{safe_min}M",
        f"-Xmx{safe_max}M",
        "-Djava.net.preferIPv4Stack=true",
        "-Dsun.net.inetaddr.ttl=60",
        "-Dnetworkaddress.cache.ttl=60",
        "-Dfml.readTimeout=120",
        "-Dlog4j2.formatMsgNoLookups=true",
        "-Dfml.earlyprogresswindow=false",
        "-Dorg.lwjgl.util.NoChecks=true",
        "-Dorg.lwjgl.util.Debug=false",
        "-Dorg.lwjgl.util.DebugAllocator=false",
        "-Dsun.rmi.dgc.server.gcInterval=2147483646",
        "-XX:+UnlockExperimentalVMOptions",
        "-XX:+UnlockDiagnosticVMOptions",
        "-XX:+AlwaysActAsServerClassMachine",
        "-XX:+TieredCompilation",
        "-XX:+OptimizeStringConcat",
        "-XX:+UseAESIntrinsics",
        "-XX:AllocatePrefetchStyle=1",
        "-Dio.netty.allocator.type=pooled",
        "-Dio.netty.noPreferDirect=false",
        "-XX:+UseThreadPriorities",
        "-XX:+DisableExplicitGC",
        "-XX:+PerfDisableSharedMem",
        "-XX:InitialCodeCacheSize=64M",
        "-XX:ReservedCodeCacheSize=512M",
    ]
    if is_windows():
        base.extend(["-Dsun.java2d.d3d=false", "-Dsun.java2d.noddraw=true", "-Dsun.java2d.ddoffscreen=false", "-Dorg.lwjgl.glfw.checkThread0=false"])
    if java_major >= 24:
        base.append("-XX:+UseCompactObjectHeaders")
    if safe_max <= 30720:
        base.append("-XX:+UseCompressedOops")
    if (preset or "").lower() != "low_end" and 3072 <= safe_max <= 12288:
        base.append("-XX:+AlwaysPreTouch")
    if java_major <= 8 or _is_classic_mc(mc_version):
        base.extend([
            "-Dfml.ignoreInvalidMinecraftCertificates=true",
            "-Dfml.ignorePatchDiscrepancies=true",
        ])

    p = (preset or "obsidian_ultra").lower()
    if p == "custom":
        try:
            extra = [a for a in shlex.split(custom_args or "") if a]
        except ValueError:
            extra = [a for a in (custom_args or "").split() if a]
        return _dedupe_flags([*base, *extra])
    if p in ("hyperdrive", "obsidian_ultra"):
        # High-throughput G1GC tuned for stable frame pacing & zero singleplayer TPS starvation
        _cores = os.cpu_count() or 4
        _pgc = 2 if _cores <= 4 else (4 if _cores <= 8 else min(8, max(4, _cores // 3)))
        _cgc = max(1, _pgc // 2)
        g1_flags = [
            *base,
            "-XX:+UseG1GC",
            "-XX:+UseStringDeduplication",
            f"-XX:ParallelGCThreads={_pgc}",
            f"-XX:ConcGCThreads={_cgc}",
            "-XX:+ParallelRefProcEnabled",
            "-XX:+UseStringDeduplication",
            "-XX:MaxGCPauseMillis=15",
            "-XX:G1NewSizePercent=25",
            "-XX:G1MaxNewSizePercent=40",
            "-XX:G1HeapRegionSize=16M" if safe_max >= 4096 else "-XX:G1HeapRegionSize=8M",
            "-XX:G1ReservePercent=15",
            "-XX:InitiatingHeapOccupancyPercent=20",
            "-XX:G1HeapWastePercent=5",
            "-XX:G1MixedGCCountTarget=4",
            "-XX:G1MixedGCLiveThresholdPercent=90",
            "-XX:MaxTenuringThreshold=1",
            "-XX:SurvivorRatio=32",
        ]
        if safe_max >= 3072:
            g1_flags.append("-XX:+AlwaysPreTouch")
        return _dedupe_flags(g1_flags)
    if p == "zgc":
        if java_major >= 24:
            return _dedupe_flags([*base, "-XX:+UseZGC", "-XX:+ZUncommit", "-XX:ZUncommitDelay=300", "-XX:+AlwaysPreTouch"])
        if java_major >= 21:
            return _dedupe_flags([*base, "-XX:+UseZGC", "-XX:+ZGenerational", "-XX:+ZUncommit", "-XX:ZUncommitDelay=300", "-XX:+AlwaysPreTouch"])
        if java_major >= 17:
            return _dedupe_flags([*base, "-XX:+UseZGC", "-XX:+ZUncommit", "-XX:+AlwaysPreTouch"])
        return _dedupe_flags([*base, *FPS_FLAGS])
    if p == "extreme_fps":
        # Ultra-lean flags for old/low-end PCs: NO AlwaysPreTouch (prevents slow launch & swap thrashing)
        return _dedupe_flags([
            *base,
            "-XX:+UseG1GC",
            "-XX:+UseStringDeduplication",
            "-XX:MaxGCPauseMillis=20",
            *(["-XX:CICompilerCount=2"] if (os.cpu_count() or 4) <= 2 else []),
            "-XX:+ParallelRefProcEnabled",
            "-XX:G1HeapRegionSize=4M",
            "-XX:G1ReservePercent=10",
            "-XX:G1NewSizePercent=20",
            "-XX:G1HeapWastePercent=5",
            "-XX:G1MixedGCCountTarget=4",
            "-XX:G1MixedGCLiveThresholdPercent=90",
            "-XX:InitiatingHeapOccupancyPercent=20",
        ])
    if p == "fps":
        return _dedupe_flags([*base, *FPS_FLAGS])
    return _dedupe_flags([*base, *AIKAR_FLAGS])


def apply_safe_game_optimizations(
    game_dir: Path,
    extreme: bool = False,
    force_update: bool = False,
) -> dict[str, Any]:
    """Create or safely tune FPS-friendly defaults in options.txt (with automatic .bak backup on update)."""
    options_path = Path(game_dir) / "options.txt"
    defaults = {
        "enableVsync": "false",
        "maxFps": "260",
        "entityDistanceScaling": "0.55" if extreme else "0.75",
        "mipmapLevels": "1" if extreme else "3",
        "biomeBlendRadius": "1" if extreme else "2",
        "graphicsMode": "0" if extreme else "1",
        "prioritizeChunkUpdates": "0",
        "fovEffectScale": "0.0",
        "distortionEffectScale": "0.0",
        "darknessEffectScale": "0.0",
        "screenEffectScale": "0.0",
        "menuBackgroundBlurriness": "0",
        "fullscreenResolution": "",
        "overrideWidth": "0",
        "overrideHeight": "0",
        "syncChunkWrites": "false",
        "pauseOnLostFocus": "false",
        "useVbo": "true",
    }
    if is_linux():
        defaults["rawMouseInput"] = "false"
    if extreme:
        defaults.update(
            {
                "renderDistance": "8",
                "simulationDistance": "6",
                "particles": "1",
                "clouds": "false",
                "entityShadows": "false",
                "ao": "false",
                "glintSpeed": "0.0",
                "glintStrength": "0.0",
            }
        )

    Path(game_dir).mkdir(parents=True, exist_ok=True)
    if not options_path.exists():
        options_path.write_text("\n".join(f"{k}:{v}" for k, v in defaults.items()) + "\n", encoding="utf-8")
        return {"updated": True, "created": True, "keys": len(defaults), "path": str(options_path)}

    if not force_update:
        return {"updated": False, "created": False, "keys": 0, "path": str(options_path)}

    rust_res = rust_tune_options(options_path, defaults)
    if rust_res is not None:
        return rust_res

    _backup_options_file(options_path)

    lines = options_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    seen: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        if ":" in line:
            k, _v = line.split(":", 1)
            if k in defaults:
                new_lines.append(f"{k}:{defaults[k]}")
                seen.add(k)
                continue
        new_lines.append(line)
    for k, v in defaults.items():
        if k not in seen:
            new_lines.append(f"{k}:{v}")
    _write_text_atomic(options_path, "\n".join(new_lines) + "\n")
    return {"updated": True, "created": False, "keys": len(defaults), "path": str(options_path)}


def ensure_high_fps_options(game_dir: Path, low_end: bool = False) -> bool:
    """Enforce guaranteed high-FPS settings in existing options.txt without wiping user keybinds."""
    is_low = bool(low_end)
    options_path = Path(game_dir) / "options.txt"
    if not options_path.exists():
        return False
    try:
        lines = options_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        enforced = {
            "enableVsync": "false",
            "maxFps": "260",
            "fullscreenResolution": "",
            "overrideWidth": "0",
            "overrideHeight": "0",
            "entityShadows": "false",
            "clouds": "false",
            "graphicsMode": "0",
            "ao": "false",
            "particles": "2",
            "renderDistance": "6" if is_low else "8",
            "simulationDistance": "5" if is_low else "6",
            "entityDistanceScaling": "0.40" if is_low else "0.50",
            "chunkBuilderMode": "0",
            "biomeBlendRadius": "0",
            "prioritizeChunkUpdates": "0",
            "mipmapLevels": "0",
            "glDebugVerbosity": "0",
            "useNativeTransport": "true",
            "telemetryOptInExtra": "false",
            "inactivityFpsLimit": "minimized",
            "chunkSectionFadeInTime": "0.0",
            "pauseOnLostFocus": "false",
            "smoothCamera": "false",
            "discreteMouseScroll": "true",
            "menuBackgroundBlurriness": "0",
            "syncChunkWrites": "false",
        "pauseOnLostFocus": "false",
        "useVbo": "true",
            "vignette": "false",
            "fovEffectScale": "0.0",
            "distortionEffectScale": "0.0",
            "darknessEffectScale": "0.0",
            "screenEffectScale": "0.0",
        }
        if is_low:
            enforced["glintSpeed"] = "0.0"
            enforced["glintStrength"] = "0.0"
        changed = False
        seen: set[str] = set()
        out_lines: list[str] = []
        for line in lines:
            if ":" not in line:
                out_lines.append(line)
                continue
            k, v = line.split(":", 1)
            if k in enforced:
                seen.add(k)
                if v.strip() != enforced[k]:
                    out_lines.append(f"{k}:{enforced[k]}")
                    changed = True
                else:
                    out_lines.append(line)
            else:
                out_lines.append(line)
        for k, val in enforced.items():
            if k not in seen:
                out_lines.append(f"{k}:{val}")
                changed = True
        if changed:
            _backup_options_file(options_path)
            _write_text_atomic(options_path, "\n".join(out_lines) + "\n")
        return changed
    except OSError:
        return False


def ensure_linux_mouse_fix(game_dir: Path) -> bool:
    """Prevent Linux XWayland/Wayland GLFW mouse snapback by enforcing rawMouseInput:false in options.txt."""
    options_path = Path(game_dir) / "options.txt"
    try:
        Path(game_dir).mkdir(parents=True, exist_ok=True)
        if not options_path.exists():
            options_path.write_text("rawMouseInput:false\n", encoding="utf-8")
            return True
        raw_text = options_path.read_text(encoding="utf-8", errors="ignore")
        if "rawMouseInput:false" in raw_text:
            return False
        if "rawMouseInput:true" in raw_text:
            updated = raw_text.replace("rawMouseInput:true", "rawMouseInput:false")
        else:
            updated = raw_text.rstrip("\n") + "\nrawMouseInput:false\n"
        options_path.write_text(updated, encoding="utf-8")
        return True
    except OSError:
        return False


def _detect_nvidia_driver_major() -> int | None:
    """Return the installed NVIDIA driver major version (e.g. 470, 550) on Linux, or None."""
    nv_ver = Path("/proc/driver/nvidia/version")
    if nv_ver.exists():
        try:
            text = nv_ver.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"Kernel Module\s+(\d+)\.", text) or re.search(r"\b(\d{3})\.\d+", text)
            if m:
                return int(m.group(1))
        except OSError:
            pass
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
                text=True,
                timeout=1.5,
                stderr=subprocess.DEVNULL,
            ).strip()
            m = re.match(r"(\d+)\.", out)
            if m:
                return int(m.group(1))
        except Exception:
            pass
    return None


def build_linux_launch_env_and_cmd(
    cmd: list[str],
    *,
    use_gamemode: bool = True,
    use_mangohud: bool = False,
    use_discrete_gpu: bool = True,
    display_backend: str = "auto",
    force_linux: bool = False,
) -> tuple[list[str], dict[str, str], list[str]]:
    """Wrap Minecraft launch command with Linux gaming boosters, shader caching & Vulkan Wayland fixes."""
    env = os.environ.copy()
    wrapped = list(cmd)
    active_boosts: list[str] = []

    if not (force_linux or is_linux()):
        return wrapped, env, active_boosts

    # High-FPS Linux OpenGL / Vulkan & shader disk cache (without conflicting GL threading)
    env.setdefault("MESA_NO_ERROR", "1")
    env.setdefault("vblank_mode", "0")
    env.setdefault("__GL_SYNC_TO_VBLANK", "0")
    env.setdefault("MESA_GLSL_CACHE_DISABLE", "false")
    env.setdefault("SDL_HINT_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
    env.setdefault("__GL_SHADER_DISK_CACHE", "1")
    env.setdefault("__GL_SHADER_DISK_CACHE_SKIP_CLEANUP", "1")
    shader_cache_dir = CACHE_DIR / "shaders"
    try:
        shader_cache_dir.mkdir(parents=True, exist_ok=True)
        env.setdefault("__GL_SHADER_DISK_CACHE_PATH", str(shader_cache_dir))
        env.setdefault("MESA_SHADER_CACHE_DIR", str(shader_cache_dir))
    except OSError:
        pass
    env.setdefault("MESA_SHADER_CACHE_DISABLE", "false")
    env.setdefault("LIBGL_DRI3_DISABLE", "0")
    env.setdefault("__GL_SHADER_DISK_CACHE_SIZE", "2147483648")
    env.setdefault("MESA_SHADER_CACHE_MAX_SIZE", "2G")
    env.setdefault("MESA_DISK_CACHE_SINGLE_FILE", "1")
    env.setdefault("RADV_PERFTEST", "gpl,nggc")
    env.setdefault("LIBVA_MESSAGING_LEVEL", "0")
    env.setdefault("MESA_LOG_LEVEL", "error")
    env.setdefault("VK_LOADER_DEBUG", "none")
    env.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
    env.setdefault("SDL_VIDEO_VSYNC", "0")
    env.setdefault("CLUTTER_VBLANK", "none")
    env.setdefault("MESA_GLTHREAD", "true")
    env.setdefault("PIPEWIRE_LATENCY", "128/48000")
    env.setdefault("MESA_SHADER_CACHE_MAX_SIZE", "2G")
    env.setdefault("SDL_VIDEO_WAYLAND_ALLOW_LIBDECOR", "0")
    env.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
    env.setdefault("SDL_VIDEO_VSYNC", "0")
    env.setdefault("CLUTTER_VBLANK", "none")
    env.setdefault("MESA_GLTHREAD", "true")
    env.setdefault("PULSE_LATENCY_MSEC", "15")
    env.setdefault("ANV_QUEUE_THREAD_DISABLE", "0")
    env.setdefault("SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "0")
    active_boosts.extend(["MesaGLThread", "ShaderCache"])

    has_nvidia = Path("/proc/driver/nvidia").exists() or bool(shutil.which("nvidia-smi"))
    nv_major = _detect_nvidia_driver_major() if has_nvidia else None
    env.setdefault("MESA_VK_WSI_PRESENT_MODE", "immediate")
    env.setdefault("SDL_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR", "1")
    env.setdefault("SDL_HINT_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR", "1")
    env.setdefault("SDL_RENDER_VSYNC", "0")
    env.setdefault("SDL_HINT_RENDER_VSYNC", "0")
    env.setdefault("KWIN_USE_BUFFER_AGE", "0")
    env.setdefault("XMODIFIERS", "@im=none")
    env.setdefault("GL_SYNC_TO_VBLANK", "0")
    env.setdefault("MESA_GLX_FORCE_ALPHA", "0")
    if has_nvidia:
        # Prevent NVIDIA PRIME/XWayland half-refresh VSync snap, driver yield stalls & frame-queue latency
        env.setdefault("__GL_YIELD", "NOTHING")
        env.setdefault("__GL_THREADED_OPTIMIZATIONS", "1")
        env.setdefault("__GL_TripleBuffer", "1")
        env.setdefault("__GL_MaxFramesAllowed", "2")
        env.setdefault("__GL_GSYNC_ALLOWED", "0")
        env.setdefault("__GL_VRR_ALLOWED", "0")
        env.setdefault("__GL_ALLOW_UNOFFICIAL_PROTOCOL", "1")
        if nv_major is not None and nv_major <= 470:
            env.setdefault("VK_LOADER_LAYERS_DISABLE", "~implicit~")
            active_boosts.append("NVIDIA-Legacy-Tune")

    if not has_nvidia:
        # Mesa (Intel / AMD) gets major FPS boost from mesa_glthread
        env.setdefault("mesa_glthread", "true")

    has_multi_gpu = Path("/sys/class/drm/card1").exists()
    if use_discrete_gpu and (has_multi_gpu or has_nvidia):
        if has_nvidia and has_multi_gpu:
            env.setdefault("__NV_PRIME_RENDER_OFFLOAD", "1")
            env.setdefault("__GLX_VENDOR_LIBRARY_NAME", "nvidia")
            env.setdefault("__NV_PRIME_RENDER_OFFLOAD_PROVIDER", "NVIDIA-G0")
            env.setdefault("__VK_LAYER_NV_optimus", "NVIDIA_only")
            active_boosts.append("DiscreteGPU")
        elif not has_nvidia and has_multi_gpu:
            try:
                drv = Path("/sys/class/drm/card1/device/driver").resolve().name.lower()
            except OSError:
                drv = ""
            if drv != "nouveau":
                env.setdefault("DRI_PRIME", "1")
                active_boosts.append("DiscreteGPU")

    # Fix VK_ERROR_INITIALIZATION_FAILED on Wayland + NVIDIA legacy drivers
    backend = (display_backend or "auto").strip().lower()
    is_wayland = bool(env.get("WAYLAND_DISPLAY")) or env.get("XDG_SESSION_TYPE", "").lower() == "wayland"
    if backend == "x11":
        env["SDL_VIDEODRIVER"] = "x11"
        env["GLFW_PLATFORM"] = "x11"
        active_boosts.append("X11-XWayland")
    elif backend == "wayland":
        env["SDL_VIDEODRIVER"] = "wayland"
        active_boosts.append("Wayland")
    elif is_wayland:
        env["SDL_VIDEODRIVER"] = "x11"
        env["GLFW_PLATFORM"] = "x11"
        active_boosts.append("XWayland-Bypass")

    if use_mangohud and shutil.which("mangohud"):
        wrapped = ["mangohud", *wrapped]
        active_boosts.append("MangoHud")

    if use_gamemode and shutil.which("ionice"):
        wrapped = ["ionice", "-c", "2", "-n", "0", *wrapped]
        active_boosts.append("FastIO")

    if use_gamemode and shutil.which("gamemoderun"):
        wrapped = ["gamemoderun", *wrapped]
        active_boosts.append("GameMode")

    return wrapped, env, active_boosts


def compute_chunk_builder_threads(cores: int | None = None) -> int:
    """Choose optimal Sodium chunk-builder thread count without starving the render thread."""
    c = int(cores or os.cpu_count() or 4)
    if c <= 2:
        return 1
    if c <= 4:
        return 2
    if c <= 8:
        return max(3, c // 2)
    if c <= 16:
        return min(8, c - 4)
    return min(12, c // 2)


def tune_performance_mod_configs(game_dir: Path, overwrite: bool = False) -> dict[str, Any]:
    """Write hardware-aware, high-FPS config files for 16 performance mods (with .orig.bak backups)."""
    cfg_dir = Path(game_dir) / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cores = os.cpu_count() or 4
    chunk_threads = compute_chunk_builder_threads(cores)
    is_low_hw = DEFAULT_SYSTEM_RAM_MB <= 6144 or cores <= 4

    written: list[str] = []

    def _write_if_needed(filename: str, content: str) -> None:
        target = cfg_dir / filename
        if overwrite or not target.exists():
            if target.is_file():
                orig_bak = target.with_name(target.name + ".orig.bak")
                if not orig_bak.exists():
                    try:
                        shutil.copy2(target, orig_bak)
                    except OSError:
                        pass
            _write_text_atomic(target, content)
            written.append(filename)

    # 1. Sodium
    sodium_cfg = {
        "quality": {
            "weather_quality": "FAST",
            "leaves_quality": "FAST",
            "cloud_quality": "OFF",
            "enable_vignette": False,
        },
        "advanced": {
            "enable_memory_tracing": False,
            "use_advanced_staging_buffers": True,
            "use_persistent_mapping": True,
            "cpu_render_ahead_limit": 1 if is_low_hw else 2,
            "chunk_memory_allocator": "ASYNC",
            "allow_direct_memory_access": True,
        },
        "performance": {
            "chunk_builder_threads": chunk_threads,
            "always_defer_chunk_updates_v2": True,
            "animate_only_visible_textures": True,
            "use_entity_culling": True,
            "use_fog_occlusion": True,
            "use_block_face_culling": True,
            "use_compact_vertex_format": True,
            "use_no_error_gl_context": True,
            "use_translucent_face_sorting": False,
        },
    }
    _write_if_needed("sodium-options.json", json.dumps(sodium_cfg, indent=2))

    # 2. Sodium Extra (disables heavy weather/fog/fluid animations for big FPS lift)
    sodium_extra_cfg = {
        "animation_settings": {
            "animation": True,
            "water": False,
            "lava": False,
            "fire": True,
            "portal": False,
            "block_animations": False,
            "sculk_sensor": False,
        },
        "particle_settings": {
            "particles": True,
            "rain_splash": False,
            "block_break": not is_low_hw,
            "block_breaking": not is_low_hw,
        },
        "detail_settings": {
            "sky": True,
            "sun_moon": True,
            "stars": False,
            "rain_snow": False,
            "biome_colors": not is_low_hw,
            "sky_colors": True,
        },
        "render_settings": {
            "global_fog": False,
            "light_updates": True,
            "item_frame": True,
            "armor_stand": True,
            "painting": True,
            "piston": True,
            "beacon_beam": True,
            "limit_beacon_beam_height": True,
        },
        "extra_settings": {
            "show_fps": True,
            "show_fps_extended": True,
            "reduce_resolution_on_mac": True,
            "use_adaptive_sync": False,
            "instant_sneak": False,
        },
    }
    _write_if_needed("sodium-extra-options.json", json.dumps(sodium_extra_cfg, indent=2))

    # 3. ImmediatelyFast
    immfast_cfg = {
        "font_atlas_resizing": True,
        "map_atlas_generation": True,
        "hud_batching": True,
        "fast_text_lookup": True,
        "fast_buffer_upload": True,
        "avoid_redundant_framebuffer_switching": True,
        "experimental_sign_text_buffering": True,
        "experimental_screen_batching": True,
        "experimental_disable_error_checking": True,
    }
    _write_if_needed("immediatelyfast.json", json.dumps(immfast_cfg, indent=2))

    # 4. EntityCulling
    entitycull_cfg = {
        "configVersion": 6,
        "tracingDistance": 24 if is_low_hw else 32,
        "debugMode": False,
        "sleepDelay": 3,
        "hitboxLimit": 24 if is_low_hw else 32,
        "skipBlockEntityCulling": False,
        "skipEntityCulling": False,
        "tickCulling": False,
    }
    _write_if_needed("entityculling.json", json.dumps(entitycull_cfg, indent=2))

    # 5. MoreCulling
    moreculling_toml = (
        "enableSodiumMenu = true\n"
        "cloudCulling = true\n"
        "signTextCulling = true\n"
        "rainCulling = true\n"
        "beaconBeamCulling = true\n"
        "leavesCullingMode = \"FAST\"\n"
        "leavesCullingAmount = 2\n"
        "includeMangroveRoots = true\n"
        "endGatewayCulling = true\n"
        "useBlockStateCulling = true\n"
        "useCustomItemFrameRenderer = true\n"
        "itemFrameMapCulling = true\n"
        "itemFrameLOD = true\n"
        "itemFrameLODRange = 16\n"
        "itemFrame3FaceCulling = true\n"
        "itemFrame3FaceCullingRange = 12.0\n"
        "paintingCulling = true\n"
        "useItemFrame3FaceCulling = true\n"
    )
    _write_if_needed("moreculling.toml", moreculling_toml)

    # 6. ModernFix
    modernfix_props = (
        "# Obsidian Client — High-FPS ModernFix Profile\n"
        "mixin.perf.dynamic_resources=true\n"
        "mixin.perf.faster_item_rendering=true\n"
        "mixin.perf.blast_search_trees=true\n"
        "mixin.perf.deduplicate_location=true\n"
        "mixin.perf.compact_bit_storage=true\n"
        "mixin.perf.clear_mixin_classinfo=true\n"
        "mixin.perf.state_definition_construct=true\n"
        "mixin.perf.thread_priorities=false\n"
    )
    _write_if_needed("modernfix-mixins.properties", modernfix_props)

    # 7. DynamicFPS
    dynamicfps_cfg = {
        "enabled": True,
        "uncap_menu_frame_rate": False,
        "states": {
            "hovered": {"frame_rate_target": 60, "run_garbage_collector": False},
            "unfocused": {"frame_rate_target": 15, "run_garbage_collector": False},
            "abandoned": {"frame_rate_target": 10, "run_garbage_collector": False},
            "hidden": {"frame_rate_target": 1, "run_garbage_collector": True},
        },
    }
    _write_if_needed("dynamic_fps.json", json.dumps(dynamicfps_cfg, indent=2))

    # 8. FerriteCore
    ferrite_props = (
        "# Obsidian Client — FerriteCore RAM Reduction\n"
        "replaceNeighborLookup=true\n"
        "replacePropertyMap=true\n"
        "cacheMultipartPredicates=true\n"
        "modelSides=true\n"
        "threadedAnvilChunkStorage=true\n"
    )
    _write_if_needed("ferritecore-mixin.properties", ferrite_props)

    # 9. Embeddium (Forge/NeoForge Sodium fork)
    embeddium_cfg = {
        "quality": {
            "weather_quality": "FAST",
            "leaves_quality": "FAST",
            "enable_vignette": False,
            "cloud_quality": "OFF",
        },
        "advanced": {
            "enable_memory_tracing": False,
            "use_advanced_staging_buffers": True,
            "use_persistent_mapping": True,
            "cpu_render_ahead_limit": 1 if is_low_hw else 2,
            "chunk_memory_allocator": "ASYNC",
        },
        "performance": {
            "chunk_builder_threads": chunk_threads,
            "always_defer_chunk_updates_v2": True,
            "animate_only_visible_textures": True,
            "use_entity_culling": True,
            "use_fog_occlusion": True,
            "use_block_face_culling": True,
            "use_compact_vertex_format": True,
            "use_no_error_gl_context": True,
        },
    }
    _write_if_needed("embeddium-options.json", json.dumps(embeddium_cfg, indent=2))

    # 10. Lithium
    lithium_props = (
        "# Obsidian Client — Lithium Tick & AI Engine\n"
        "mixin.ai.poi=true\n"
        "mixin.alloc.chunk_random=true\n"
        "mixin.block.hopper=true\n"
        "mixin.chunk.palette=true\n"
        "mixin.entity.collisions=true\n"
        "mixin.math.fast_util=true\n"
    )
    _write_if_needed("lithium.properties", lithium_props)

    # 11. BadOptimizations
    badopt_txt = (
        "config_version=4\n"
        "enable_lightmap_caching=true\n"
        "lightmap_time_change_needed_for_update=80\n"
        "enable_skycolor_caching=true\n"
        "enable_remove_redundant_fov_calculations=true\n"
        "enable_debug_renderer_disable_if_not_needed=true\n"
        "enable_toast_optimizations=true\n"
        "enable_sky_angle_caching_in_worldrenderer=true\n"
        "enable_block_entity_renderer_caching=true\n"
        "enable_entity_renderer_caching=true\n"
        "enable_particle_manager_optimization=true\n"
    )
    _write_if_needed("badoptimizations.txt", badopt_txt)

    # 12. Exordium
    exordium_cfg = {
        "enabled": True,
        "fps": 20 if is_low_hw else 30,
        "custom_gui_fps": True,
        "hotbar": True,
        "experience_bar": True,
        "boss_bar": True,
        "scoreboard": True,
        "chat": True,
        "player_list": True,
    }
    _write_if_needed("exordium.json", json.dumps(exordium_cfg, indent=2))

    # 13. Enhanced Block Entities
    ebe_cfg = {
        "render_enhanced_chests": True,
        "render_enhanced_signs": True,
        "render_enhanced_bells": True,
        "render_enhanced_beds": True,
        "render_enhanced_shulker_boxes": True,
        "render_enhanced_decorated_pots": True,
        "chest_ao": False,
        "sign_ao": False,
        "bell_ao": False,
        "bed_ao": False,
        "shulker_box_ao": False,
        "decorated_pot_ao": False,
        "christmas_chests": "disabled",
        "sign_text_rendering": "smart",
        "experimental_chests": True,
        "experimental_beds": True,
        "experimental_signs": True,
    }
    _write_if_needed("enhancedblockentities.json", json.dumps(ebe_cfg, indent=2))

    # 14. Cull Leaves
    cullleaves_cfg = {
        "enabled": True,
        "cullRoots": True,
        "cullMangroveRoots": True,
    }
    _write_if_needed("cullleaves.json", json.dumps(cullleaves_cfg, indent=2))

    # 15. Nvidium (NVIDIA RTX / GTX 16+ mesh shader GPU rendering)
    nvidium_cfg = {
        "enable_nvidium": True,
        "automatic_memory": True,
        "async_bfs": True,
        "region_keep_distance": 16 if is_low_hw else 24,
        "translucency_sorting_level": "NONE",
    }
    _write_if_needed("nvidium-config.json", json.dumps(nvidium_cfg, indent=2))

    # 16. Noisium (fast singleplayer chunk population / worldgen FPS boost)
    noisium_cfg = {
        "enabled": True,
        "noisiumChunkPopulation": True,
    }
    _write_if_needed("noisium.json", json.dumps(noisium_cfg, indent=2))

    return {"tuned_count": len(written), "files": written, "chunk_builder_threads": chunk_threads}


def restore_options_backup(game_dir: Path) -> dict[str, Any]:
    """Restore user's original pre-Obsidian options.txt and mod configs from .orig.bak backups."""
    restored: list[str] = []
    opts = Path(game_dir) / "options.txt"
    orig_opts = Path(game_dir) / "options.txt.orig.bak"
    if orig_opts.is_file():
        shutil.copy2(orig_opts, opts)
        restored.append("options.txt")
    cfg_dir = Path(game_dir) / "config"
    if cfg_dir.is_dir():
        for bak in cfg_dir.glob("*.orig.bak"):
            target = bak.with_name(bak.name[: -len(".orig.bak")])
            try:
                shutil.copy2(bak, target)
                restored.append(f"config/{target.name}")
            except OSError:
                pass
    return {"restored": restored, "count": len(restored)}


def get_fps_optimization_summary(preset: str = "obsidian_ultra", java_major: int = 21) -> dict[str, Any]:
    """Return a developer-friendly summary of the active hardware-aware FPS tuning profile."""
    cores = os.cpu_count() or 4
    low_hw = DEFAULT_SYSTEM_RAM_MB <= 6144 or cores <= 4
    rec_ram = 2048 if low_hw else min(6144, max(4096, DEFAULT_SYSTEM_RAM_MB // 2))
    sample_flags = build_optimized_jvm_args(preset, java_major, min(1024, rec_ram), rec_ram)
    return {
        "cpu_cores": cores,
        "system_ram_mb": DEFAULT_SYSTEM_RAM_MB,
        "hardware_tier": "low_end" if low_hw else "standard_or_high",
        "preset": preset,
        "chunk_builder_threads": compute_chunk_builder_threads(cores),
        "tuned_mod_configs_count": 16,
        "jvm_flags_count": len(sample_flags),
    }
def fix_fullscreen_fps_cap(game_dir: Path, borderless: bool = True) -> dict[str, Any]:
    """Prevent Fullscreen 60 FPS / half-refresh locks by clearing locked video modes and disabling VSync."""
    options_path = Path(game_dir) / "options.txt"
    patches = {
        "enableVsync": "false",
        "maxFps": "260",
        "fullscreenResolution": "",
        "overrideWidth": "0",
        "overrideHeight": "0",
        "syncChunkWrites": "false",
        "pauseOnLostFocus": "false",
        "useVbo": "true",
    }
    if borderless:
        patches["fullscreen"] = "false"

    rust_res = rust_tune_options(options_path, patches)
    if rust_res is not None:
        rust_res["borderless"] = borderless
        return rust_res

    Path(game_dir).mkdir(parents=True, exist_ok=True)
    if not options_path.exists():
        _write_text_atomic(options_path, "\n".join(f"{k}:{v}" for k, v in patches.items()) + "\n")
        return {"updated": True, "created": True, "keys": len(patches), "borderless": borderless}

    _backup_options_file(options_path)
    lines = options_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    seen: set[str] = set()
    out_lines: list[str] = []
    changed = False
    for line in lines:
        if ":" in line:
            k, v = line.split(":", 1)
            if k in patches:
                seen.add(k)
                if v.strip() != patches[k]:
                    out_lines.append(f"{k}:{patches[k]}")
                    changed = True
                else:
                    out_lines.append(line)
                continue
        out_lines.append(line)
    for k, val in patches.items():
        if k not in seen:
            out_lines.append(f"{k}:{val}")
            changed = True
    if changed:
        _write_text_atomic(options_path, "\n".join(out_lines) + "\n")
    return {"updated": changed, "created": False, "keys": len(patches), "borderless": borderless}
def apply_tier_game_options(game_dir: Path, profile: dict[str, Any]) -> dict[str, Any]:
    """Apply tier-specific renderDistance, simulationDistance & entityDistanceScaling on top of FPS defaults."""
    extreme = bool(profile.get("extreme_options", False))
    res = apply_safe_game_optimizations(game_dir, extreme=extreme, force_update=True)
    ensure_high_fps_options(game_dir, low_end=extreme)

    options_path = Path(game_dir) / "options.txt"
    overrides = {
        "renderDistance": str(profile.get("render_distance", 8)),
        "simulationDistance": str(profile.get("simulation_distance", 6)),
        "entityDistanceScaling": str(profile.get("entity_distance", "0.70")),
        "enableVsync": "false",
        "maxFps": "260",
    }
    rust_res = rust_tune_options(options_path, overrides)
    if rust_res is None and options_path.exists():
        _backup_options_file(options_path)
        lines = options_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        seen: set[str] = set()
        out: list[str] = []
        for line in lines:
            if ":" in line:
                k, _v = line.split(":", 1)
                if k in overrides:
                    out.append(f"{k}:{overrides[k]}")
                    seen.add(k)
                    continue
            out.append(line)
        for k, v in overrides.items():
            if k not in seen:
                out.append(f"{k}:{v}")
        _write_text_atomic(options_path, "\n".join(out) + "\n")
    res["sub_tier"] = profile.get("sub_tier", profile.get("tier", "medium"))
    res["render_distance"] = overrides["renderDistance"]
    return res
