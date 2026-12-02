"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Box, Loader2 } from "lucide-react";
import * as THREE from "three";

import {
  computeThumbnailCameraFraming,
  type ThumbnailFraming,
} from "@/components/viewport/camera-framing-math";
import {
  disposeObject3DResources,
  loadGlbModel,
} from "@/components/viewport/spatial-data";

export { computeThumbnailCameraFraming, type ThumbnailFraming };

const THUMBNAIL_SIZE = 240;
const THUMBNAIL_FOV_DEG = 34;
const CACHE_STORAGE_PREFIX = "stark_3d_thumb_v2_";
const MAX_MEMORY_CACHE = 160;
const MAX_STORAGE_CACHE = 80;

const memoryThumbnailCache = new Map<string, string>();
const inFlightThumbnailCache = new Map<string, Promise<string>>();

let sharedRenderer: THREE.WebGLRenderer | null = null;
let sharedScene: THREE.Scene | null = null;
let sharedCamera: THREE.PerspectiveCamera | null = null;
let sharedRenderQueue: Promise<unknown> = Promise.resolve();
let webglUnavailable = false;

function getOrCreateOffscreenRig(): {
  renderer: THREE.WebGLRenderer;
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
} | null {
  if (typeof window === "undefined" || webglUnavailable) return null;
  if (sharedRenderer && sharedScene && sharedCamera) {
    return { renderer: sharedRenderer, scene: sharedScene, camera: sharedCamera };
  }
  try {
    const canvas = document.createElement("canvas");
    canvas.width = THUMBNAIL_SIZE;
    canvas.height = THUMBNAIL_SIZE;
    const renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true,
      powerPreference: "low-power",
    });
    renderer.setSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE, false);
    renderer.setPixelRatio(1);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.12;
    renderer.setClearColor(0x000000, 0);

    const scene = new THREE.Scene();
    const hemi = new THREE.HemisphereLight(0xf8fafc, 0x334155, 1.35);
    const ambient = new THREE.AmbientLight(0xe2e8f0, 0.45);
    const key = new THREE.DirectionalLight(0xffffff, 2.05);
    key.position.set(4.5, 6.5, 5.2);
    const fill = new THREE.DirectionalLight(0xbae6fd, 0.95);
    fill.position.set(-4.2, 2.6, -3.4);
    const rim = new THREE.DirectionalLight(0xf8fafc, 0.72);
    rim.position.set(0.4, -2.5, -4.5);
    scene.add(hemi, ambient, key, fill, rim);

    const camera = new THREE.PerspectiveCamera(THUMBNAIL_FOV_DEG, 1, 0.05, 250);

    sharedRenderer = renderer;
    sharedScene = scene;
    sharedCamera = camera;
    return { renderer, scene, camera };
  } catch {
    webglUnavailable = true;
    return null;
  }
}

function readStoredThumbnail(cacheKey: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(`${CACHE_STORAGE_PREFIX}${cacheKey}`);
  } catch {
    return null;
  }
}

function writeStoredThumbnail(cacheKey: string, dataUrl: string): void {
  if (typeof window === "undefined") return;
  try {
    const keys: string[] = [];
    for (let i = 0; i < window.sessionStorage.length; i += 1) {
      const k = window.sessionStorage.key(i);
      if (k && k.startsWith(CACHE_STORAGE_PREFIX)) {
        keys.push(k);
      }
    }
    if (keys.length >= MAX_STORAGE_CACHE) {
      for (const oldKey of keys.slice(0, keys.length - MAX_STORAGE_CACHE + 1)) {
        window.sessionStorage.removeItem(oldKey);
      }
    }
    window.sessionStorage.setItem(`${CACHE_STORAGE_PREFIX}${cacheKey}`, dataUrl);
  } catch {
    // Ignore storage quota or private-mode restrictions cleanly.
  }
}

function putMemoryCache(cacheKey: string, dataUrl: string): void {
  if (memoryThumbnailCache.size >= MAX_MEMORY_CACHE) {
    const oldest = memoryThumbnailCache.keys().next().value;
    if (oldest) memoryThumbnailCache.delete(oldest);
  }
  memoryThumbnailCache.set(cacheKey, dataUrl);
}

async function renderGlbThumbnailDataUrl(
  cacheKey: string,
  modelUrl: string
): Promise<string> {
  const cachedMem = memoryThumbnailCache.get(cacheKey);
  if (cachedMem) return cachedMem;

  const cachedStore = readStoredThumbnail(cacheKey);
  if (cachedStore) {
    putMemoryCache(cacheKey, cachedStore);
    return cachedStore;
  }

  const existingPromise = inFlightThumbnailCache.get(cacheKey);
  if (existingPromise) return existingPromise;

  const task = (async () => {
    const glbGroup = await loadGlbModel(modelUrl);
    return await new Promise<string>((resolve, reject) => {
      sharedRenderQueue = sharedRenderQueue.then(() => {
        try {
          const rig = getOrCreateOffscreenRig();
          if (!rig) {
            disposeObject3DResources(glbGroup);
            reject(new Error("WebGL offscreen renderer unavailable"));
            return;
          }

          const pivotGroup = new THREE.Group();
          glbGroup.updateMatrixWorld(true);
          const box = new THREE.Box3().setFromObject(glbGroup);
          if (box.isEmpty()) {
            pivotGroup.add(glbGroup);
          } else {
            const center = new THREE.Vector3();
            box.getCenter(center);
            glbGroup.position.sub(center);
            glbGroup.updateMatrixWorld(true);
            pivotGroup.add(glbGroup);
          }

          const centeredBox = new THREE.Box3().setFromObject(pivotGroup);
          const size = new THREE.Vector3(1, 1, 1);
          if (!centeredBox.isEmpty()) {
            centeredBox.getSize(size);
          }

          const framing = computeThumbnailCameraFraming(size, THUMBNAIL_FOV_DEG);
          rig.camera.position.copy(framing.cameraPosition);
          rig.camera.near = framing.near;
          rig.camera.far = framing.far;
          rig.camera.lookAt(framing.lookAt);
          rig.camera.updateProjectionMatrix();

          rig.scene.add(pivotGroup);
          rig.renderer.render(rig.scene, rig.camera);
          const dataUrl = rig.renderer.domElement.toDataURL("image/png");
          rig.scene.remove(pivotGroup);
          disposeObject3DResources(pivotGroup);

          if (!dataUrl || dataUrl.length < 64) {
            reject(new Error("Empty thumbnail output"));
            return;
          }
          putMemoryCache(cacheKey, dataUrl);
          writeStoredThumbnail(cacheKey, dataUrl);
          resolve(dataUrl);
        } catch (err) {
          disposeObject3DResources(glbGroup);
          reject(err instanceof Error ? err : new Error("Thumbnail render failed"));
        }
      });
    });
  })().finally(() => {
    inFlightThumbnailCache.delete(cacheKey);
  });

  inFlightThumbnailCache.set(cacheKey, task);
  return task;
}

export interface ModelThumbnail3DProps {
  assetId: string;
  name: string;
  modelUrl: string | null;
  fallbackThumbnailUrl?: string | null;
  version?: number;
  categoryLabel?: string | null;
  className?: string;
}

export function ModelThumbnail3D({
  assetId,
  name,
  modelUrl,
  fallbackThumbnailUrl,
  version = 1,
  categoryLabel,
  className = "",
}: ModelThumbnail3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cacheKey = useMemo(
    () => `${assetId}:v${version}:${modelUrl ?? "none"}`,
    [assetId, version, modelUrl]
  );

  const initialCached = memoryThumbnailCache.get(cacheKey) ?? null;
  const [dataUrl, setDataUrl] = useState<string | null>(initialCached);
  const [inView, setInView] = useState<boolean>(Boolean(initialCached));
  const [status, setStatus] = useState<"idle" | "loading" | "ready" | "fallback">(
    initialCached ? "ready" : "idle"
  );
  const [svgFailed, setSvgFailed] = useState(false);

  useEffect(() => {
    const cached = memoryThumbnailCache.get(cacheKey);
    if (cached) {
      setDataUrl(cached);
      setStatus("ready");
      setInView(true);
      return;
    }
    setDataUrl(null);
    setStatus("idle");
    setSvgFailed(false);
  }, [cacheKey]);

  useEffect(() => {
    if (inView) return;
    const node = containerRef.current;
    if (!node) return;
    if (typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setInView(true);
          observer.disconnect();
        }
      },
      { rootMargin: "160px" }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [inView]);

  useEffect(() => {
    if (!inView || dataUrl) return;
    if (!modelUrl) {
      setStatus("fallback");
      return;
    }
    let cancelled = false;
    setStatus("loading");
    void renderGlbThumbnailDataUrl(cacheKey, modelUrl)
      .then((rendered) => {
        if (cancelled) return;
        setDataUrl(rendered);
        setStatus("ready");
      })
      .catch(() => {
        if (cancelled) return;
        setStatus("fallback");
      });
    return () => {
      cancelled = true;
    };
  }, [inView, modelUrl, cacheKey, dataUrl]);

  return (
    <div
      ref={containerRef}
      data-testid={`model-thumb-${assetId}`}
      data-thumb-status={status}
      className={`relative flex h-full w-full items-center justify-center overflow-hidden bg-[radial-gradient(circle_at_50%_32%,#1e293b_0%,#0b1220_78%,#070c16_100%)] ${className}`}
    >
      {/* Subtle orthographic grid accent under rendered asset */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 opacity-20"
        style={{
          backgroundImage:
            "radial-gradient(rgba(148,163,184,0.35) 1px, transparent 1px)",
          backgroundSize: "12px 12px",
        }}
      />

      {status === "ready" && dataUrl ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={dataUrl}
          alt={name}
          className="relative z-10 h-full w-full object-contain p-1.5 drop-shadow-[0_6px_12px_rgba(2,6,23,0.7)] transition-transform duration-150 group-hover:scale-[1.06]"
        />
      ) : status === "fallback" && fallbackThumbnailUrl && !svgFailed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={fallbackThumbnailUrl}
          alt={name}
          onError={() => setSvgFailed(true)}
          className="relative z-10 h-full w-full object-contain p-1.5 opacity-90 transition-transform duration-150 group-hover:scale-105"
        />
      ) : status === "loading" || status === "idle" ? (
        <div className="relative z-10 flex flex-col items-center justify-center gap-1.5 px-2 text-center">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-stark-border/80 bg-stark-surface/70 text-stark-accent shadow-inner">
            <Loader2 className="h-4 w-4 animate-spin opacity-80" />
          </div>
          <span className="line-clamp-1 text-[10px] font-medium text-stark-text-muted">
            Rendering 3D…
          </span>
        </div>
      ) : (
        <div className="relative z-10 flex flex-col items-center justify-center gap-1 px-2 text-center">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-stark-border bg-stark-surface/80 text-stark-text-secondary">
            <Box className="h-5 w-5" />
          </div>
          <span className="line-clamp-1 text-[10px] font-medium text-stark-text-muted">
            {categoryLabel || "3D Model"}
          </span>
        </div>
      )}
    </div>
  );
}
