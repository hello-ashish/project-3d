from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess

from stark_shared_types import HardwareCapabilities

from .ai_depth_engine import is_ai_depth_available
from .vggt_engine import is_vggt_available


def detect_hardware_capabilities() -> HardwareCapabilities:
    """Inspect host/container CPU, CUDA GPU, COLMAP binary, and Open3D availability."""
    cpu_cores = os.cpu_count() or 1
    notes: list[str] = [f"Detected {cpu_cores} logical CPU core(s)."]

    # Check NVIDIA CUDA availability
    cuda_available = False
    gpu_name: str | None = None
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            proc = subprocess.run(
                [nvidia_smi, "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                cuda_available = True
                gpu_name = proc.stdout.strip().splitlines()[0].strip()
                notes.append(f"CUDA GPU detected: {gpu_name}.")
        except Exception:
            pass

    if not cuda_available:
        notes.append("No NVIDIA CUDA GPU detected; running in CPU-compatible mode.")

    # Check COLMAP CLI
    colmap_path = shutil.which("colmap")
    colmap_available = colmap_path is not None
    colmap_version: str | None = None
    colmap_has_cuda = False

    if colmap_available and colmap_path:
        try:
            proc = subprocess.run(
                [colmap_path, "--help"],
                capture_output=True,
                text=True,
                timeout=5,
                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            )
            banner = f"{proc.stdout}\n{proc.stderr}"
            match = re.search(r"COLMAP\s+([0-9]+\.[0-9]+(?:\.[0-9]+)?)", banner)
            if match:
                colmap_version = match.group(1)
            colmap_has_cuda = "without CUDA" not in banner and cuda_available
            if "without CUDA" in banner:
                notes.append(
                    f"Installed COLMAP {colmap_version or ''} was built without CUDA; "
                    "sparse SfM, camera poses, and undistortion run on CPU while CUDA dense stereo is unavailable."
                )
        except Exception as exc:
            notes.append(f"COLMAP inspection warning: {exc}")
    else:
        notes.append("COLMAP executable was not found in PATH.")

    # Check Open3D
    open3d_available = False
    open3d_version: str | None = None
    try:
        import open3d as o3d

        open3d_available = True
        open3d_version = getattr(o3d, "__version__", None)
        notes.append(f"Open3D {open3d_version or ''} available for geometry post-processing.")
    except Exception as exc:
        notes.append(f"Open3D unavailable: {exc}")

    vggt_available, vggt_model_id = is_vggt_available()
    ai_depth_available, ai_depth_model = is_ai_depth_available()

    ai_vision_available = False
    ai_vision_model: str | None = None
    try:
        from app.services.ai_vision import resolve_vision_runtime

        prov, mod = resolve_vision_runtime()
        ai_vision_available = prov != "none" and mod is not None
        ai_vision_model = f"{prov}:{mod}" if ai_vision_available else None
    except Exception:
        pass

    sam2_installed = importlib.util.find_spec("sam2") is not None or bool(os.getenv("SAM2_ENDPOINT", "").strip())
    seg_backend = "sam2" if sam2_installed else "geometric_multiview_region"

    if ai_vision_available:
        notes.append(f"AI Vision pre-analysis ready ({ai_vision_model}).")
    if ai_depth_available:
        notes.append(f"Neural AI 3D reconstruction endpoint ready ({ai_depth_model}).")
    if vggt_available:
        notes.append(f"VGGT AI reconstruction runtime available ({vggt_model_id}).")
    else:
        notes.append("VGGT weights/endpoint not configured (optional AI reconstruction alternative to COLMAP).")

    supports_dense_stereo = colmap_available and colmap_has_cuda and cuda_available
    recommended_profile = "high_quality_cuda" if supports_dense_stereo else "balanced_cpu"

    return HardwareCapabilities(
        cpuCores=cpu_cores,
        cudaAvailable=cuda_available,
        gpuName=gpu_name,
        colmapAvailable=colmap_available,
        colmapVersion=colmap_version,
        open3dAvailable=open3d_available,
        open3dVersion=open3d_version,
        vggtAvailable=vggt_available,
        vggtModelId=vggt_model_id,
        aiVisionAvailable=ai_vision_available,
        aiVisionModel=ai_vision_model,
        aiDepthAvailable=ai_depth_available,
        aiDepthModel=ai_depth_model,
        sam2Available=sam2_installed,
        segmentationBackend=seg_backend,
        supportsDenseStereo=supports_dense_stereo,
        recommendedProfile=recommended_profile,
        hardwareNotes=notes,
    )
