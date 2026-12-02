from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable
from uuid import UUID

import httpx
from PIL import Image, ImageDraw, ImageOps
from stark_shared_types import AICaptureAnalysisReport, AIImageViewInsight

from app.core.config import Settings, get_settings

_VIEW_YAW_HINTS: dict[str, float] = {
    "front_right": 45.0,
    "front-right": 45.0,
    "front_left": -45.0,
    "front-left": -45.0,
    "rear_right": 135.0,
    "rear-right": 135.0,
    "rear_left": -135.0,
    "rear-left": -135.0,
    "right_rear": 135.0,
    "left_rear": -135.0,
    "right_side": 90.0,
    "right": 90.0,
    "left_side": -90.0,
    "left": -90.0,
    "rear": 180.0,
    "back": 180.0,
    "front": 0.0,
}


def _extract_json(text: str) -> dict[str, Any]:
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}
        return {}


def _build_labeled_contact_sheet_b64(
    items: list[tuple[int, str, bytes]],
    *,
    tile_w: int = 336,
    tile_h: int = 216,
    cols: int = 3,
) -> str:
    """Arrange multiple capture images into one labeled contact sheet for single-call Vision AI."""
    if not items:
        raise ValueError("No images provided for contact sheet.")
    cols = min(cols, len(items))
    rows = math.ceil(len(items) / cols)
    header_h = 22
    pad = 8
    cell_w = tile_w
    cell_h = tile_h + header_h

    canvas_w = cols * cell_w + (cols + 1) * pad
    canvas_h = rows * cell_h + (rows + 1) * pad
    sheet = Image.new("RGB", (canvas_w, canvas_h), (16, 20, 26))
    draw = ImageDraw.Draw(sheet)

    for pos, (orig_idx, filename, raw_bytes) in enumerate(items):
        r = pos // cols
        c = pos % cols
        x0 = pad + c * (cell_w + pad)
        y0 = pad + r * (cell_h + pad)

        draw.rectangle([x0, y0, x0 + cell_w, y0 + header_h], fill=(28, 36, 48))
        label = f"[{orig_idx}] {filename[:34]}"
        draw.text((x0 + 6, y0 + 5), label, fill=(235, 242, 250))

        with Image.open(io.BytesIO(raw_bytes)) as im:
            im = ImageOps.exif_transpose(im)
            if im.mode != "RGB":
                im = im.convert("RGB")
            im.thumbnail((tile_w, tile_h), Image.Resampling.BILINEAR)
            tw, th = im.size
            px = x0 + (tile_w - tw) // 2
            py = y0 + header_h + (tile_h - th) // 2
            sheet.paste(im, (px, py))

    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=84)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def resolve_vision_runtime(settings: Settings | None = None) -> tuple[str, str | None]:
    """Return (provider, model) for Vision AI analysis, or ('none', None) if unavailable."""
    cfg = settings or get_settings()
    if not cfg.AI_ENABLED or cfg.AI_PROVIDER == "disabled":
        return ("none", None)

    pref = cfg.AI_PROVIDER
    openai_key = cfg.OPENAI_API_KEY or (cfg.AI_API_KEY if pref == "openai" else None)
    groq_key = cfg.GROQ_API_KEY or (cfg.AI_API_KEY if pref == "groq" else None)
    anthropic_key = cfg.ANTHROPIC_API_KEY or (cfg.AI_API_KEY if pref == "anthropic" else None)
    gemini_key = cfg.GEMINI_API_KEY or (cfg.AI_API_KEY if pref == "gemini" else None)
    vision_model = cfg.AI_VISION_MODEL or cfg.AI_MODEL

    if pref == "groq":
        return ("groq", vision_model or "qwen/qwen3.8-27b") if groq_key else ("none", None)
    if pref == "openai":
        return ("openai", vision_model or "gpt-4o-mini") if openai_key else ("none", None)
    if pref == "gemini":
        return ("gemini", vision_model or "gemini-2.0-flash") if gemini_key else ("none", None)
    if pref == "anthropic":
        return ("anthropic", vision_model or "claude-3-5-sonnet-latest") if anthropic_key else ("none", None)
    if pref == "ollama":
        return ("ollama", vision_model or "qwen3.5:2b")

    if pref == "auto":
        if groq_key:
            return ("groq", vision_model or "qwen/qwen3.8-27b")
        if openai_key:
            return ("openai", vision_model or "gpt-4o-mini")
        if gemini_key:
            return ("gemini", vision_model or "gemini-2.0-flash")
        if anthropic_key:
            return ("anthropic", vision_model or "claude-3-5-sonnet-latest")
        ollama_url = (
            cfg.OLLAMA_BASE_URL or os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
        ).rstrip("/")
        try:
            with httpx.Client(timeout=2.0) as client:
                r = client.get(f"{ollama_url}/api/tags")
                if r.status_code == 200:
                    models = [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
                    if models:
                        preferred = vision_model if vision_model in models else models[0]
                        return ("ollama", preferred)
        except Exception:
            pass

    return ("none", None)


def _call_vision_json(
    *,
    provider: str,
    model: str,
    prompt: str,
    images_b64: list[str],
    settings: Settings,
    keep_alive: str = "2m",
    timeout_sec: float = 60.0,
) -> dict[str, Any]:
    max_attempts = 3
    for attempt in range(max_attempts):
        try:
            if provider == "ollama":
                base_url = settings.OLLAMA_BASE_URL.rstrip("/")
                msg: dict[str, Any] = {"role": "user", "content": prompt}
                if images_b64:
                    msg["images"] = images_b64
                with httpx.Client(timeout=timeout_sec) as client:
                    resp = client.post(
                        f"{base_url}/api/chat",
                        json={
                            "model": model,
                            "stream": False,
                            "think": False,
                            "format": "json",
                            "keep_alive": keep_alive,
                            "messages": [msg],
                        },
                    )
                    resp.raise_for_status()
                    content = resp.json()["message"]["content"]
                return _extract_json(content)

            if provider in ("openai", "groq"):
                if provider == "groq":
                    api_key = settings.GROQ_API_KEY or settings.AI_API_KEY
                    base_url = (settings.AI_BASE_URL or "https://api.groq.com/openai/v1").rstrip("/")
                else:
                    api_key = settings.OPENAI_API_KEY or settings.AI_API_KEY
                    base_url = (settings.AI_BASE_URL or "https://api.openai.com/v1").rstrip("/")
                parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
                for b64 in images_b64:
                    parts.append(
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                    )
                with httpx.Client(timeout=timeout_sec) as client:
                    resp = client.post(
                        f"{base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={
                            "model": model,
                            "response_format": {"type": "json_object"},
                            "temperature": 0.1,
                            "max_tokens": 750,
                            "messages": [{"role": "user", "content": parts}],
                        },
                    )
                    if resp.status_code == 429 and attempt < max_attempts - 1:
                        wait_s = float(resp.headers.get("retry-after") or (4.0 * (attempt + 1)))
                        time.sleep(min(wait_s, 15.0))
                        continue
                    resp.raise_for_status()
                    content = resp.json()["choices"][0]["message"]["content"]
                return _extract_json(content)

            if provider == "gemini":
                api_key = settings.GEMINI_API_KEY or settings.AI_API_KEY
                parts_g: list[dict[str, Any]] = [{"text": prompt}]
                for b64 in images_b64:
                    parts_g.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})
                with httpx.Client(timeout=timeout_sec) as client:
                    resp = client.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                        json={
                            "contents": [{"role": "user", "parts": parts_g}],
                            "generationConfig": {"responseMimeType": "application/json"},
                        },
                    )
                    resp.raise_for_status()
                    content = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return _extract_json(content)

            if provider == "anthropic":
                api_key = settings.ANTHROPIC_API_KEY or settings.AI_API_KEY
                parts_a: list[dict[str, Any]] = []
                for b64 in images_b64:
                    parts_a.append(
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": "image/jpeg", "data": b64},
                        }
                    )
                parts_a.append({"type": "text", "text": prompt})
                with httpx.Client(timeout=timeout_sec) as client:
                    resp = client.post(
                        "https://api.anthropic.com/v1/messages",
                        headers={
                            "x-api-key": api_key or "",
                            "anthropic-version": "2023-06-01",
                        },
                        json={
                            "model": model,
                            "max_tokens": 1024,
                            "messages": [{"role": "user", "content": parts_a}],
                        },
                    )
                    resp.raise_for_status()
                    content = resp.json()["content"][0]["text"]
                return _extract_json(content)

            raise RuntimeError(f"Unsupported Vision AI provider: {provider}")
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429 and attempt < max_attempts - 1:
                time.sleep(4.0 * (attempt + 1))
                continue
            raise
    return {}


def _infer_yaw_from_viewpoint(viewpoint: str, raw_yaw: Any) -> float:
    norm = viewpoint.lower().strip().replace(" ", "_")
    hint: float | None = None
    for key, val in _VIEW_YAW_HINTS.items():
        if key in norm:
            hint = val
            break
    if isinstance(raw_yaw, (int, float)):
        clamped = float(max(-180.0, min(180.0, raw_yaw)))
        if hint is not None and abs(clamped - hint) > 55.0:
            return hint
        return clamped
    return hint if hint is not None else 0.0


def analyze_capture_images_with_ai(
    *,
    images: list[tuple[UUID, str, bytes]],
    project_category: str = "general",
    settings: Settings | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
    unload_after: bool = True,
) -> AICaptureAnalysisReport:
    """Analyze capture set images with Vision AI (single contact sheet per batch) before 3D reconstruction."""
    cfg = settings or get_settings()
    provider, model = resolve_vision_runtime(cfg)
    now = datetime.now(timezone.utc)

    if provider == "none" or not model:
        return AICaptureAnalysisReport(
            provider="none",
            model=None,
            subjectSummary="No Vision AI provider configured; proceeding without semantic pre-analysis.",
            sceneDomain=project_category,
            detectedObjects=[],
            geometricConsistency="partial_overlap",
            recommendedEngine="ai_vision_depth",
            recommendedAssetIds=[aid for aid, _, _ in images],
            perImageInsights=[
                AIImageViewInsight(
                    assetId=aid,
                    filename=fname,
                    viewpoint="unknown",
                    yawDegEstimate=0.0,
                    pitchDegEstimate=0.0,
                    consistencyScore=0.5,
                    includeInReconstruction=True,
                    detectedElements=[],
                    summary="Vision AI unavailable; included by default.",
                )
                for aid, fname, _ in images
            ],
            notes=["Configure GROQ_API_KEY (or OPENAI/GEMINI/ANTHROPIC/OLLAMA) to enable Vision AI pre-analysis."],
            analyzedAt=now,
        )

    total = len(images)
    indexed_images = [(idx, fname, raw_bytes) for idx, (_, fname, raw_bytes) in enumerate(images)]
    batch_size = 9
    batches = [indexed_images[i : i + batch_size] for i in range(0, len(indexed_images), batch_size)]

    insights_by_idx: dict[int, AIImageViewInsight] = {}
    subject_summary = f"Analyzed {total} capture image(s)."
    scene_domain = project_category
    detected_objects: list[str] = []
    consistency = "partial_overlap"
    notes: list[str] = []
    rec_indices: list[int] = []

    for b_idx, batch in enumerate(batches):
        if on_progress:
            first_n = batch[0][0] + 1
            last_n = batch[-1][0] + 1
            on_progress(
                last_n,
                total,
                f"Vision AI ({provider}/{model}) inspecting views {first_n}–{last_n}/{total}...",
            )

        sheet_b64 = _build_labeled_contact_sheet_b64(batch)
        manifest_text = ", ".join(f"[{idx}] {fname}" for idx, fname, _ in batch)
        prompt = (
            "Inspect this labeled contact sheet of source images for 3D reconstruction.\n"
            f"Category: {project_category} | Tiles: {manifest_text}\n"
            "Compare structural consistency across ALL numbered tiles and return valid JSON ONLY:\n"
            "{\n"
            '  "subjectSummary": "1 concise sentence describing the 3D subject",\n'
            '  "sceneDomain": "building|interior|vehicle|machine|furniture|natural_environment|general",\n'
            '  "detectedObjects": ["up to 8 main components"],\n'
            '  "geometricConsistency": "consistent_multiview|partial_overlap|synthetic_or_inconsistent",\n'
            '  "recommendedIndices": [all valid tile indices],\n'
            '  "notes": ["1-2 short observations"],\n'
            '  "perImage": [\n'
            '    {"index": 0, "viewpoint": "front|front_right|front_left|right_side|left_side|rear|rear_right|rear_left|aerial_3_4|detail", "yawDegEstimate": 0, "pitchDegEstimate": 0, "consistencyScore": 0.95, "summary": "max 5 words"}\n'
            "  ]\n"
            "}\n"
            "Include an entry in perImage for EVERY tile index."
        )

        is_last_batch = b_idx == len(batches) - 1
        try:
            parsed = _call_vision_json(
                provider=provider,
                model=model,
                prompt=prompt,
                images_b64=[sheet_b64],
                settings=cfg,
                keep_alive="0" if (unload_after and is_last_batch and provider == "ollama") else "2m",
                timeout_sec=60.0,
            )

            if b_idx == 0 and parsed.get("subjectSummary"):
                subject_summary = str(parsed["subjectSummary"]).strip()
            if b_idx == 0 and parsed.get("sceneDomain"):
                scene_domain = str(parsed["sceneDomain"]).strip()
            for obj in parsed.get("detectedObjects") or []:
                s_obj = str(obj).strip()
                if s_obj and s_obj not in detected_objects:
                    detected_objects.append(s_obj)
            raw_cons = str(parsed.get("geometricConsistency") or "").strip()
            if b_idx == 0 and raw_cons in (
                "consistent_multiview",
                "partial_overlap",
                "synthetic_or_inconsistent",
            ):
                consistency = raw_cons
            for n in parsed.get("notes") or []:
                s_n = str(n).strip()
                if s_n and s_n not in notes:
                    notes.append(s_n)

            raw_rec = parsed.get("recommendedIndices") or []
            if isinstance(raw_rec, list):
                for idx_val in raw_rec:
                    if isinstance(idx_val, int) and 0 <= idx_val < total and idx_val not in rec_indices:
                        rec_indices.append(idx_val)

            for row in parsed.get("perImage") or []:
                if not isinstance(row, dict):
                    continue
                idx_val = row.get("index")
                if not isinstance(idx_val, int) or not (0 <= idx_val < total):
                    continue
                asset_id, filename, _ = images[idx_val]
                viewpoint = str(row.get("viewpoint") or "front").strip() or "front"
                yaw = _infer_yaw_from_viewpoint(viewpoint, row.get("yawDegEstimate"))
                pitch = float(row.get("pitchDegEstimate") or 0.0)
                cscore = float(row.get("consistencyScore") or 0.85)
                elements = [str(e).strip() for e in (row.get("detectedElements") or []) if str(e).strip()][:8]
                summary = str(row.get("summary") or f"View '{viewpoint}' of {filename}").strip()
                insights_by_idx[idx_val] = AIImageViewInsight(
                    assetId=asset_id,
                    filename=filename,
                    viewpoint=viewpoint,
                    yawDegEstimate=round(yaw, 1),
                    pitchDegEstimate=round(max(-45.0, min(60.0, pitch)), 1),
                    consistencyScore=round(max(0.0, min(1.0, cscore)), 2),
                    includeInReconstruction=True,
                    detectedElements=elements,
                    summary=summary,
                )
        except Exception as exc:
            notes.append(f"Vision AI batch {b_idx + 1} warning: {exc}")

    # Ensure every input image has an entry
    per_image: list[AIImageViewInsight] = []
    for idx, (asset_id, filename, _) in enumerate(images):
        if idx in insights_by_idx:
            per_image.append(insights_by_idx[idx])
        else:
            per_image.append(
                AIImageViewInsight(
                    assetId=asset_id,
                    filename=filename,
                    viewpoint="front",
                    yawDegEstimate=0.0,
                    pitchDegEstimate=0.0,
                    consistencyScore=0.5,
                    includeInReconstruction=True,
                    detectedElements=[],
                    summary=f"Included view {filename}.",
                )
            )

    if not detected_objects:
        for item in per_image:
            for el in item.detected_elements:
                if el not in detected_objects:
                    detected_objects.append(el)
    detected_objects = detected_objects[:10]

    if not rec_indices:
        rec_indices = list(range(total))

    if consistency == "synthetic_or_inconsistent":
        best_idx = max(
            rec_indices,
            key=lambda i: (
                per_image[i].consistency_score,
                1 if "front" in per_image[i].viewpoint.lower() else 0,
            ),
        )
        rec_indices = [best_idx]
        notes.append(
            f"Views appear geometrically inconsistent across angles; AI selected '{per_image[best_idx].filename}' "
            f"({per_image[best_idx].viewpoint}) as the coherent primary anchor for 3D depth reconstruction."
        )

    rec_set = set(rec_indices)
    for i, item in enumerate(per_image):
        item.include_in_reconstruction = i in rec_set

    recommended_engine = (
        "colmap" if consistency == "consistent_multiview" and len(rec_indices) >= 12 else "ai_vision_depth"
    )

    return AICaptureAnalysisReport(
        provider=provider,
        model=model,
        subjectSummary=subject_summary,
        sceneDomain=scene_domain,
        detectedObjects=detected_objects,
        geometricConsistency=consistency,  # type: ignore[arg-type]
        recommendedEngine=recommended_engine,  # type: ignore[arg-type]
        recommendedAssetIds=[per_image[i].asset_id for i in rec_indices],
        perImageInsights=per_image,
        notes=notes,
        analyzedAt=datetime.now(timezone.utc),
    )
