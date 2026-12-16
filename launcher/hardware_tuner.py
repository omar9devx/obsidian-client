"""Adaptive 7-Tier Hardware Performance Engine for Obsidian Client.

Automatically classifies PCs across 7 granular tiers:
  ultra_low   -> Very Low-End / Potato PC (<= 4 GB RAM or <= 2 cores)
  low         -> Low-End PC (<= 6 GB RAM or <= 4 cores)
  standard    -> Standard / Entry Laptop (6-8 GB RAM, 4 cores)
  medium      -> Mid-Range PC (8-12 GB RAM, 6+ cores)
  upper_mid   -> Upper-Mid PC (12-16 GB RAM, 6-8 cores)
  high        -> High-End Gaming PC (16-24 GB RAM, 8+ cores)
  enthusiast  -> Very High-End / Enthusiast PC (24+ GB RAM, 12+ cores)

While preserving backward-compatible `detected_tier` ("low" | "medium" | "high")
for UI selectors and existing integrations.
"""

from __future__ import annotations

import os
from typing import Any

from .config import DEFAULT_SYSTEM_RAM_MB

ALL_SUB_TIERS = (
    "ultra_low",
    "low",
    "standard",
    "medium",
    "upper_mid",
    "high",
    "enthusiast",
)


def classify_sub_tier(total_ram_mb: int | None = None, cpu_cores: int | None = None) -> tuple[str, str]:
    """Return (coarse_tier, granular_sub_tier) for the host hardware."""
    ram_mb = int(total_ram_mb or DEFAULT_SYSTEM_RAM_MB)
    cores = int(cpu_cores or os.cpu_count() or 4)

    if ram_mb <= 3584 or (ram_mb <= 4096 and cores <= 2):
        return "low", "ultra_low"
    if ram_mb <= 6144 or (ram_mb < 8192 and cores <= 4):
        return "low", "low"
    if ram_mb <= 8192 and cores <= 4:
        return "medium", "standard"
    if ram_mb < 12288:
        return "medium", "medium"
    if ram_mb < 15360 or cores < 8:
        return "medium", "upper_mid"
    if ram_mb >= 24576 and cores >= 12:
        return "high", "enthusiast"
    return "high", "high"


def detect_hardware_profile(total_ram_mb: int | None = None, cpu_cores: int | None = None) -> dict[str, Any]:
    """Inspect host RAM and CPU cores and compute the optimal 7-tier profile."""
    ram_mb = int(total_ram_mb or DEFAULT_SYSTEM_RAM_MB)
    cores = int(cpu_cores or os.cpu_count() or 4)
    coarse_tier, sub_tier = classify_sub_tier(ram_mb, cores)
    profile = compute_tier_profile(sub_tier, total_ram_mb=ram_mb, cpu_cores=cores)
    return {
        "detected_tier": coarse_tier,
        "sub_tier": sub_tier,
        "total_ram_mb": ram_mb,
        "cpu_cores": cores,
        **profile,
    }


def compute_tier_profile(
    tier: str,
    *,
    total_ram_mb: int | None = None,
    cpu_cores: int | None = None,
) -> dict[str, Any]:
    """Compute optimal Minecraft & Obsidian Client settings for any of the 3 coarse or 7 granular tiers."""
    ram_mb = max(2048, int(total_ram_mb or DEFAULT_SYSTEM_RAM_MB))
    cores = max(1, int(cpu_cores or os.cpu_count() or 4))

    raw_tier = (tier or "medium").strip().lower()
    if raw_tier in ALL_SUB_TIERS:
        sub_tier = raw_tier
    elif raw_tier == "low":
        _, sub_tier = classify_sub_tier(min(ram_mb, 6144), min(cores, 4))
    elif raw_tier == "high":
        sub_tier = "enthusiast" if (ram_mb >= 24576 and cores >= 12) else "high"
    else:
        _, detected_sub = classify_sub_tier(ram_mb, cores)
        sub_tier = detected_sub if detected_sub in ("standard", "medium", "upper_mid") else "medium"

    if sub_tier == "ultra_low":
        alloc = max(1024, min(1536, int((ram_mb * 0.38) // 256) * 256))
        min_ram = 512
        return {
            "tier": "low",
            "sub_tier": "ultra_low",
            "label_en": "Very Low-End PC (Zero-Swap Ultra Boost)",
            "label_ar": "جهاز ضعيف جداً (أقصى فريمات ومنع التعليق)",
            "ram_mb": alloc,
            "min_ram_mb": min_ram,
            "jvm_preset": "extreme_fps",
            "parallel_downloads": min(2, max(1, cores)),
            "lite_ui": True,
            "extreme_options": True,
            "render_distance": 5,
            "simulation_distance": 4,
            "entity_distance": "0.35",
            "chunk_threads": 1,
            "process_priority": "high",
            "linux_gamemode": True,
            "linux_discrete_gpu": True,
        }

    if sub_tier == "low":
        alloc = max(1024, min(2560, int((ram_mb * 0.42) // 256) * 256))
        min_ram = min(alloc, 1024 if alloc >= 1536 else 512)
        return {
            "tier": "low",
            "sub_tier": "low",
            "label_en": "Low-End PC (Max Stability & FPS)",
            "label_ar": "جهاز ضعيف (أقصى استقرار وفريمات)",
            "ram_mb": alloc,
            "min_ram_mb": min_ram,
            "jvm_preset": "extreme_fps",
            "parallel_downloads": min(4, max(2, cores)),
            "lite_ui": True,
            "extreme_options": True,
            "render_distance": 6,
            "simulation_distance": 5,
            "entity_distance": "0.45",
            "chunk_threads": min(2, max(1, cores // 2)),
            "process_priority": "high",
            "linux_gamemode": True,
            "linux_discrete_gpu": True,
        }

    if sub_tier == "standard":
        alloc = max(2048, min(3072, int((ram_mb * 0.42) // 256) * 256))
        min_ram = 1024
        return {
            "tier": "medium",
            "sub_tier": "standard",
            "label_en": "Standard PC / Laptop (Smooth High FPS)",
            "label_ar": "جهاز عادي / لابتوب (سلاسة وفريمات مرتفعة)",
            "ram_mb": alloc,
            "min_ram_mb": min_ram,
            "jvm_preset": "obsidian_ultra",
            "parallel_downloads": 6,
            "lite_ui": False,
            "extreme_options": False,
            "render_distance": 8,
            "simulation_distance": 6,
            "entity_distance": "0.60",
            "chunk_threads": 2,
            "process_priority": "high",
            "linux_gamemode": True,
            "linux_discrete_gpu": True,
        }

    if sub_tier == "medium":
        alloc = max(2048, min(4096, int((ram_mb * 0.45) // 512) * 512))
        min_ram = min(alloc, 1024)
        return {
            "tier": "medium",
            "sub_tier": "medium",
            "label_en": "Mid-Range PC (Balanced High FPS)",
            "label_ar": "جهاز متوسط (أداء متوازن وفريمات عالية)",
            "ram_mb": alloc,
            "min_ram_mb": min_ram,
            "jvm_preset": "obsidian_ultra",
            "parallel_downloads": 8,
            "lite_ui": False,
            "extreme_options": False,
            "render_distance": 8,
            "simulation_distance": 6,
            "entity_distance": "0.70",
            "chunk_threads": max(2, min(4, cores // 2)),
            "process_priority": "high",
            "linux_gamemode": True,
            "linux_discrete_gpu": True,
        }

    if sub_tier == "upper_mid":
        alloc = max(4096, min(6144, int((ram_mb * 0.45) // 512) * 512))
        if alloc > ram_mb - 2048:
            alloc = max(2048, ((ram_mb - 2048) // 512) * 512)
        return {
            "tier": "medium",
            "sub_tier": "upper_mid",
            "label_en": "Upper-Mid PC (Turbo High FPS)",
            "label_ar": "جهاز متوسط عالي (أداء توربو وفريمات فائقة)",
            "ram_mb": alloc,
            "min_ram_mb": min(alloc, 1536),
            "jvm_preset": "obsidian_ultra",
            "parallel_downloads": 12,
            "lite_ui": False,
            "extreme_options": False,
            "render_distance": 10,
            "simulation_distance": 8,
            "entity_distance": "0.80",
            "chunk_threads": max(3, min(6, cores // 2)),
            "process_priority": "high",
            "linux_gamemode": True,
            "linux_discrete_gpu": True,
        }

    if sub_tier == "enthusiast":
        alloc = max(6144, min(8192, int((ram_mb * 0.45) // 512) * 512))
        if alloc > ram_mb - 2048:
            alloc = max(2048, ((ram_mb - 2048) // 512) * 512)
        return {
            "tier": "high",
            "sub_tier": "enthusiast",
            "label_en": "Very High-End PC (Maximum Throughput)",
            "label_ar": "جهاز عالي جداً (أقصى قوة واستجابة)",
            "ram_mb": alloc,
            "min_ram_mb": min(alloc, 2048),
            "jvm_preset": "obsidian_ultra",
            "parallel_downloads": 16,
            "lite_ui": False,
            "extreme_options": False,
            "render_distance": 14,
            "simulation_distance": 10,
            "entity_distance": "1.00",
            "chunk_threads": min(8, max(4, cores // 2)),
            "process_priority": "high",
            "linux_gamemode": True,
            "linux_discrete_gpu": True,
        }

    # High-End Gaming PC (16-24 GB RAM, 8+ cores)
    alloc = max(6144, min(8192, int((ram_mb * 0.45) // 512) * 512))
    if alloc > ram_mb - 2048:
        alloc = max(2048, ((ram_mb - 2048) // 512) * 512)
    min_ram = min(alloc, 2048)
    return {
        "tier": "high",
        "sub_tier": "high",
        "label_en": "High-End Gaming PC (Obsidian Ultra)",
        "label_ar": "جهاز عالي / جيمنج (Obsidian Ultra)",
        "ram_mb": alloc,
        "min_ram_mb": min_ram,
        "jvm_preset": "obsidian_ultra",
        "parallel_downloads": 16,
        "lite_ui": False,
        "extreme_options": False,
        "render_distance": 12,
        "simulation_distance": 8,
        "entity_distance": "0.90",
        "chunk_threads": min(6, max(4, cores // 2)),
        "process_priority": "high",
        "linux_gamemode": True,
        "linux_discrete_gpu": True,
    }
