"""Optimized HTTP clients with connection pooling, parallel health checks, and FPS Mod Suite resolution."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from .platform_utils import get_adoptium_os_arch

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import CACHE_DIR

USER_AGENT = "ObsidianClient/2.3.0 (Cross-Platform Minecraft-Java-Client)"
MOJANG_MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
ADOPTIUM_RELEASES_URL = "https://api.adoptium.net/v3/info/available_releases"
ADOPTIUM_ASSETS_URL = "https://api.adoptium.net/v3/assets/latest/{major}/hotspot"
MODRINTH_API_URL = "https://api.modrinth.com/v2"
CURSEFORGE_API_URL = "https://api.curseforge.com/v1"

MINECRAFT_GAME_ID = 432
CURSEFORGE_MOD_CLASS_ID = 6
CURSEFORGE_MODPACK_CLASS_ID = 4471

# Curated open-source FPS Boost Suite (Modrinth slugs) — outperforms stock Lunar Client
FPS_BOOST_SUITE: list[dict[str, str]] = [
    {"slug": "sodium", "fallback_slug": "embeddium", "name": "Sodium / Embeddium", "role": "Optimized OpenGL renderer; performance varies by system"},
    {"slug": "lithium", "fallback_slug": "radium", "name": "Lithium / Radium", "role": "Game physics, AI & server/client tick optimization"},
    {"slug": "ferrite-core", "name": "FerriteCore", "role": "Reduces memory usage on supported versions"},
    {"slug": "entityculling", "name": "EntityCulling", "role": "Skips rendering unseen entities & block entities"},
    {"slug": "immediatelyfast", "name": "ImmediatelyFast", "role": "Accelerates HUD, entities, particles & GUI rendering"},
    {"slug": "modernfix", "name": "ModernFix", "role": "Much faster startup, lower memory & bug fixes"},
    {"slug": "moreculling", "name": "MoreCulling", "role": "Smart block-face & leaf culling for high FPS"},
    {"slug": "language-reload", "name": "Language Reload", "role": "Instant language & resource reload with lower memory churn"},
    {"slug": "badoptimizations", "name": "BadOptimizations", "role": "Micro-optimizes lightmaps, sky, telemetry & tick overhead"},
    {"slug": "noisium", "name": "Noisium", "role": "Accelerates worldgen & chunk loading throughput"},
    {"slug": "sodium-extra", "name": "Sodium Extra", "role": "Extra particle, animation & cloud FPS controls"},
    {"slug": "reeses-sodium-options", "name": "Reese's Sodium Options", "role": "Fast, clean Sodium video settings menu"},
    {"slug": "dynamic-fps", "name": "Dynamic FPS", "role": "Drops GPU/CPU load when Minecraft is unfocused"},
    {"slug": "ksyxis", "name": "Ksyxis", "role": "Changes spawn chunk preloading to shorten world joins"},
    {"slug": "ebe", "name": "Enhanced Block Entities", "role": "Renders supported block entities more efficiently"},
    {"slug": "cull-leaves", "name": "Cull Leaves", "role": "Skips rendering hidden interior leaf faces in forests"},
    {"slug": "cubes-without-borders", "name": "Cubes Without Borders", "role": "True Borderless Fullscreen (borderless window mode)"},
    {"slug": "exordium", "name": "Exordium", "role": "Renders HUD/GUI separately so 3D world hits max FPS"},
    {"slug": "scalablelux", "name": "ScalableLux", "role": "Rewritten high-speed light engine for faster chunk loading & smoother frametimes"},
    {"slug": "nvidium", "name": "Nvidium", "role": "NVIDIA Turing/RTX mesh-shader GPU renderer for massive FPS & render distance", "gpu_vendor": "nvidia"},
    {"slug": "clumps", "name": "Clumps", "role": "Groups XP orbs into one entity to eliminate PvP & farm lag spikes"},
    {"slug": "fastquit", "name": "FastQuit", "role": "Saves worlds asynchronously in background for instant world exit"},
    {"slug": "memoryleakfix", "name": "Memory Leak Fix", "role": "Fixes vanilla Minecraft memory leaks for rock-solid 1% Lows over long sessions"},
    {"slug": "rrls", "name": "Remove Reloading Screen", "role": "Loads resource packs asynchronously without freezing the game"},
    {"slug": "let-me-despawn", "name": "Let Me Despawn", "role": "Prevents item-holding mobs from permanently draining entity tick budget"},
    {"slug": "alternate-current", "name": "Alternate Current", "role": "Up to 20x faster redstone update engine with zero lag spikes"},
    {"slug": "vmp-fabric", "name": "Very Many Players (VMP)", "role": "Optimizes entity tracking & chunk packets in crowded lobbies & SMPs"},
    {"slug": "particle-core", "name": "Particle Core", "role": "Culls and optimizes particle rendering for smooth PvP & explosion frametimes"},
]

_CACHE_LOCK = threading.Lock()
_MOJANG_MEM: dict[str, Any] = {"data": None, "ts": 0.0, "refreshing": False}
_ADOPTIUM_MEM: dict[str, Any] = {"data": None, "ts": 0.0, "refreshing": False}


def create_pooled_session() -> requests.Session:
    """Create a thread-safe pooled HTTP session with automatic transient retries."""
    session = requests.Session()
    retry = Retry(total=2, backoff_factor=0.3, status_forcelist=(429, 500, 502, 503, 504))
    adapter = HTTPAdapter(pool_connections=32, pool_maxsize=64, max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    return session


HTTP_SESSION = create_pooled_session()



def _write_cache_atomic(cache_file: Any, data: Any) -> None:
    """Write JSON cache atomically so concurrent refreshes never corrupt disk cache."""
    tmp_path = None
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=cache_file.parent, prefix=".cache-", delete=False) as tmp:
            tmp_path = cache_file.parent / os.path.basename(tmp.name)
            json.dump(data, tmp, ensure_ascii=False)
        os.replace(tmp_path, cache_file)
    except OSError:
        pass
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _refresh_mojang_sync() -> dict[str, Any]:
    cache_file = CACHE_DIR / "mojang_manifest_v2.json"
    resp = HTTP_SESSION.get(MOJANG_MANIFEST_URL, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    _write_cache_atomic(cache_file, data)
    with _CACHE_LOCK:
        _MOJANG_MEM["data"] = data
        _MOJANG_MEM["ts"] = time.time()
    return data


def _bg_refresh_mojang() -> None:
    try:
        _refresh_mojang_sync()
    except Exception:
        pass
    finally:
        with _CACHE_LOCK:
            _MOJANG_MEM["refreshing"] = False


def fetch_mojang_versions(force_refresh: bool = False) -> dict[str, Any]:
    """Fetch complete version manifest from Mojang API using memory + disk stale-while-revalidate."""
    now = time.time()
    if not force_refresh:
        with _CACHE_LOCK:
            mem_data = _MOJANG_MEM["data"]
            mem_age = now - _MOJANG_MEM["ts"]
            if mem_data is not None:
                if mem_age >= 900 and not _MOJANG_MEM["refreshing"]:
                    _MOJANG_MEM["refreshing"] = True
                    threading.Thread(target=_bg_refresh_mojang, daemon=True).start()
                return mem_data

        cache_file = CACHE_DIR / "mojang_manifest_v2.json"
        if cache_file.exists():
            try:
                data = json.loads(cache_file.read_text(encoding="utf-8"))
                age = now - cache_file.stat().st_mtime
                with _CACHE_LOCK:
                    _MOJANG_MEM["data"] = data
                    _MOJANG_MEM["ts"] = cache_file.stat().st_mtime
                    if age >= 900 and not _MOJANG_MEM["refreshing"]:
                        _MOJANG_MEM["refreshing"] = True
                        threading.Thread(target=_bg_refresh_mojang, daemon=True).start()
                return data
            except Exception:
                pass

    return _refresh_mojang_sync()


def _refresh_adoptium_sync() -> dict[str, Any]:
    cache_file = CACHE_DIR / "adoptium_releases.json"
    resp = HTTP_SESSION.get(ADOPTIUM_RELEASES_URL, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    _write_cache_atomic(cache_file, data)
    with _CACHE_LOCK:
        _ADOPTIUM_MEM["data"] = data
        _ADOPTIUM_MEM["ts"] = time.time()
    return data


def _bg_refresh_adoptium() -> None:
    try:
        _refresh_adoptium_sync()
    except Exception:
        pass
    finally:
        with _CACHE_LOCK:
            _ADOPTIUM_MEM["refreshing"] = False


def fetch_adoptium_available_releases(force_refresh: bool = False) -> dict[str, Any]:
    """Fetch available Java feature versions (26..8) from Adoptium API with memory + disk caching."""
    now = time.time()
    if not force_refresh:
        with _CACHE_LOCK:
            mem_data = _ADOPTIUM_MEM["data"]
            mem_age = now - _ADOPTIUM_MEM["ts"]
            if mem_data is not None:
                if mem_age >= 21600 and not _ADOPTIUM_MEM["refreshing"]:
                    _ADOPTIUM_MEM["refreshing"] = True
                    threading.Thread(target=_bg_refresh_adoptium, daemon=True).start()
                return mem_data

        cache_file = CACHE_DIR / "adoptium_releases.json"
        if cache_file.exists():
            try:
                data = json.loads(cache_file.read_text(encoding="utf-8"))
                age = now - cache_file.stat().st_mtime
                with _CACHE_LOCK:
                    _ADOPTIUM_MEM["data"] = data
                    _ADOPTIUM_MEM["ts"] = cache_file.stat().st_mtime
                    if age >= 21600 and not _ADOPTIUM_MEM["refreshing"]:
                        _ADOPTIUM_MEM["refreshing"] = True
                        threading.Thread(target=_bg_refresh_adoptium, daemon=True).start()
                return data
            except Exception:
                pass

    return _refresh_adoptium_sync()


def fetch_adoptium_binary_info(major_version: int) -> dict[str, Any] | None:
    """Fetch native OS/Arch (Windows/Linux/macOS, x64/aarch64) JRE (fallback JDK) download info."""
    os_name, arch = get_adoptium_os_arch()
    for image_type in ("jre", "jdk"):
        url = ADOPTIUM_ASSETS_URL.format(major=major_version)
        resp = HTTP_SESSION.get(
            url,
            params={"os": os_name, "architecture": arch, "image_type": image_type},
            timeout=15,
        )
        if resp.status_code == 200:
            assets = resp.json()
            if assets:
                pkg = assets[0].get("binary", {}).get("package", {})
                if pkg.get("link"):
                    return {
                        "major": major_version,
                        "image_type": image_type,
                        "release_name": assets[0].get("release_name", f"temurin-{major_version}"),
                        "version_data": assets[0].get("version", {}),
                        "download_url": pkg["link"],
                        "filename": pkg.get("name", f"temurin-{major_version}.zip"),
                        "size": pkg.get("size", 0),
                        "checksum": pkg.get("checksum", ""),
                    }
    return None


def resolve_modrinth_latest_file(
    slug_or_id: str,
    mc_version: str,
    loader: str,
    api_key: str = "",
) -> dict[str, Any] | None:
    """Resolve the newest compatible Modrinth file for a given MC version and loader."""
    headers = {"Authorization": api_key.strip()} if api_key.strip() else None
    params: dict[str, str] = {}
    if loader.strip():
        params["loaders"] = json.dumps([loader.strip().lower()])
    if mc_version.strip():
        params["game_versions"] = json.dumps([mc_version.strip()])
    resp = HTTP_SESSION.get(
        f"{MODRINTH_API_URL}/project/{slug_or_id}/version",
        params=params,
        headers=headers,
        timeout=15,
    )
    if not resp.ok:
        return None
    versions = resp.json()
    if not versions:
        return None
    v = versions[0]
    files = v.get("files", [])
    primary = next((f for f in files if f.get("primary")), files[0] if files else None)
    if not primary or not primary.get("url"):
        return None
    return {
        "id": v.get("id", ""),
        "name": v.get("name", v.get("version_number", slug_or_id)),
        "download_url": primary["url"],
        "filename": primary.get("filename", f"{slug_or_id}.jar"),
        "size": primary.get("size", 0),
        "sha1": (primary.get("hashes") or {}).get("sha1", ""),
        "project_id": v.get("project_id", slug_or_id),
        "version_id": v.get("id", ""),
        "version_number": v.get("version_number", ""),
        "dependencies": v.get("dependencies", []),
    }


def resolve_modrinth_version_file(version_id: str, mc_version: str, loader: str, api_key: str = "") -> dict[str, Any] | None:
    """Resolve a required exact dependency version without silently upgrading it."""
    headers = {"Authorization": api_key.strip()} if api_key.strip() else None
    response = HTTP_SESSION.get(f"{MODRINTH_API_URL}/version/{version_id}", headers=headers, timeout=15)
    if not response.ok:
        return None
    data = response.json()
    if not isinstance(data, dict):
        return None
    if mc_version and data.get("game_versions") and mc_version not in data["game_versions"]:
        return None
    if loader and data.get("loaders") and loader.lower() not in [str(x).lower() for x in data["loaders"]]:
        return None
    files = data.get("files") or []
    primary = next((f for f in files if f.get("primary")), files[0] if files else None)
    if not primary or not primary.get("url"):
        return None
    return {
        "download_url": primary["url"], "filename": primary.get("filename", f"{version_id}.jar"),
        "size": primary.get("size", 0), "sha1": (primary.get("hashes") or {}).get("sha1", ""),
        "project_id": data.get("project_id", ""), "version_id": data.get("id", version_id),
        "version_number": data.get("version_number", ""), "dependencies": data.get("dependencies", []),
    }


def search_modrinth_modpacks(
    query: str = "",
    mc_version: str = "",
    loader: str = "",
    limit: int = 24,
    offset: int = 0,
    api_key: str = "",
    project_type: str = "all",
    category: str = "",
    sort_by: str = "downloads",
) -> dict[str, Any]:
    """Search mods and/or modpacks on Modrinth v2 API."""
    ptype = (project_type or "all").strip().lower()
    if ptype in ("mod", "modpack", "resourcepack", "shader"):
        facets: list[list[str]] = [[f"project_type:{ptype}"]]
    else:
        facets = [["project_type:mod", "project_type:modpack", "project_type:resourcepack", "project_type:shader"]]

    if mc_version.strip():
        facets.append([f"versions:{mc_version.strip()}"])
    if loader and loader != "all":
        facets.append([f"categories:{loader.strip().lower()}"])
    if category and category != "all":
        facets.append([f"categories:{category.strip().lower()}"])

    valid_sort = ("downloads", "relevance", "newest", "updated", "follows")
    idx = sort_by if sort_by in valid_sort else ("downloads" if not query.strip() else "relevance")
    if query.strip() and sort_by == "downloads":
        idx = "relevance"

    headers = {"Authorization": api_key.strip()} if api_key.strip() else None
    params = {
        "query": query.strip(),
        "facets": json.dumps(facets),
        "limit": min(max(limit, 1), 50),
        "offset": max(offset, 0),
        "index": idx,
    }
    resp = HTTP_SESSION.get(f"{MODRINTH_API_URL}/search", params=params, headers=headers, timeout=20)
    resp.raise_for_status()
    raw = resp.json()
    items = []
    for hit in raw.get("hits", []):
        hit_type = hit.get("project_type") or ("mod" if ptype == "mod" else "modpack")
        slug_or_id = hit.get("slug", hit.get("project_id", ""))
        items.append(
            {
                "source": "modrinth",
                "project_type": hit_type,
                "id": hit.get("project_id", ""),
                "project_id": hit.get("project_id", ""),
                "slug": hit.get("slug", ""),
                "title": hit.get("title", ""),
                "description": hit.get("description", ""),
                "author": hit.get("author", ""),
                "downloads": hit.get("downloads", 0),
                "follows": hit.get("follows", 0),
                "icon_url": hit.get("icon_url") or "",
                "featured_gallery": hit.get("featured_gallery") or ((hit.get("gallery") or [""])[0] if isinstance(hit.get("gallery"), list) else ""),
                "categories": hit.get("categories", []),
                "versions": hit.get("versions", []),
                "latest_version": hit.get("latest_version", ""),
                "url": f"https://modrinth.com/{hit_type}/{slug_or_id}",
            }
        )
    return {"total": raw.get("total_hits", len(items)), "items": items}


def get_modrinth_versions(project_id: str, api_key: str = "") -> list[dict[str, Any]]:
    """Fetch downloadable versions for a Modrinth project."""
    headers = {"Authorization": api_key.strip()} if api_key.strip() else None
    resp = HTTP_SESSION.get(f"{MODRINTH_API_URL}/project/{project_id}/version", headers=headers, timeout=20)
    resp.raise_for_status()
    versions = []
    for v in resp.json():
        files = v.get("files", [])
        primary = next((f for f in files if f.get("primary")), files[0] if files else None)
        if not primary:
            continue
        versions.append(
            {
                "id": v.get("id", ""),
                "name": v.get("name", v.get("version_number", "")),
                "version_number": v.get("version_number", ""),
                "game_versions": v.get("game_versions", []),
                "loaders": v.get("loaders", []),
                "date_published": v.get("date_published", ""),
                "download_url": primary.get("url", ""),
                "filename": primary.get("filename", "modpack.mrpack"),
                "size": primary.get("size", 0),
            }
        )
    return versions


def search_curseforge_modpacks(
    api_key: str,
    query: str = "",
    mc_version: str = "",
    limit: int = 24,
    offset: int = 0,
    project_type: str = "all",
    loader: str = "",
) -> dict[str, Any]:
    """Search mods and/or modpacks on CurseForge Core API (requires x-api-key)."""
    key = api_key.strip()
    if not key:
        raise ValueError("CURSEFORGE_API_KEY_MISSING")

    ptype = (project_type or "all").strip().lower()
    cf_loader_map = {"forge": 1, "fabric": 4, "quilt": 5, "neoforge": 6}
    params: dict[str, Any] = {
        "gameId": MINECRAFT_GAME_ID,
        "pageSize": min(max(limit, 1), 50),
        "index": max(offset, 0),
        "sortField": 2 if not query.strip() else 1,
        "sortOrder": "desc",
    }
    if ptype == "mod":
        params["classId"] = CURSEFORGE_MOD_CLASS_ID
    elif ptype == "modpack":
        params["classId"] = CURSEFORGE_MODPACK_CLASS_ID
    if query.strip():
        params["searchFilter"] = query.strip()
    if mc_version.strip():
        params["gameVersion"] = mc_version.strip()
    if loader and loader.strip().lower() in cf_loader_map:
        params["modLoaderType"] = cf_loader_map[loader.strip().lower()]

    resp = HTTP_SESSION.get(
        f"{CURSEFORGE_API_URL}/mods/search",
        params=params,
        headers={"x-api-key": key},
        timeout=20,
    )
    if resp.status_code in (401, 403):
        raise ValueError("CURSEFORGE_API_KEY_INVALID")
    resp.raise_for_status()
    raw = resp.json()
    items = []
    for mod in raw.get("data", []):
        authors = ", ".join(a.get("name", "") for a in mod.get("authors", []) if a.get("name"))
        logo = (mod.get("logo") or {}).get("thumbnailUrl") or (mod.get("logo") or {}).get("url") or ""
        cats = [c.get("name", "") for c in mod.get("categories", []) if c.get("name")]
        game_versions = sorted(
            {gv.get("gameVersion", "") for gv in mod.get("latestFilesIndexes", []) if gv.get("gameVersion")},
            reverse=True,
        )
        cls_id = mod.get("classId")
        item_type = "modpack" if cls_id == CURSEFORGE_MODPACK_CLASS_ID else "mod"
        items.append(
            {
                "source": "curseforge",
                "project_type": item_type,
                "id": str(mod.get("id", "")),
                "slug": mod.get("slug", ""),
                "title": mod.get("name", ""),
                "description": mod.get("summary", ""),
                "author": authors,
                "downloads": mod.get("downloadCount", 0),
                "icon_url": logo,
                "categories": cats,
                "versions": game_versions,
                "latest_version": game_versions[0] if game_versions else "",
                "url": (mod.get("links") or {}).get("websiteUrl", ""),
            }
        )
    pagination = raw.get("pagination", {})
    return {"total": pagination.get("totalCount", len(items)), "items": items}


def get_curseforge_modpack_files(api_key: str, mod_id: str) -> list[dict[str, Any]]:
    """Fetch downloadable archive files for a CurseForge modpack."""
    key = api_key.strip()
    if not key:
        raise ValueError("CURSEFORGE_API_KEY_MISSING")

    resp = HTTP_SESSION.get(
        f"{CURSEFORGE_API_URL}/mods/{mod_id}/files",
        params={"pageSize": 30},
        headers={"x-api-key": key},
        timeout=20,
    )
    if resp.status_code in (401, 403):
        raise ValueError("CURSEFORGE_API_KEY_INVALID")
    resp.raise_for_status()

    files = []
    for f in resp.json().get("data", []):
        file_id = f.get("id")
        filename = f.get("fileName", f"modpack-{file_id}.zip")
        dl_url = f.get("downloadUrl") or _build_cf_fallback_url(file_id, filename)
        files.append(
            {
                "id": str(file_id),
                "name": f.get("displayName", filename),
                "version_number": f.get("displayName", str(file_id)),
                "game_versions": f.get("gameVersions", []),
                "loaders": [],
                "date_published": f.get("fileDate", ""),
                "download_url": dl_url,
                "filename": filename,
                "size": f.get("fileLength", 0),
            }
        )
    return files


def fetch_curseforge_files_batch(api_key: str, file_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Fetch metadata for multiple CurseForge file IDs in batches."""
    key = api_key.strip()
    if not key or not file_ids:
        return {}

    result: dict[int, dict[str, Any]] = {}
    headers = {"x-api-key": key}
    for i in range(0, len(file_ids), 100):
        chunk = file_ids[i : i + 100]
        resp = HTTP_SESSION.post(f"{CURSEFORGE_API_URL}/mods/files", json={"fileIds": chunk}, headers=headers, timeout=25)
        resp.raise_for_status()
        for item in resp.json().get("data", []):
            fid = int(item["id"])
            fname = item.get("fileName", f"{fid}.jar")
            if not item.get("downloadUrl"):
                item["downloadUrl"] = _build_cf_fallback_url(fid, fname)
            result[fid] = item
    return result


def _build_cf_fallback_url(file_id: int, filename: str) -> str:
    fid_str = str(file_id)
    part1 = fid_str[:4]
    part2 = str(int(fid_str[4:])) if len(fid_str) > 4 else "0"
    return f"https://edge.forgecdn.net/files/{part1}/{part2}/{filename}"


def check_api_health(curseforge_key: str = "", modrinth_key: str = "") -> dict[str, Any]:
    """Test connectivity to all upstream APIs concurrently for sub-second diagnostics."""
    status: dict[str, Any] = {}
    mr_headers = {"Authorization": modrinth_key.strip()} if modrinth_key.strip() else None

    probes: dict[str, Any] = {
        "mojang": lambda: HTTP_SESSION.get(MOJANG_MANIFEST_URL, timeout=10),
        "adoptium": lambda: HTTP_SESSION.get(ADOPTIUM_RELEASES_URL, timeout=10),
        "modrinth": lambda: HTTP_SESSION.get(f"{MODRINTH_API_URL}/search", params={"limit": 1}, headers=mr_headers, timeout=10),
        "microsoft_oauth": lambda: HTTP_SESSION.get(
            "https://login.microsoftonline.com/consumers/v2.0/.well-known/openid-configuration", timeout=10
        ),
        "minecraft_services": lambda: HTTP_SESSION.get("https://api.minecraftservices.com/publickeys", timeout=10),
    }

    if curseforge_key.strip():
        probes["curseforge"] = lambda: HTTP_SESSION.get(
            f"{CURSEFORGE_API_URL}/games/{MINECRAFT_GAME_ID}",
            headers={"x-api-key": curseforge_key.strip()},
            timeout=10,
        )
    else:
        status["curseforge"] = {"ok": False, "error": "No API key configured"}

    def _run_probe(fn: Any) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            r = fn()
            ms = int((time.perf_counter() - t0) * 1000)
            return {"ok": r.status_code == 200, "code": r.status_code, "ms": ms}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    with ThreadPoolExecutor(max_workers=len(probes)) as pool:
        futs = {pool.submit(_run_probe, fn): name for name, fn in probes.items()}
        for fut in as_completed(futs):
            status[futs[fut]] = fut.result()

    return status
