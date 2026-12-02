"use client";

import { useEffect, useMemo } from "react";
import type { CameraPoseRecord } from "@stark/shared-types";
import * as THREE from "three";

interface CameraFrustumsProps {
  poses: CameraPoseRecord[];
  visible: boolean;
  frustumScale?: number;
}

export function CameraFrustums({
  poses,
  visible,
  frustumScale = 0.22,
}: CameraFrustumsProps) {
  const geometry = useMemo(() => {
    const positions: number[] = [];
    const registered = poses.filter((p) => p.registered);
    const colmapToStark = new THREE.Matrix4().makeScale(1, -1, -1);

    for (const cam of registered) {
      const [qx, qy, qz, qw] = cam.rotationQuaternionXYZW;
      // COLMAP stores world-to-camera rotation; camera-to-world is conjugate
      const qW2C = new THREE.Quaternion(qx, qy, qz, qw);
      const qC2W = qW2C.clone().invert();
      const rotColmap = new THREE.Matrix4().makeRotationFromQuaternion(qC2W);
      const rotStark = new THREE.Matrix4()
        .multiplyMatrices(colmapToStark, rotColmap)
        .multiply(colmapToStark);

      const center = new THREE.Vector3(
        cam.cameraCenter[0],
        cam.cameraCenter[1],
        cam.cameraCenter[2]
      );

      const w = frustumScale * 0.65;
      const h = frustumScale * 0.48;
      const d = frustumScale;

      // Local frustum corners looking down +Z in COLMAP camera frame (mapped via rotStark)
      const corners = [
        new THREE.Vector3(-w, -h, d),
        new THREE.Vector3(w, -h, d),
        new THREE.Vector3(w, h, d),
        new THREE.Vector3(-w, h, d),
      ].map((c) => c.applyMatrix4(rotStark).add(center));

      // Pyramid rays from optical center to 4 image plane corners
      for (const corner of corners) {
        positions.push(center.x, center.y, center.z, corner.x, corner.y, corner.z);
      }
      // Image plane rectangle edges
      for (let i = 0; i < 4; i += 1) {
        const a = corners[i];
        const b = corners[(i + 1) % 4];
        positions.push(a.x, a.y, a.z, b.x, b.y, b.z);
      }
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(positions, 3)
    );
    return geo;
  }, [poses, frustumScale]);

  useEffect(() => {
    return () => {
      geometry.dispose();
    };
  }, [geometry]);

  if (!visible || poses.length === 0) return null;

  return (
    <lineSegments geometry={geometry}>
      <lineBasicMaterial color="#f59e0b" />
    </lineSegments>
  );
}
