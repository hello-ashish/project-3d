from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings
from app.core.errors import AppError
from app.services.asset_formats import FUTURE_EXTENSIONS, SUPPORTED_IMAGE_EXTENSIONS

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")

_PIL_FORMAT_TO_MIME = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}

_EXT_TO_PIL_FORMAT = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}

_DECLARED_MIME_ALIASES = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/pjpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}


@dataclass(frozen=True)
class ValidatedImageUpload:
    sanitized_filename: str
    canonical_ext: str
    mime_type: str
    pil_format: str
    raw_checksum_sha256: str
    normalized_bytes: bytes
    thumbnail_bytes: bytes
    width: int
    height: int
    orientation_normalized: bool
    exif_metadata: dict[str, Any]
    camera_metadata: dict[str, Any]
    captured_at: datetime | None
    normalized_image: Image.Image


def sanitize_display_filename(filename: str | None) -> str:
    base = Path(filename or "upload.jpg").name
    clean = _CONTROL_CHARS_RE.sub("", base).strip()
    if not clean:
        clean = "upload.jpg"
    return clean[:240]


def _sniff_magic_format(data: bytes) -> str | None:
    if len(data) < 12:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def _exif_value_to_json(val: Any) -> Any:
    if isinstance(val, bytes):
        try:
            return val.decode("utf-8", errors="ignore").strip("\x00 ")[:200]
        except Exception:
            return None
    if hasattr(val, "numerator") and hasattr(val, "denominator"):
        denom = float(val.denominator)
        return round(float(val.numerator) / denom, 6) if denom != 0 else None
    if isinstance(val, (tuple, list)):
        return [_exif_value_to_json(item) for item in val[:16]]
    if isinstance(val, (int, float, str, bool)) or val is None:
        return val
    return str(val)[:200]


def _parse_exif_datetime(raw: str | None) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(raw.strip(), fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _extract_exif_and_camera(img: Image.Image) -> tuple[dict[str, Any], dict[str, Any], datetime | None, int]:
    exif_raw = img.getexif()
    if not exif_raw:
        camera = {
            "make": None,
            "model": None,
            "lensModel": None,
            "focalLengthMm": None,
            "focalLength35mm": None,
            "apertureFNumber": None,
            "exposureTimeSec": None,
            "iso": None,
            "hasGpsTags": False,
            "poseStatus": "unknown_uncalibrated",
            "disclaimer": (
                "Exact 6DoF camera positions and calibrated intrinsics cannot be determined "
                "from ordinary image EXIF metadata alone; Structure-from-Motion calibration is required."
            ),
        }
        return {}, camera, None, 1

    tag_map = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif_raw.items()}
    # Include EXIF IFD (focal length, exposure, ISO, etc.)
    try:
        exif_ifd = exif_raw.get_ifd(ExifTags.IFD.Exif)
        for k, v in exif_ifd.items():
            tag_map[ExifTags.TAGS.get(k, str(k))] = v
    except Exception:
        pass

    has_gps = False
    try:
        gps_ifd = exif_raw.get_ifd(ExifTags.IFD.GPSInfo)
        has_gps = bool(gps_ifd)
    except Exception:
        has_gps = False

    allow_keys = (
        "Make",
        "Model",
        "LensModel",
        "Software",
        "Orientation",
        "DateTimeOriginal",
        "DateTime",
        "FocalLength",
        "FocalLengthIn35mmFilm",
        "FNumber",
        "ExposureTime",
        "ISOSpeedRatings",
        "PhotographicSensitivity",
        "ExposureBiasValue",
        "WhiteBalance",
        "Flash",
        "ColorSpace",
    )

    clean_exif: dict[str, Any] = {}
    for key in allow_keys:
        if key in tag_map:
            converted = _exif_value_to_json(tag_map[key])
            if converted not in (None, ""):
                clean_exif[key] = converted

    orientation = int(clean_exif.get("Orientation") or 1)
    captured_at = _parse_exif_datetime(
        clean_exif.get("DateTimeOriginal") or clean_exif.get("DateTime")
    )

    iso_val = clean_exif.get("ISOSpeedRatings") or clean_exif.get("PhotographicSensitivity")
    if isinstance(iso_val, list) and iso_val:
        iso_val = iso_val[0]

    camera = {
        "make": clean_exif.get("Make"),
        "model": clean_exif.get("Model"),
        "lensModel": clean_exif.get("LensModel"),
        "focalLengthMm": clean_exif.get("FocalLength"),
        "focalLength35mm": clean_exif.get("FocalLengthIn35mmFilm"),
        "apertureFNumber": clean_exif.get("FNumber"),
        "exposureTimeSec": clean_exif.get("ExposureTime"),
        "iso": int(iso_val) if isinstance(iso_val, (int, float)) else None,
        "hasGpsTags": has_gps,
        "poseStatus": "unknown_uncalibrated",
        "disclaimer": (
            "Exact 6DoF camera positions and calibrated intrinsics cannot be determined "
            "from ordinary image EXIF metadata alone; Structure-from-Motion calibration is required."
        ),
    }

    return clean_exif, camera, captured_at, orientation


def validate_and_normalize_image(
    *,
    raw_bytes: bytes,
    filename: str | None,
    declared_content_type: str | None,
) -> ValidatedImageUpload:
    settings = get_settings()
    sanitized_name = sanitize_display_filename(filename)
    ext = Path(sanitized_name).suffix.lower()

    if len(raw_bytes) == 0:
        raise AppError(
            "Uploaded file is empty.",
            code="EMPTY_FILE",
            status_code=400,
        )

    if len(raw_bytes) > settings.MAX_UPLOAD_FILE_BYTES:
        max_mb = round(settings.MAX_UPLOAD_FILE_BYTES / (1024 * 1024), 1)
        raise AppError(
            f"File '{sanitized_name}' exceeds maximum allowed size of {max_mb} MB.",
            code="FILE_TOO_LARGE",
            status_code=413,
            details={"maxBytes": settings.MAX_UPLOAD_FILE_BYTES, "actualBytes": len(raw_bytes)},
        )

    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        future_spec = FUTURE_EXTENSIONS.get(ext)
        if future_spec is not None:
            raise AppError(
                f"Format '{ext}' ({future_spec.notes}) is not yet supported in Phase 2. Supported formats: JPG, JPEG, PNG, WebP.",
                code="UNSUPPORTED_FUTURE_FORMAT",
                status_code=415,
            )
        raise AppError(
            f"Unsupported file extension '{ext or 'none'}'. Allowed image formats: JPG, JPEG, PNG, WebP.",
            code="INVALID_FILE_EXTENSION",
            status_code=415,
        )

    magic_format = _sniff_magic_format(raw_bytes)
    expected_from_ext = _EXT_TO_PIL_FORMAT[ext]
    if magic_format is None or magic_format != expected_from_ext:
        raise AppError(
            f"File content of '{sanitized_name}' does not match a valid {expected_from_ext} image signature.",
            code="INVALID_IMAGE_SIGNATURE",
            status_code=415,
        )

    if declared_content_type:
        norm_mime = declared_content_type.split(";")[0].strip().lower()
        if norm_mime and norm_mime != "application/octet-stream":
            mime_format = _DECLARED_MIME_ALIASES.get(norm_mime)
            if mime_format != magic_format:
                raise AppError(
                    f"Declared MIME type '{norm_mime}' does not match image content ({magic_format}).",
                    code="MIME_MISMATCH",
                    status_code=415,
                )

    raw_checksum = hashlib.sha256(raw_bytes).hexdigest()

    # Decompression bomb protection
    Image.MAX_IMAGE_PIXELS = settings.MAX_IMAGE_PIXELS

    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe_img:
            probe_img.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise AppError(
            f"File '{sanitized_name}' failed image integrity verification: {exc}",
            code="CORRUPT_OR_UNSAFE_IMAGE",
            status_code=400,
        ) from exc

    try:
        with Image.open(io.BytesIO(raw_bytes)) as src_img:
            if src_img.format not in _PIL_FORMAT_TO_MIME:
                raise AppError(
                    f"Unsupported decoded image format: {src_img.format}",
                    code="INVALID_IMAGE_FORMAT",
                    status_code=415,
                )

            src_img.load()
            exif_metadata, camera_metadata, captured_at, original_orientation = (
                _extract_exif_and_camera(src_img)
            )

            normalized = ImageOps.exif_transpose(src_img)
            width, height = normalized.size

            if (
                width < settings.MIN_IMAGE_DIMENSION
                or height < settings.MIN_IMAGE_DIMENSION
            ):
                raise AppError(
                    f"Image dimensions ({width}x{height}) are below minimum {settings.MIN_IMAGE_DIMENSION}px requirement.",
                    code="IMAGE_DIMENSIONS_TOO_SMALL",
                    status_code=400,
                )

            if (
                width > settings.MAX_IMAGE_DIMENSION
                or height > settings.MAX_IMAGE_DIMENSION
                or (width * height) > settings.MAX_IMAGE_PIXELS
            ):
                raise AppError(
                    f"Image dimensions ({width}x{height}) exceed maximum allowed resolution.",
                    code="IMAGE_DIMENSIONS_TOO_LARGE",
                    status_code=400,
                )

            # Re-encode sanitized pixels upright (strips trailing polyglot payloads & normalizes orientation)
            canonical_mime, canonical_ext = _PIL_FORMAT_TO_MIME[magic_format]
            out_buf = io.BytesIO()
            if magic_format == "JPEG":
                rgb_img = normalized.convert("RGB") if normalized.mode != "RGB" else normalized
                rgb_img.save(out_buf, format="JPEG", quality=94, optimize=True)
                working_img = rgb_img
            elif magic_format == "PNG":
                safe_png = (
                    normalized
                    if normalized.mode in ("RGB", "RGBA", "L", "LA")
                    else normalized.convert("RGBA")
                )
                safe_png.save(out_buf, format="PNG", optimize=True)
                working_img = safe_png
            else:
                safe_webp = (
                    normalized
                    if normalized.mode in ("RGB", "RGBA")
                    else normalized.convert("RGBA")
                )
                safe_webp.save(out_buf, format="WEBP", quality=92)
                working_img = safe_webp

            normalized_bytes = out_buf.getvalue()

            # Generate 480x480 WebP thumbnail
            thumb_img = working_img.copy()
            thumb_img.thumbnail((480, 480), Image.Resampling.LANCZOS)
            thumb_buf = io.BytesIO()
            thumb_img.save(thumb_buf, format="WEBP", quality=82)
            thumbnail_bytes = thumb_buf.getvalue()

            # Keep detached RGB copy for analysis
            analysis_copy = working_img.convert("RGB")

            return ValidatedImageUpload(
                sanitized_filename=sanitized_name,
                canonical_ext=canonical_ext,
                mime_type=canonical_mime,
                pil_format=magic_format,
                raw_checksum_sha256=raw_checksum,
                normalized_bytes=normalized_bytes,
                thumbnail_bytes=thumbnail_bytes,
                width=width,
                height=height,
                orientation_normalized=(original_orientation != 1),
                exif_metadata=exif_metadata,
                camera_metadata=camera_metadata,
                captured_at=captured_at,
                normalized_image=analysis_copy,
            )
    except AppError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise AppError(
            f"Unable to decode '{sanitized_name}': {exc}",
            code="IMAGE_DECODE_FAILED",
            status_code=400,
        ) from exc


def build_asset_storage_keys(
    *,
    project_id: UUID,
    asset_id: UUID,
    canonical_ext: str,
) -> tuple[str, str]:
    base = f"projects/{project_id}/assets/{asset_id}"
    return f"{base}/original.{canonical_ext}", f"{base}/thumb.webp"
