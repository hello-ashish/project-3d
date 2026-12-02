from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import numpy as np
from PIL import Image


def compute_dhash(image: Image.Image, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) for near-duplicate detection."""
    gray = image.convert("L").resize(
        (hash_size + 1, hash_size),
        Image.Resampling.LANCZOS,
    )
    pixels = np.asarray(gray, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return f"{bits:016x}"


def hamming_distance_hex(hex_a: str | None, hex_b: str | None) -> int | None:
    if not hex_a or not hex_b or len(hex_a) != len(hex_b):
        return None
    try:
        return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()
    except ValueError:
        return None


def analyze_image_quality(
    *,
    image: Image.Image,
    width: int,
    height: int,
    exif_metadata: dict[str, Any],
    existing_hashes: list[tuple[UUID, str | None]],
) -> tuple[str, dict[str, Any]]:
    """Run sharpness, blur, exposure, resolution, and near-duplicate preprocessing analysis."""
    # Resize copy to max 1024px side for consistent, fast spatial frequency measurement
    sample = image.copy()
    sample.thumbnail((1024, 1024), Image.Resampling.BILINEAR)
    gray = np.asarray(sample.convert("L"), dtype=np.float32)

    # Discrete 3x3 Laplacian variance for sharpness / blur detection
    if gray.shape[0] >= 3 and gray.shape[1] >= 3:
        center = gray[1:-1, 1:-1]
        laplacian = (
            gray[:-2, 1:-1]
            + gray[2:, 1:-1]
            + gray[1:-1, :-2]
            + gray[1:-1, 2:]
            - 4.0 * center
        )
        sharpness_score = round(float(np.var(laplacian)), 2)
    else:
        sharpness_score = 0.0

    if sharpness_score >= 180.0:
        blur_level = "sharp"
    elif sharpness_score >= 75.0:
        blur_level = "acceptable"
    elif sharpness_score >= 25.0:
        blur_level = "soft"
    else:
        blur_level = "blurry"
    is_blurry = blur_level == "blurry"

    # Exposure & contrast metrics
    mean_luminance = round(float(np.mean(gray)), 2)
    std_luminance = float(np.std(gray))
    shadow_clip_ratio = round(float(np.mean(gray < 12.0)), 4)
    highlight_clip_ratio = round(float(np.mean(gray > 243.0)), 4)

    if mean_luminance < 55.0 or shadow_clip_ratio > 0.35:
        exposure_status = "underexposed"
    elif mean_luminance > 205.0 or highlight_clip_ratio > 0.35:
        exposure_status = "overexposed"
    elif std_luminance < 22.0:
        exposure_status = "low_contrast"
    else:
        exposure_status = "balanced"

    # Resolution assessment
    megapixels = round((width * height) / 1_000_000.0, 2)
    if megapixels >= 8.0:
        resolution_tier = "high"
    elif megapixels >= 1.5:
        resolution_tier = "standard"
    else:
        resolution_tier = "low"

    # Perceptual hash & near-duplicate comparison (Hamming distance <= 6)
    dhash = compute_dhash(image)
    near_duplicates: list[str] = []
    for other_id, other_hash in existing_hashes:
        dist = hamming_distance_hex(dhash, other_hash)
        if dist is not None and dist <= 6:
            near_duplicates.append(str(other_id))

    # Capture-quality score & warnings
    warnings: list[str] = []
    score = 100

    if blur_level == "blurry":
        score -= 40
        warnings.append("Image appears severely blurry (low edge gradient variance).")
    elif blur_level == "soft":
        score -= 18
        warnings.append("Image focus is soft; sharper captures improve feature matching.")

    if exposure_status == "underexposed":
        score -= 22
        warnings.append("Image is underexposed with crushed shadows.")
    elif exposure_status == "overexposed":
        score -= 22
        warnings.append("Image is overexposed with clipped highlights.")
    elif exposure_status == "low_contrast":
        score -= 15
        warnings.append("Low tonal contrast may reduce visual feature distinctiveness.")

    if resolution_tier == "low":
        score -= 18
        warnings.append("Low resolution (< 1.5 MP); higher resolution improves detail.")

    if not exif_metadata:
        score -= 5
        warnings.append("No EXIF camera metadata detected (common in stripped PNG/WebP exports).")

    if near_duplicates:
        score -= 10
        warnings.append(
            f"Near-duplicate visual match detected against {len(near_duplicates)} existing project image(s)."
        )

    quality_score = max(0, min(100, int(score)))
    if quality_score >= 75:
        quality_grade = "good"
    elif quality_score >= 50:
        quality_grade = "fair"
    else:
        quality_grade = "poor"

    report = {
        "sharpnessScore": sharpness_score,
        "blurLevel": blur_level,
        "isBlurry": is_blurry,
        "meanLuminance": mean_luminance,
        "shadowClipRatio": shadow_clip_ratio,
        "highlightClipRatio": highlight_clip_ratio,
        "exposureStatus": exposure_status,
        "megapixels": megapixels,
        "resolutionTier": resolution_tier,
        "perceptualHash": dhash,
        "nearDuplicateAssetIds": near_duplicates,
        "qualityScore": quality_score,
        "qualityGrade": quality_grade,
        "warnings": warnings,
        "analyzedAt": datetime.now(timezone.utc).isoformat(),
    }

    return dhash, report
