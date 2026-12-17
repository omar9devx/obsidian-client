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
import zipfile
from pathlib import Path
from typing import Any

from launcher.platform_utils import is_macos

from launcher.config import (
    CACHE_DIR,
    DEFAULT_SYSTEM_RAM_MB,
)

AIKAR_FLAGS = [
    "-XX:+UseG1GC",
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
    "-XX:G1MixedGCCountTarget=8",
    "-XX:InitiatingHeapOccupancyPercent=15",
    "-XX:G1MixedGCLiveThresholdPercent=90",
    "-XX:G1RSetUpdatingPauseTimePercent=5",
    "-XX:SurvivorRatio=32",
    "-XX:SoftRefLRUPolicyMSPerMB=1000",
            "-XX:CompileThreshold=1500",
]

FPS_FLAGS = [
    "-XX:+UseG1GC",
    "-XX:+ParallelRefProcEnabled",
    "-XX:+AlwaysPreTouch",
    "-XX:+DisableExplicitGC",
    "-XX:+UseStringDeduplication",
    "-XX:MaxGCPauseMillis=35",
    "-XX:G1NewSizePercent=25",
    "-XX:G1ReservePercent=20",
]

from launcher.platform_utils import is_linux, is_windows
from launcher.rust_bridge import rust_build_jvm_args, rust_tune_mod_configs, rust_tune_options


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
    rust_flags = rust_build_jvm_args(preset, java_major, safe_min, safe_max, mc_version=mc_version, custom_args=custom_args, is_win=is_windows(), cores=os.cpu_count() or 4)
    if rust_flags:
        return rust_flags
    base = [
        f"-Xms{safe_min}M",
        f"-Xmx{safe_max}M",
        "-Djava.net.preferIPv4Stack=true",
        "-Djava.net.preferIPv6Addresses=false",
        "-Dvelocity.natives-disabled=true",
        "-Dsun.net.client.defaultConnectTimeout=15000",
        "-Dsun.net.client.defaultReadTimeout=15000",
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
        "-Dio.netty.buffer.checkBounds=false",
        "-Dio.netty.buffer.checkAccessible=false",
        "-XX:+UseFastJNIAccessors",
        "-XX:+UseThreadPriorities",
        "-XX:+DisableExplicitGC",
        "-XX:+PerfDisableSharedMem",
        "-XX:InitialCodeCacheSize=64M",
        "-XX:ReservedCodeCacheSize=512M",
        "-XX:+UseCodeCacheFlushing",
        "-Dorg.lwjgl.opengl.Display.allowSoftwareOpenGL=false",
    ]
    if is_windows():
        base.extend(["-Dsun.java2d.d3d=false", "-Dsun.java2d.noddraw=true", "-Dsun.java2d.ddoffscreen=false", "-Dorg.lwjgl.glfw.checkThread0=false"])
    elif is_macos():
        base.extend(["-XstartOnFirstThread", "-Xdock:name=Obsidian Client", "-Dapple.awt.application.name=Obsidian Client"])
    if java_major >= 24:
        base.append("-XX:+UseCompactObjectHeaders")
    if safe_max <= 30720:
        base.append("-XX:+UseCompressedOops")
    if java_major >= 17:
        base.append("-XX:+SegmentedCodeCache")
    if (preset or "").lower() not in ("low_end", "extreme_fps", "low_ram") and 3072 <= safe_max <= 12288:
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
            "-XX:MaxGCPauseMillis=10",
            "-XX:G1NewSizePercent=25",
            "-XX:G1MaxNewSizePercent=40",
            "-XX:G1HeapRegionSize=16M" if safe_max >= 4096 else "-XX:G1HeapRegionSize=8M",
            "-XX:G1ReservePercent=20",
            "-XX:InitiatingHeapOccupancyPercent=15",
            "-XX:G1HeapWastePercent=5",
            "-XX:G1MixedGCCountTarget=8",
            "-XX:G1MixedGCLiveThresholdPercent=90",
            "-XX:G1RSetUpdatingPauseTimePercent=5",
            "-XX:MaxTenuringThreshold=1",
            "-XX:SurvivorRatio=32",
            "-XX:SoftRefLRUPolicyMSPerMB=1000",
            "-XX:CompileThreshold=1500",
            *(["-XX:G1PeriodicGCInterval=0"] if java_major >= 17 else []),
        ]
        if safe_max >= 3072:
            g1_flags.append("-XX:+AlwaysPreTouch")
        return _dedupe_flags(g1_flags)
    if p in ("zgc", "zgc_smooth"):
        if java_major >= 24:
            return _dedupe_flags([*base, "-XX:+UseZGC", "-XX:+ZUncommit", "-XX:ZUncommitDelay=300", "-XX:+AlwaysPreTouch"])
        if java_major >= 21:
            return _dedupe_flags([*base, "-XX:+UseZGC", "-XX:+ZGenerational", "-XX:+ZUncommit", "-XX:ZUncommitDelay=300", "-XX:+AlwaysPreTouch"])
        if java_major >= 17:
            return _dedupe_flags([*base, "-XX:+UseZGC", "-XX:+ZUncommit", "-XX:+AlwaysPreTouch"])
        return _dedupe_flags([*base, *FPS_FLAGS])
    if p in ("extreme_fps", "low_ram", "low_end"):
        # Ultra-lean flags for old/low-end PCs: NO AlwaysPreTouch (prevents slow launch & swap thrashing)
        return _dedupe_flags([
            *base,
            "-XX:+UseG1GC",
            "-XX:+UseStringDeduplication",
            "-XX:MaxGCPauseMillis=12",
            "-XX:SoftRefLRUPolicyMSPerMB=500",
            *(["-XX:G1PeriodicGCInterval=0"] if java_major >= 17 else []),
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
        "entityShadows": "false",
        "clouds": "false",
        "simulationDistance": "6" if extreme else "8",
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
        "inactivityFpsLimit": "minimized",
        "glDebugVerbosity": "0",
        "narrator": "0",
        "soundCategory_music": "0.0",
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
            "useVbo": "true",
            "narrator": "0",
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
    disable_vsync: bool = True,
) -> tuple[list[str], dict[str, str], list[str]]:
    """Wrap Minecraft launch command with Linux gaming boosters, shader caching & Vulkan Wayland fixes."""
    env = os.environ.copy()
    wrapped = list(cmd)
    active_boosts: list[str] = []

    if not (force_linux or is_linux()):
        return wrapped, env, active_boosts

    # High-FPS Linux OpenGL / Vulkan & shader disk cache (without conflicting GL threading)
    env.setdefault("MESA_NO_ERROR", "1")
    if disable_vsync:
        env.setdefault("vblank_mode", "0")
        env.setdefault("__GL_SYNC_TO_VBLANK", "0")
        env.setdefault("MESA_VK_WSI_PRESENT_MODE", "immediate")
        env.setdefault("SDL_VIDEO_VSYNC", "0")
        env.setdefault("SDL_RENDER_VSYNC", "0")
        env.setdefault("SDL_HINT_RENDER_VSYNC", "0")
        env.setdefault("CLUTTER_VBLANK", "none")
        env.setdefault("GL_SYNC_TO_VBLANK", "0")
        env.setdefault("KWIN_DRM_ALLOW_TEARING", "1")
        env.setdefault("WLR_DRM_NO_ATOMIC", "1")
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
    env.setdefault("MESA_GLTHREAD", "true")
    env.setdefault("PIPEWIRE_LATENCY", "128/48000")
    env.setdefault("SDL_VIDEO_WAYLAND_ALLOW_LIBDECOR", "0")
    env.setdefault("PULSE_LATENCY_MSEC", "15")
    env.setdefault("ANV_QUEUE_THREAD_DISABLE", "0")
    env.setdefault("SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "0")
    active_boosts.extend(["MesaGLThread", "ShaderCache"])

    has_nvidia = Path("/proc/driver/nvidia").exists() or bool(shutil.which("nvidia-smi"))
    nv_major = _detect_nvidia_driver_major() if has_nvidia else None
    env.setdefault("SDL_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR", "1")
    env.setdefault("SDL_HINT_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR", "1")
    env.setdefault("KWIN_USE_BUFFER_AGE", "0")
    env.setdefault("XMODIFIERS", "@im=none")
    env.setdefault("MESA_GLX_FORCE_ALPHA", "0")
    if has_nvidia:
        # Maximize NVIDIA Fullscreen OpenGL/Vulkan throughput without VSync/single-frame stalls
        env.setdefault("__GL_YIELD", "NOTHING")
        env.setdefault("__GL_THREADED_OPTIMIZATIONS", "1")
        env.setdefault("__GL_TripleBuffer", "0" if disable_vsync else "1")
        env.setdefault("__GL_MaxFramesAllowed", "2")
        env.setdefault("__GL_ExperimentalPerfStrategy", "1")
        env.setdefault("__GL_ALLOW_FXAA_USAGE", "0")
        env.setdefault("__NV_DISABLE_EXPLICIT_SYNC", "0")
        # Preserve G-Sync / VRR on VRR-capable displays (do not force-disable VRR)
        env.setdefault("__GL_ALLOW_UNOFFICIAL_PROTOCOL", "1")
        if nv_major is not None and nv_major <= 470:
            env.setdefault("VK_LOADER_LAYERS_DISABLE", "~implicit~")
            active_boosts.append("NVIDIA-Legacy-Tune")

    if not has_nvidia:
        # Mesa (Intel / AMD) gets major FPS boost from mesa_glthread + RADV Vulkan ICD
        env.setdefault("mesa_glthread", "true")
        env.setdefault("AMD_VULKAN_ICD", "RADV")

    drm_dir = Path("/sys/class/drm")
    drm_cards = (
        sorted(p for p in drm_dir.glob("card[0-9]*") if p.name[4:].isdigit())
        if drm_dir.is_dir()
        else []
    )
    has_multi_gpu = len(drm_cards) >= 2 or Path("/sys/class/drm/card1").exists()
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
    elif is_wayland and nv_major is not None and nv_major <= 470:
        env["SDL_VIDEODRIVER"] = "x11"
        env["GLFW_PLATFORM"] = "x11"
        active_boosts.append("XWayland-LegacyNVIDIA")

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


_CONFIG_TO_MOD_KEYWORD = {
    "sodium-options.json": "sodium",
    "sodium-extra-options.json": "sodium-extra",
    "immediatelyfast.json": "immediatelyfast",
    "entityculling.json": "entityculling",
    "moreculling.toml": "moreculling",
    "modernfix-mixins.properties": "modernfix",
    "dynamic_fps.json": "dynamic-fps",
    "ferritecore-mixin.properties": "ferritecore",
    "embeddium-options.json": "embeddium",
    "lithium.properties": "lithium",
    "badoptimizations.txt": "badoptimizations",
    "exordium.json": "exordium",
    "enhancedblockentities.json": "enhancedblockentities",
    "cullleaves.json": "cullleaves",
    "noisium.json": "noisium",
    "vulkanmod_settings.json": "vulkanmod",
    "memoryleakfix.json": "memoryleakfix",
    "particle_core.json": "particle",
    "clumps.json": "clumps",
    "nvidium-config.json": "nvidium",
}


def tune_performance_mod_configs(
    game_dir: Path,
    overwrite: bool = False,
    gpu_vendor: str = "",
    gpu_class: str = "",
    only_installed: bool = False,
) -> dict[str, Any]:
    """Write hardware-aware, high-FPS config files for performance mods (with .orig.bak & .bak backups)."""
    cfg_dir = Path(game_dir) / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    mods_dir = Path(game_dir) / "mods"
    installed_jars = [p.name.lower() for p in mods_dir.glob("*.jar")] if (only_installed and mods_dir.is_dir()) else []
    cores = os.cpu_count() or 4
    chunk_threads = compute_chunk_builder_threads(cores)
    is_low_hw = DEFAULT_SYSTEM_RAM_MB <= 6144 or cores <= 4

    written: list[str] = []

    def _write_if_needed(filename: str, content: str) -> None:
        if only_installed and installed_jars:
            kw = _CONFIG_TO_MOD_KEYWORD.get(filename, "")
            if kw and not any(kw in j.replace("_", "-") for j in installed_jars):
                return
        target = cfg_dir / filename
        if overwrite or not target.exists():
            if target.is_file():
                orig_bak = target.with_name(target.name + ".orig.bak")
                latest_bak = target.with_name(target.name + ".bak")
                try:
                    if not orig_bak.exists():
                        shutil.copy2(target, orig_bak)
                    shutil.copy2(target, latest_bak)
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
            "cpu_render_ahead_limit": 0 if gpu_class == "dedicated_high" else 2,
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
            "bubble": False,
            "smoke": False,
            "portal": False,
            "drip": False,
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
        "dont_add_info_into_debug_hud": True,
    }
    _write_if_needed("immediatelyfast.json", json.dumps(immfast_cfg, indent=2))

    # 4. EntityCulling
    entitycull_cfg = {
        "configVersion": 6,
        "tracingDistance": 24 if is_low_hw else 32,
        "debugMode": False,
        "sleepDelay": 1,
        "hitboxLimit": 24 if is_low_hw else 32,
        "skipBlockEntityCulling": False,
        "skipEntityCulling": False,
        "tickCulling": True,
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
        "mixin.perf.faster_texture_stitching=true\n"
        "mixin.perf.worldgen_allocation=true\n"
        "mixin.perf.nbt_memory_usage=true\n"
    )
    _write_if_needed("modernfix-mixins.properties", modernfix_props)

    # 7. DynamicFPS (zero Alt-Tab GC freeze + snappy menu FPS)
    dynamicfps_cfg = {
        "enabled": True,
        "uncap_menu_frame_rate": True,
        "states": {
            "hovered": {"frame_rate_target": 0, "run_garbage_collector": False},
            "unfocused": {"frame_rate_target": 15, "run_garbage_collector": False},
            "abandoned": {"frame_rate_target": 10, "run_garbage_collector": False},
            "hidden": {"frame_rate_target": 1, "run_garbage_collector": False},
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
            "cpu_render_ahead_limit": 0 if gpu_class == "dedicated_high" else 2,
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

    # 17. MemoryLeakFix
    _write_if_needed("memoryleakfix.json", json.dumps({"active": True, "fixBiomeTemperature": True}, indent=2))

    # 18. Particle Core (cull unseen particles, keep PvP hits crisp)
    _write_if_needed("particle_core.json", json.dumps({
        "reduceAllChance": 0.15 if is_low_hw else 0.0,
        "disableParticles": False,
        "byTypeReductions": {},
        "cullUnderwaterParticles": True,
        "optimizeParticleRendering": True,
    }, indent=2))

    # 19. VulkanMod (ultra-low-latency Vulkan settings when Vulkan backend is used)
    _write_if_needed("vulkanmod_settings.json", json.dumps({
        "frameQueueSize": 2 if gpu_class == "dedicated_high" else 3,
        "indirectDraw": True,
        "uniqueOpaqueLayer": True,
        "backfaceCulling": True,
        "advCulling": 2 if is_low_hw else 1,
        "entityCulling": True,
        "guiOptimizations": True,
        "windowMode": 0,
    }, indent=2))

    # 20. Clumps (merge nearby XP orbs aggressively)
    _write_if_needed("clumps.json", json.dumps({"radius": 3.5, "enabled": True}, indent=2))

    # 21. Nvidium (NVIDIA Turing+ Mesh Shaders — massive FPS lift on GTX 16xx / RTX 20xx-50xx)
    if (gpu_vendor or "").lower() == "nvidia":
        nvidium_cfg = {
            "enable_nvidium": True,
            "automatic_memory": True,
            "max_geometry_memory": 2048 if gpu_class == "dedicated_high" else 1024,
            "async_bfs": True,
            "translucency_sorting_level": "NONE",
            "region_keep_distance": 32,
        }
        _write_if_needed("nvidium-config.json", json.dumps(nvidium_cfg, indent=2))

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
        "inactivityFpsLimit": "minimized",
        "glDebugVerbosity": "0",
        "menuBackgroundBlurriness": "0",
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


def configure_windows_gpu_and_fullscreen(java_exe: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    """Force High-Performance discrete GPU and disable Windows Fullscreen Optimizations (60Hz DWM lock) for Java."""
    result: dict[str, Any] = {"applied": False, "targets": []}
    if env is not None:
        env.setdefault("SHIM_MCCOMPAT", "0x800000001")
        env.setdefault("SDL_VIDEO_VSYNC", "0")
    if not is_windows() or not java_exe:
        return result
    try:
        import winreg  # type: ignore[import-not-found]
    except Exception:
        return result

    java_path = Path(java_exe).resolve()
    candidates = [java_path]
    if java_path.name.lower() == "java.exe":
        javaw = java_path.with_name("javaw.exe")
        if javaw.exists():
            candidates.append(javaw)
    elif java_path.name.lower() == "javaw.exe":
        java_plain = java_path.with_name("java.exe")
        if java_plain.exists():
            candidates.append(java_plain)

    gpu_key_path = r"Software\Microsoft\DirectX\UserGpuPreferences"
    compat_key_path = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
    for exe_p in candidates:
        exe_str = str(exe_p)
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, gpu_key_path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, exe_str, 0, winreg.REG_SZ, "GpuPreference=2;")
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, compat_key_path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, exe_str, 0, winreg.REG_SZ, "~ DISABLEDXMAXIMIZEDWINDOWEDMODE HIGHDPIAWARE")
            result["targets"].append(exe_str)
            result["applied"] = True
        except OSError:
            continue
    return result

def configure_macos_launch_env(env: dict[str, str]) -> dict[str, str]:
    """Apply safe macOS OpenGL/Metal/Retina runtime defaults for MacBook & iMac."""
    env.setdefault("OBJC_DISABLE_INITIALIZE_FORK_SAFETY", "YES")
    env.setdefault("MTL_HUD_ENABLED", "0")
    env.setdefault("NSAppSleepDisabled", "YES")
    env.setdefault("SDL_VIDEO_MAC_FULLSCREEN_SPACES", "1")
    env.setdefault("CA_ASSERT_MAIN_THREAD_TRANSACTIONS", "0")
    env.setdefault("MALLOC_NANO_ZONE", "0")
    return env


def build_macos_launch_env_and_cmd(
    cmd: list[str],
    base_env: dict[str, str] | None = None,
    prevent_sleep: bool = True,
    force_macos: bool = False,
) -> tuple[list[str], dict[str, str], list[str]]:
    """Build optimized macOS launch command & environment for MacBook & iMac."""
    env = dict(os.environ if base_env is None else base_env)
    wrapped = list(cmd)
    boosts: list[str] = []
    if not force_macos and not is_macos():
        return wrapped, env, boosts
    configure_macos_launch_env(env)
    boosts.extend(["NoAppNap", "MetalTune"])
    if prevent_sleep:
        caff = shutil.which("caffeinate") or ("/usr/bin/caffeinate" if Path("/usr/bin/caffeinate").is_file() else None)
        if caff:
            wrapped = [caff, "-di", *wrapped]
            boosts.append("Caffeinate")
    return wrapped, env, boosts


OBSIDIAN_MUTE_MUSIC_PACK = "obsidian_mute_music.zip"

MINECRAFT_MUSIC_EVENTS: tuple[str, ...] = (
    "music.creative",
    "music.credits",
    "music.dragon",
    "music.end",
    "music.game",
    "music.menu",
    "music.under_water",
    "music.nether.basalt_deltas",
    "music.nether.crimson_forest",
    "music.nether.nether_wastes",
    "music.nether.soul_sand_valley",
    "music.nether.warped_forest",
    "music.overworld.badlands",
    "music.overworld.bamboo_jungle",
    "music.overworld.cherry_grove",
    "music.overworld.deep_dark",
    "music.overworld.desert",
    "music.overworld.dripstone_caves",
    "music.overworld.flower_forest",
    "music.overworld.forest",
    "music.overworld.frozen_peaks",
    "music.overworld.grove",
    "music.overworld.jagged_peaks",
    "music.overworld.jungle",
    "music.overworld.lush_caves",
    "music.overworld.meadow",
    "music.overworld.old_growth_taiga",
    "music.overworld.snowy_slopes",
    "music.overworld.sparse_jungle",
    "music.overworld.stony_peaks",
    "music.overworld.swamp",
)


def ensure_music_muted_lock(game_dir: Path, mc_version: str = "") -> dict[str, Any]:
    """Permanently mute ONLY Minecraft background music while preserving all other game audio.

    Layer 1: Builds/repairs a lightweight highest-priority resource pack
             (`resourcepacks/obsidian_mute_music.zip`) whose `assets/minecraft/sounds.json`
             replaces every `music.*` event with an empty sound list (`replace: true, sounds: []`).
             Even if the player raises the in-game Music slider, no background music can play,
             while blocks, PvP hits, footsteps, mobs, weather, ambient, UI, and records work normally.
    Layer 2: Forces `soundCategory_music:0.0` in `options.txt` and keeps the mute pack at the end
             (highest priority) of `resourcePacks:[...]` on every launch.
    """
    gdir = Path(game_dir)
    rp_dir = gdir / "resourcepacks"
    rp_dir.mkdir(parents=True, exist_ok=True)
    pack_path = rp_dir / OBSIDIAN_MUTE_MUSIC_PACK

    classic = _is_classic_mc(mc_version)
    pack_meta = {
        "pack": {
            "pack_format": 1 if classic else 34,
            "supported_formats": {"min_inclusive": 1, "max_inclusive": 999},
            "min_format": 1,
            "max_format": 999,
            "description": "Obsidian Client Built-In Music Mute",
        }
    }
    sounds_map = {event: {"replace": True, "sounds": []} for event in MINECRAFT_MUSIC_EVENTS}

    # Atomic ZIP write so the pack is always intact even if the user deleted or modified it
    tmp_zip = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=rp_dir, prefix=".tmp-music-", suffix=".zip", delete=False
        ) as tmp:
            tmp_zip = Path(tmp.name)
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("pack.mcmeta", json.dumps(pack_meta, indent=2) + "\n")
            zf.writestr(
                "assets/minecraft/sounds.json",
                json.dumps(sounds_map, indent=2) + "\n",
            )
        os.replace(tmp_zip, pack_path)
    finally:
        if tmp_zip is not None:
            tmp_zip.unlink(missing_ok=True)

    # Enforce soundCategory_music:0.0 and highest-priority resourcePacks entry in options.txt
    options_path = gdir / "options.txt"
    pack_entry = OBSIDIAN_MUTE_MUSIC_PACK if classic else f"file/{OBSIDIAN_MUTE_MUSIC_PACK}"
    alt_entry = f"file/{OBSIDIAN_MUTE_MUSIC_PACK}" if classic else OBSIDIAN_MUTE_MUSIC_PACK

    lines = (
        options_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        if options_path.exists()
        else []
    )
    found_music = False
    found_packs = False
    new_lines: list[str] = []

    for line in lines:
        if line.startswith("soundCategory_music:"):
            found_music = True
            new_lines.append("soundCategory_music:0.0")
        elif line.startswith("resourcePacks:"):
            found_packs = True
            raw_val = line.split(":", 1)[1].strip()
            try:
                packs = json.loads(raw_val)
                if not isinstance(packs, list):
                    packs = [] if classic else ["vanilla"]
            except Exception:
                packs = [] if classic else ["vanilla"]
            if not classic and "vanilla" not in packs:
                packs.insert(0, "vanilla")
            # Remove any earlier occurrence so our mute pack is strictly LAST (highest priority)
            packs = [p for p in packs if p not in (pack_entry, alt_entry)]
            packs.append(pack_entry)
            new_lines.append(f"resourcePacks:{json.dumps(packs)}")
        elif line.startswith("incompatibleResourcePacks:"):
            raw_val = line.split(":", 1)[1].strip()
            try:
                inc = json.loads(raw_val)
                if isinstance(inc, list):
                    inc = [p for p in inc if p not in (pack_entry, alt_entry)]
                    new_lines.append(f"incompatibleResourcePacks:{json.dumps(inc)}")
                    continue
            except Exception:
                pass
            new_lines.append(line)
        else:
            new_lines.append(line)

    if not found_music:
        new_lines.append("soundCategory_music:0.0")
    if not found_packs:
        default_packs = [pack_entry] if classic else ["vanilla", pack_entry]
        new_lines.append(f"resourcePacks:{json.dumps(default_packs)}")

    _write_text_atomic(options_path, "\n".join(new_lines) + "\n")
    return {
        "locked": True,
        "pack_path": str(pack_path),
        "pack_entry": pack_entry,
        "muted_events": len(MINECRAFT_MUSIC_EVENTS),
    }
