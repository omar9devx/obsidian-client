"""Bridge to the native Rust accelerator binary (obsidian-core).

Automatically locates bundled/compiled `obsidian-core`, auto-installs Rust
(`rustup`) and compiles `rust_core` when running from source if missing, and
offloads heavy I/O and CPU tasks (8+ connection parallel downloads, parallel
file/SHA-1 verification, fast manifest fetching, Minecraft SLP server pinging,
and parallel .jar mod scanning) to Rust with seamless Python Turbo fallback.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable

from .config import APP_DIR

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_RUST_BUILD_LOCK = threading.Lock()
_RUST_INSTALL_ATTEMPTED = False


def _rust_exe_name() -> str:
    return "obsidian-core.exe" if os.name == "nt" else "obsidian-core"


def _cargo_exe_name() -> str:
    return "cargo.exe" if os.name == "nt" else "cargo"


def _find_cargo_binary() -> Path | None:
    found = shutil.which("cargo")
    if found:
        return Path(found)
    cargo_home = Path(os.environ.get("CARGO_HOME") or (Path.home() / ".cargo"))
    cand = cargo_home / "bin" / _cargo_exe_name()
    return cand if cand.is_file() else None


def find_rust_core_binary() -> Path | None:
    """Locate the compiled obsidian-core native binary (bundled, persistent, local, or PATH)."""
    exe = _rust_exe_name()
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "bin" / exe)
    candidates.extend([
        _PROJECT_ROOT / "bin" / exe,
        APP_DIR / "bin" / exe,
        _PROJECT_ROOT / "rust_core" / "target" / "release" / exe,
        _PROJECT_ROOT / "rust_core" / "target" / "debug" / exe,
        Path.home() / ".cargo" / "bin" / exe,
    ])
    for cand in candidates:
        if cand.is_file():
            return cand
    found = shutil.which("obsidian-core")
    return Path(found) if found else None


RUST_CAPABILITIES: tuple[str, ...] = (
    "download-batch",
    "ping-servers",
    "scan-mods",
    "verify-files",
    "fetch-url",
    "hash-file",
    "hash-batch",
    "scan-packs",
    "scan-worlds",
    "archive-dir",
    "safe-extract-zip",
    "extract-natives",
    "dir-stats",
    "analyze-crash",
)


def get_rust_core_status() -> dict[str, Any]:
    """Return runtime status of the native Rust accelerator."""
    binary = find_rust_core_binary()
    cargo = _find_cargo_binary()
    return {
        "available": binary is not None,
        "binary_path": str(binary) if binary else "",
        "engine": "rust" if binary is not None else "python_turbo",
        "cargo_available": cargo is not None,
        "bundled": bool(binary and getattr(sys, "_MEIPASS", None) and str(binary).startswith(str(getattr(sys, "_MEIPASS")))),
        "capabilities": list(RUST_CAPABILITIES),
    }


def install_rust_toolchain(log_cb: Callable[[str], None] | None = None) -> bool:
    """Silently download and install minimal stable Rust via official rustup."""
    if _find_cargo_binary() is not None:
        return True
    try:
        import requests
    except Exception:
        return False

    def _log(msg: str) -> None:
        if log_cb:
            try:
                log_cb(msg)
            except Exception:
                pass

    _log("[Obsidian Rust] Downloading official Rust toolchain (rustup)...")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        with tempfile.TemporaryDirectory(prefix="obs_rustup_") as tmp_dir:
            tmp = Path(tmp_dir)
            if os.name == "nt":
                url = "https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe"
                installer = tmp / "rustup-init.exe"
                with requests.get(url, stream=True, timeout=(10, 60)) as resp:
                    resp.raise_for_status()
                    with installer.open("wb") as f:
                        for chunk in resp.iter_content(chunk_size=131072):
                            if chunk:
                                f.write(chunk)
                cmd = [
                    str(installer),
                    "-y",
                    "--profile",
                    "minimal",
                    "--default-toolchain",
                    "stable",
                    "--no-modify-path",
                ]
            else:
                url = "https://sh.rustup.rs"
                installer = tmp / "rustup-init.sh"
                with requests.get(url, stream=True, timeout=(10, 45)) as resp:
                    resp.raise_for_status()
                    installer.write_bytes(resp.content)
                os.chmod(installer, 0o755)
                cmd = [
                    "sh",
                    str(installer),
                    "-y",
                    "--profile",
                    "minimal",
                    "--default-toolchain",
                    "stable",
                    "--no-modify-path",
                ]
            _log("[Obsidian Rust] Installing minimal Rust compiler...")
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                creationflags=creationflags,
            )
            ok = res.returncode == 0 and _find_cargo_binary() is not None
            if ok:
                _log("[Obsidian Rust] Rust toolchain installed successfully.")
            return ok
    except Exception as exc:
        _log(f"[Obsidian Rust] Auto-install skipped: {exc}")
        return False


def ensure_rust_core_ready(
    auto_install: bool = True,
    log_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Ensure native Rust `obsidian-core` is available, auto-installing Rust and building if needed."""
    global _RUST_INSTALL_ATTEMPTED
    with _RUST_BUILD_LOCK:
        if find_rust_core_binary() is not None:
            return get_rust_core_status()
        if getattr(sys, "frozen", False):
            return get_rust_core_status()
        manifest = _PROJECT_ROOT / "rust_core" / "Cargo.toml"
        if not manifest.is_file():
            return get_rust_core_status()

        cargo = _find_cargo_binary()
        if cargo is None and auto_install and not _RUST_INSTALL_ATTEMPTED:
            _RUST_INSTALL_ATTEMPTED = True
            install_rust_toolchain(log_cb=log_cb)
            cargo = _find_cargo_binary()

        if cargo is None:
            return get_rust_core_status()

        if log_cb:
            try:
                log_cb("[Obsidian Rust] Compiling native obsidian-core accelerator...")
            except Exception:
                pass
        env = os.environ.copy()
        cargo_bin_dir = str(cargo.parent)
        env["PATH"] = f"{cargo_bin_dir}{os.pathsep}{env.get('PATH', '')}"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            res = subprocess.run(
                [str(cargo), "build", "--release", "--manifest-path", str(manifest)],
                cwd=str(_PROJECT_ROOT / "rust_core"),
                env=env,
                capture_output=True,
                text=True,
                timeout=360,
                creationflags=creationflags,
            )
            if res.returncode == 0:
                exe = _rust_exe_name()
                built = _PROJECT_ROOT / "rust_core" / "target" / "release" / exe
                if built.is_file():
                    for dest_dir in (_PROJECT_ROOT / "bin", APP_DIR / "bin"):
                        try:
                            dest_dir.mkdir(parents=True, exist_ok=True)
                            dest = dest_dir / exe
                            shutil.copy2(built, dest)
                            if os.name != "nt":
                                os.chmod(dest, 0o755)
                        except OSError:
                            pass
                    if log_cb:
                        try:
                            log_cb("[Obsidian Rust] Native obsidian-core ready and active.")
                        except Exception:
                            pass
        except Exception:
            pass
        return get_rust_core_status()


def rust_download_batch(
    items: list[dict[str, Any]],
    workers: int = 8,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    on_proc: Callable[[subprocess.Popen[str] | None], None] | None = None,
) -> dict[str, Any] | None:
    """Run high-speed parallel batch download using native Rust obsidian-core."""
    binary = find_rust_core_binary()
    if binary is None:
        return None

    with tempfile.TemporaryDirectory(prefix="obs_rust_dl_") as tmp_dir:
        manifest_path = Path(tmp_dir) / "manifest.json"
        cancel_file = Path(tmp_dir) / "cancel.flag"
        manifest_path.write_text(json.dumps(items), encoding="utf-8")

        cmd = [
            str(binary),
            "download-batch",
            "--workers",
            str(max(1, min(32, int(workers)))),
            "--manifest",
            str(manifest_path),
            "--cancel-file",
            str(cancel_file),
        ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        if on_proc:
            on_proc(proc)

        stop_watch = threading.Event()

        def _watch_cancel() -> None:
            while not stop_watch.is_set():
                if cancel_event is not None and cancel_event.is_set():
                    try:
                        cancel_file.write_text("1", encoding="utf-8")
                    except OSError:
                        pass
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                    return
                stop_watch.wait(0.05)

        watcher = threading.Thread(target=_watch_cancel, daemon=True)
        watcher.start()

        final_event: dict[str, Any] = {"type": "done", "completed": 0, "total": len(items), "bytes": 0, "failed": 0}
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "progress":
                    if on_progress:
                        on_progress(ev)
                elif ev.get("type") in ("done", "cancelled"):
                    final_event = ev
            proc.wait(timeout=10)
        finally:
            stop_watch.set()
            if on_proc:
                on_proc(None)

        return final_event


def rust_verify_files(items: list[dict[str, Any]], workers: int = 8) -> list[dict[str, Any]] | None:
    """Verify file existence, size, and SHA-1 in parallel via native Rust, returning missing items."""
    binary = find_rust_core_binary()
    if binary is None or not items:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="obs_rust_chk_") as tmp_dir:
            manifest_path = Path(tmp_dir) / "verify.json"
            manifest_path.write_text(json.dumps(items), encoding="utf-8")
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            out = subprocess.check_output(
                [
                    str(binary),
                    "verify-files",
                    "--workers",
                    str(max(1, min(32, int(workers)))),
                    "--manifest",
                    str(manifest_path),
                ],
                timeout=20.0,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            missing_indices = json.loads(out)
            if isinstance(missing_indices, list):
                return [items[i] for i in missing_indices if isinstance(i, int) and 0 <= i < len(items)]
    except Exception:
        return None
    return None


def rust_fetch_json(url: str, timeout_ms: int = 12000) -> Any | None:
    """Fetch and parse a JSON URL directly via native Rust ureq if obsidian-core is available."""
    binary = find_rust_core_binary()
    if binary is None or not url:
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        out = subprocess.check_output(
            [str(binary), "fetch-url", "--timeout-ms", str(int(timeout_ms)), url],
            timeout=max(5.0, (timeout_ms / 1000.0) + 3.0),
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        return json.loads(out)
    except Exception:
        return None


def rust_ping_servers(addresses: list[str], timeout: float = 2.0) -> dict[str, dict[str, Any]] | None:
    """Ping Minecraft servers concurrently via native Rust obsidian-core if compiled."""
    binary = find_rust_core_binary()
    if binary is None or not addresses:
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        out = subprocess.check_output(
            [str(binary), "ping-servers", "--timeout-ms", str(int(timeout * 1000)), *addresses],
            timeout=max(4.0, timeout + 3.0),
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        parsed = json.loads(out)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def rust_scan_mods(mods_dir: Path) -> list[dict[str, Any]] | None:
    """Scan a mods folder and extract embedded .jar metadata/icons via native Rust if compiled."""
    binary = find_rust_core_binary()
    if binary is None or not mods_dir.exists():
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        out = subprocess.check_output(
            [str(binary), "scan-mods", str(mods_dir)],
            timeout=8.0,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        parsed = json.loads(out)
        return parsed if isinstance(parsed, list) else None
    except Exception:
        return None


def rust_hash_file(path: Path) -> dict[str, Any] | None:
    """Compute SHA-1 and byte size of a file via native Rust obsidian-core."""
    binary = find_rust_core_binary()
    if binary is None or not path.is_file():
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        out = subprocess.check_output(
            [str(binary), "hash-file", str(path)],
            timeout=10.0,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        parsed = json.loads(out)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def rust_scan_packs(packs_dir: Path) -> list[dict[str, Any]] | None:
    """Scan resourcepacks or shaderpacks directory via native Rust obsidian-core."""
    binary = find_rust_core_binary()
    if binary is None or not packs_dir.is_dir():
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        out = subprocess.check_output(
            [str(binary), "scan-packs", str(packs_dir)],
            timeout=6.0,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        parsed = json.loads(out)
        return parsed if isinstance(parsed, list) else None
    except Exception:
        return None


def rust_archive_dir(src_dir: Path, dst_zip: Path, prefix: str = "") -> dict[str, Any] | None:
    """Compress a directory atomically into a .zip archive via native Rust obsidian-core."""
    binary = find_rust_core_binary()
    if binary is None or not src_dir.is_dir():
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        cmd = [str(binary), "archive-dir", str(src_dir), str(dst_zip)]
        if prefix:
            cmd.extend(["--prefix", str(prefix)])
        out = subprocess.check_output(
            cmd,
            timeout=120.0,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        parsed = json.loads(out)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def rust_hash_batch(paths: list[Path | str], workers: int = 8) -> list[dict[str, Any]] | None:
    """Compute SHA-1, SHA-256, and byte size for a batch of files in parallel via Rust."""
    binary = find_rust_core_binary()
    if binary is None or not paths:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="obs_rust_hash_") as tmp_dir:
            manifest_path = Path(tmp_dir) / "paths.json"
            manifest_path.write_text(json.dumps([str(x) for x in paths]), encoding="utf-8")
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            out = subprocess.check_output(
                [
                    str(binary),
                    "hash-batch",
                    "--workers",
                    str(max(1, min(32, int(workers)))),
                    "--manifest",
                    str(manifest_path),
                ],
                timeout=30.0,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            parsed = json.loads(out)
            return parsed if isinstance(parsed, list) else None
    except Exception:
        return None


def rust_safe_extract_zip(zip_path: Path, dest_dir: Path) -> dict[str, Any] | None:
    """Extract a ZIP archive safely (Zip Slip + symlink guarded) via native Rust obsidian-core.

    Returns None when Rust binary is unavailable (caller falls back to Python).
    Raises ValueError if the Rust binary rejects an unsafe archive entry.
    """
    binary = find_rust_core_binary()
    if binary is None or not zip_path.is_file():
        return None
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        res = subprocess.run(
            [str(binary), "safe-extract-zip", str(zip_path), str(dest_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120.0,
            creationflags=creationflags,
        )
    except Exception:
        return None
    if res.returncode != 0:
        err_text = (res.stderr or "").strip()
        if "Unsafe archive" in err_text or "symbolic link" in err_text:
            raise ValueError(err_text)
        return None
    try:
        parsed = json.loads(res.stdout)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def rust_extract_natives(native_jars: list[tuple[Path, list[str]]], natives_dir: Path) -> dict[str, Any] | None:
    """Extract LWJGL/Minecraft native libraries via native Rust obsidian-core."""
    binary = find_rust_core_binary()
    if binary is None or not native_jars:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="obs_rust_nat_") as tmp_dir:
            manifest_path = Path(tmp_dir) / "natives.json"
            payload = [{"jar": str(jar), "excludes": list(excludes)} for jar, excludes in native_jars]
            manifest_path.write_text(json.dumps(payload), encoding="utf-8")
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            out = subprocess.check_output(
                [
                    str(binary),
                    "extract-natives",
                    "--manifest",
                    str(manifest_path),
                    "--dest",
                    str(natives_dir),
                ],
                timeout=60.0,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            parsed = json.loads(out)
            return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def rust_scan_worlds(saves_dir: Path) -> list[dict[str, Any]] | None:
    """Scan Minecraft worlds folder (recursive sizes, timestamps, icons) in parallel via Rust."""
    binary = find_rust_core_binary()
    if binary is None or not saves_dir.is_dir():
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        out = subprocess.check_output(
            [str(binary), "scan-worlds", str(saves_dir)],
            timeout=15.0,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        parsed = json.loads(out)
        return parsed if isinstance(parsed, list) else None
    except Exception:
        return None


def rust_dir_stats(directory: Path) -> dict[str, Any] | None:
    """Compute recursive disk usage, file count, mods count, and worlds count via Rust."""
    binary = find_rust_core_binary()
    if binary is None or not directory.is_dir():
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        out = subprocess.check_output(
            [str(binary), "dir-stats", str(directory)],
            timeout=15.0,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        parsed = json.loads(out)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def rust_analyze_crash(lines: list[str], exit_code: int) -> dict[str, Any] | None:
    """Analyze Minecraft crash log tail via native Rust obsidian-core."""
    binary = find_rust_core_binary()
    if binary is None or exit_code == 0:
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        tail = "\n".join(lines[-200:])
        res = subprocess.run(
            [str(binary), "analyze-crash", "--exit-code", str(int(exit_code)), "--stdin"],
            input=tail,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
            creationflags=creationflags,
        )
        if res.returncode != 0:
            return None
        parsed = json.loads(res.stdout)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None
def rust_clean_cache(cache_dir: Path, keep: list[str] | None = None) -> dict[str, Any] | None:
    """Clean temporary cache files and directories natively using Rust."""
    exe = find_rust_core_binary()
    if not exe:
        return None
    args = [str(exe), "clean-cache", str(cache_dir)]
    if keep:
        args.extend(["--keep", ",".join(keep)])
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=(getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        data = json.loads(proc.stdout.strip())
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def rust_scan_screenshots(shots_dir: Path, limit: int = 24) -> list[dict[str, Any]] | None:
    """Scan screenshot directory and parse PNG dimensions natively in Rust."""
    exe = find_rust_core_binary()
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [str(exe), "scan-screenshots", str(shots_dir), str(max(1, int(limit)))],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=(getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        data = json.loads(proc.stdout.strip())
        return data if isinstance(data, list) else None
    except Exception:
        return None


def rust_tune_options(options_path: Path, kv: dict[str, str]) -> dict[str, Any] | None:
    """Atomically patch Minecraft options.txt with .orig.bak/.bak backups using Rust."""
    exe = find_rust_core_binary()
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [str(exe), "tune-options", str(options_path), json.dumps(kv)],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=(getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        data = json.loads(proc.stdout.strip())
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def rust_system_info() -> dict[str, Any] | None:
    """Return fast native OS/arch/CPU/RAM telemetry via Rust core if available."""
    return _run_rust_json(["system-info"], timeout=5)


def rust_check_java_installs(dirs: list[Path | str]) -> dict[str, Any] | None:
    """Scan Java installation directories via Rust core if available."""
    str_dirs = [str(d) for d in dirs if d]
    if not str_dirs:
        return {"installs": []}
    return _run_rust_json(["check-java-installs", *str_dirs], timeout=10)


def rust_prune_backups(backups_dir: Path | str, keep: int = 5) -> dict[str, Any] | None:
    """Prune old backup archives keeping the newest `keep` files via Rust core."""
    return _run_rust_json(["prune-backups", str(backups_dir), str(max(1, int(keep)))], timeout=10)
