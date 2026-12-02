from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import numpy as np
from stark_shared_types import CameraPoseRecord


@dataclass(frozen=True)
class ColmapCameraModel:
    camera_id: int
    model: str
    width: int
    height: int
    params: list[float]

    @property
    def focal_length_px(self) -> float | None:
        if not self.params:
            return None
        return round(float(self.params[0]), 2)


def _quat_wxyz_to_rot_matrix(qw: float, qx: float, qy: float, qz: float) -> np.ndarray:
    """Convert COLMAP (qw, qx, qy, qz) world-to-camera quaternion to 3x3 rotation matrix."""
    n = np.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
    if n == 0:
        return np.eye(3, dtype=np.float64)
    qw, qx, qy, qz = qw / n, qx / n, qy / n, qz / n
    return np.array(
        [
            [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
            [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
            [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
        ],
        dtype=np.float64,
    )


def parse_colmap_txt_model(
    *,
    txt_dir: Path,
    filename_to_asset: dict[str, tuple[UUID, str]],
) -> tuple[list[CameraPoseRecord], int]:
    """Parse COLMAP cameras.txt, images.txt, and points3D.txt into CameraPoseRecord list + sparse point count."""
    cameras: dict[int, ColmapCameraModel] = {}
    cameras_file = txt_dir / "cameras.txt"
    if cameras_file.is_file():
        for raw_line in cameras_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 5:
                continue
            cam_id = int(parts[0])
            cameras[cam_id] = ColmapCameraModel(
                camera_id=cam_id,
                model=parts[1],
                width=int(parts[2]),
                height=int(parts[3]),
                params=[float(p) for p in parts[4:]],
            )

    poses: list[CameraPoseRecord] = []
    registered_names: set[str] = set()
    images_file = txt_dir / "images.txt"
    if images_file.is_file():
        lines = [
            ln.strip()
            for ln in images_file.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        # COLMAP images.txt stores two lines per registered image (pose line + 2D keypoints line)
        for idx in range(0, len(lines), 2):
            parts = lines[idx].split(maxsplit=9)
            if len(parts) < 10:
                continue
            image_id = int(parts[0])
            qw, qx, qy, qz = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
            tx, ty, tz = float(parts[5]), float(parts[6]), float(parts[7])
            cam_id = int(parts[8])
            image_name = parts[9]
            registered_names.add(image_name)

            R = _quat_wxyz_to_rot_matrix(qw, qx, qy, qz)
            t = np.array([tx, ty, tz], dtype=np.float64)
            # Camera center in COLMAP world space: C = -R^T t
            center_colmap = -R.T @ t
            # Convert COLMAP (+Y down, +Z forward) to STARK canonical (+Y up, -Z forward): (x, -y, -z)
            center_stark = [
                round(float(center_colmap[0]), 5),
                round(float(-center_colmap[1]), 5),
                round(float(-center_colmap[2]), 5),
            ]

            cam = cameras.get(cam_id)
            asset_info = filename_to_asset.get(image_name)
            poses.append(
                CameraPoseRecord(
                    imageId=image_id,
                    assetId=asset_info[0] if asset_info else None,
                    filename=asset_info[1] if asset_info else image_name,
                    cameraId=cam_id,
                    cameraModel=cam.model if cam else "UNKNOWN",
                    width=cam.width if cam else 0,
                    height=cam.height if cam else 0,
                    focalLengthPx=cam.focal_length_px if cam else None,
                    rotationQuaternionXYZW=[round(qx, 6), round(qy, 6), round(qz, 6), round(qw, 6)],
                    translation=[round(tx, 5), round(ty, 5), round(tz, 5)],
                    cameraCenter=center_stark,
                    registered=True,
                )
            )

    # Include unregistered input images honestly in camera pose records
    next_unreg_id = -1
    for workspace_name, (asset_id, orig_filename) in filename_to_asset.items():
        if workspace_name not in registered_names:
            poses.append(
                CameraPoseRecord(
                    imageId=next_unreg_id,
                    assetId=asset_id,
                    filename=orig_filename,
                    cameraId=0,
                    cameraModel="UNREGISTERED",
                    width=0,
                    height=0,
                    focalLengthPx=None,
                    rotationQuaternionXYZW=[0.0, 0.0, 0.0, 1.0],
                    translation=[0.0, 0.0, 0.0],
                    cameraCenter=[0.0, 0.0, 0.0],
                    registered=False,
                )
            )
            next_unreg_id -= 1

    sparse_points = 0
    points_file = txt_dir / "points3D.txt"
    if points_file.is_file():
        for raw_line in points_file.read_text(encoding="utf-8").splitlines():
            s = raw_line.strip()
            if s and not s.startswith("#"):
                sparse_points += 1

    return poses, sparse_points
