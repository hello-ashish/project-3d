import * as THREE from "three";

import { getMaterialMapUrl, resolveApiUrl } from "@/lib/api";

export type PbrMapKind = "albedo" | "normal" | "roughness" | "ao";

export interface UvMappingConfig {
  uvScale?: number[];
  uvRepeat?: number[];
  uvOffset?: number[];
  uvRotationDeg?: number;
  wrapMode?: string;
}

const MAX_CACHED_BASE_TEXTURES = 80;
const baseTextureCache = new Map<string, Promise<THREE.Texture | null>>();

function loadAuthenticatedTexture(
  materialId: string | null | undefined,
  mapType: PbrMapKind,
  customUrl?: string | null
): Promise<THREE.Texture | null> {
  const resolvedCustomUrl = customUrl ? resolveApiUrl(customUrl) : null;
  if (!resolvedCustomUrl && !materialId) {
    return Promise.resolve(null);
  }
  const key = resolvedCustomUrl
    ? `custom:${resolvedCustomUrl}:${mapType}`
    : `${materialId}:${mapType}`;
  const existing = baseTextureCache.get(key);
  if (existing) {
    // Refresh LRU order
    baseTextureCache.delete(key);
    baseTextureCache.set(key, existing);
    return existing;
  }

  if (baseTextureCache.size >= MAX_CACHED_BASE_TEXTURES) {
    const oldestKey = baseTextureCache.keys().next().value;
    if (oldestKey) {
      const oldestPromise = baseTextureCache.get(oldestKey);
      baseTextureCache.delete(oldestKey);
      void oldestPromise?.then((tex) => tex?.dispose());
    }
  }

  const url = resolvedCustomUrl ?? getMaterialMapUrl(materialId!, mapType);
  const promise = (async () => {
    try {
      const resp = await fetch(url, { credentials: "include" });
      if (!resp.ok) return null;
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      try {
        const image = await new Promise<HTMLImageElement>((resolve, reject) => {
          const img = new Image();
          img.onload = () => resolve(img);
          img.onerror = (err) => reject(err);
          img.src = objUrl;
        });
        const tex = new THREE.Texture(image);
        tex.colorSpace =
          mapType === "albedo" ? THREE.SRGBColorSpace : THREE.NoColorSpace;
        tex.wrapS = THREE.RepeatWrapping;
        tex.wrapT = THREE.RepeatWrapping;
        tex.anisotropy = 4;
        tex.needsUpdate = true;
        return tex;
      } finally {
        URL.revokeObjectURL(objUrl);
      }
    } catch {
      return null;
    }
  })();

  baseTextureCache.set(key, promise);
  return promise;
}

function resolveThreeWrapping(mode?: string): THREE.Wrapping {
  if (mode === "clamp") return THREE.ClampToEdgeWrapping;
  if (mode === "mirrored") return THREE.MirroredRepeatWrapping;
  return THREE.RepeatWrapping;
}

export async function createConfiguredMaterialTexture(
  materialId: string | null | undefined,
  mapType: PbrMapKind,
  uv: UvMappingConfig,
  customUrl?: string | null
): Promise<THREE.Texture | null> {
  const base = await loadAuthenticatedTexture(materialId, mapType, customUrl);
  if (!base || !base.image) return null;

  const cloned = new THREE.Texture(base.image);
  cloned.colorSpace = base.colorSpace;
  const wrap = resolveThreeWrapping(uv.wrapMode);
  cloned.wrapS = wrap;
  cloned.wrapT = wrap;

  const sx = Array.isArray(uv.uvScale) && uv.uvScale.length >= 1 ? Number(uv.uvScale[0]) : 1;
  const sy = Array.isArray(uv.uvScale) && uv.uvScale.length >= 2 ? Number(uv.uvScale[1]) : sx;
  const rx = Array.isArray(uv.uvRepeat) && uv.uvRepeat.length >= 1 ? Number(uv.uvRepeat[0]) : 1;
  const ry = Array.isArray(uv.uvRepeat) && uv.uvRepeat.length >= 2 ? Number(uv.uvRepeat[1]) : rx;
  cloned.repeat.set(
    Math.max(0.05, (Number.isFinite(sx) ? sx : 1) * (Number.isFinite(rx) ? rx : 1)),
    Math.max(0.05, (Number.isFinite(sy) ? sy : 1) * (Number.isFinite(ry) ? ry : 1))
  );

  const ox = Array.isArray(uv.uvOffset) && uv.uvOffset.length >= 1 ? Number(uv.uvOffset[0]) : 0;
  const oy = Array.isArray(uv.uvOffset) && uv.uvOffset.length >= 2 ? Number(uv.uvOffset[1]) : 0;
  cloned.offset.set(Number.isFinite(ox) ? ox : 0, Number.isFinite(oy) ? oy : 0);

  const deg = Number(uv.uvRotationDeg ?? 0);
  cloned.center.set(0.5, 0.5);
  cloned.rotation = Number.isFinite(deg) ? (deg * Math.PI) / 180 : 0;
  cloned.anisotropy = 4;
  cloned.needsUpdate = true;
  return cloned;
}
