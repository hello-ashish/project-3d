"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, Box, Loader2 } from "lucide-react";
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
const CACHE_STORAGE_PREFIX = "stark_3d_thumb_v3_";
const MAX_MEMORY_CACHE = 160;
const MAX_STORAGE_CACHE = 80;

export function buildThumbnailCacheKey(
  assetId: string,
  version: number | string = 1,
  modelUrl: string | null = null
): string {
  return `${assetId}:v${version}:${modelUrl ?? "none"}`;
}

const memoryThumbnailCache = new Map<string, string>();
const inFlightThumbnailCache = new Map<string, Promise<string>>();

let sharedRenderer: THREE.WebGLRenderer | null = null;
let sharedScene: THREE.Scene | null = null;
let sharedCamera: THREE.PerspectiveCamera | null = null;
let sharedKeyLight: THREE.DirectionalLight | null = null;
let sharedShadowFloor: THREE.Mesh | null = null;
let sharedRenderQueue: Promise<unknown> = Promise.resolve();
let webglUnavailable = false;

function resetOffscreenRig(): void {
  sharedRenderer = null;
  sharedScene = null;
  sharedCamera = null;
  sharedKeyLight = null;
  sharedShadowFloor = null;
}

function getOrCreateOffscreenRig(): {
  renderer: THREE.WebGLRenderer;
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  keyLight: THREE.DirectionalLight;
  shadowFloor: THREE.Mesh;
} | null {
  if (typeof window === "undefined" || webglUnavailable) return null;
  if (
    sharedRenderer &&
    sharedScene &&
    sharedCamera &&
    sharedKeyLight &&
    sharedShadowFloor
  ) {
    return {
      renderer: sharedRenderer,
      scene: sharedScene,
      camera: sharedCamera,
      keyLight: sharedKeyLight,
      shadowFloor: sharedShadowFloor,
    };
  }
  try {
    const canvas = document.createElement("canvas");
    canvas.width = THUMBNAIL_SIZE;
    canvas.height = THUMBNAIL_SIZE;
    canvas.addEventListener(
      "webglcontextlost",
      (ev) => {
        ev.preventDefault();
        resetOffscreenRig();
      },
      false
    );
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
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.setClearColor(0x000000, 0);

    const scene = new THREE.Scene();
    const hemi = new THREE.HemisphereLight(0xf8fafc, 0x334155, 1.32);
    const ambient = new THREE.AmbientLight(0xe2e8f0, 0.42);
    const key = new THREE.DirectionalLight(0xffffff, 2.05);
    key.position.set(4.5, 6.5, 5.2);
    key.castShadow = true;
    key.shadow.mapSize.set(512, 512);
    key.shadow.bias = -0.0005;
    key.shadow.normalBias = 0.02;
    const fill = new THREE.DirectionalLight(0xbae6fd, 0.92);
    fill.position.set(-4.2, 2.6, -3.4);
    const rim = new THREE.DirectionalLight(0xf8fafc, 0.72);
    rim.position.set(0.4, -2.5, -4.5);

    const floorGeo = new THREE.PlaneGeometry(40, 40);
    const floorMat = new THREE.ShadowMaterial({ opacity: 0.28 });
    const shadowFloor = new THREE.Mesh(floorGeo, floorMat);
    shadowFloor.rotation.x = -Math.PI * 0.5;
    shadowFloor.receiveShadow = true;

    scene.add(hemi, ambient, key, fill, rim, shadowFloor);

    const camera = new THREE.PerspectiveCamera(THUMBNAIL_FOV_DEG, 1, 0.05, 250);

    sharedRenderer = renderer;
    sharedScene = scene;
    sharedCamera = camera;
    sharedKeyLight = key;
    sharedShadowFloor = shadowFloor;
    return { renderer, scene, camera, keyLight: key, shadowFloor };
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
          glbGroup.traverse((child) => {
            if ((child as THREE.Mesh).isMesh) {
              child.castShadow = true;
              child.receiveShadow = true;
            }
          });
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

          const maxExtent = Math.max(size.x, size.y, size.z, 0.5);
          rig.shadowFloor.position.y =
            (centeredBox.isEmpty() ? -0.5 : centeredBox.min.y) - 0.002;
          const shadowCam = rig.keyLight.shadow.camera;
          const halfSpan = maxExtent * 1.15;
          shadowCam.left = -halfSpan;
          shadowCam.right = halfSpan;
          shadowCam.top = halfSpan;
          shadowCam.bottom = -halfSpan;
          shadowCam.near = 0.2;
          shadowCam.far = maxExtent * 12;
          shadowCam.updateProjectionMatrix();
          rig.keyLight.position.set(
            maxExtent * 2.2,
            maxExtent * 3.1,
            maxExtent * 2.4
          );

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
    () => buildThumbnailCacheKey(assetId, version, modelUrl),
    [assetId, version, modelUrl]
  );

  const initialCached = memoryThumbnailCache.get(cacheKey) ?? null;
  const [dataUrl, setDataUrl] = useState<string | null>(initialCached);
  const [inView, setInView] = useState<boolean>(Boolean(initialCached));
  const [status, setStatus] = useState<
    "idle" | "loading" | "ready" | "fallback" | "error"
  >(initialCached ? "ready" : "idle");
  const [errorDetail, setErrorDetail] = useState<string | null>(null);
  const [svgFailed, setSvgFailed] = useState(false);
  const [retrySeq, setRetrySeq] = useState(0);

  useEffect(() => {
    const cached = memoryThumbnailCache.get(cacheKey);
    if (cached) {
      setDataUrl(cached);
      setStatus("ready");
      setErrorDetail(null);
      setInView(true);
      return;
    }
    setDataUrl(null);
    setStatus("idle");
    setErrorDetail(null);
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
    let scrollRoot: Element | null = null;
    let cur = node.parentElement;
    while (cur && cur !== document.body) {
      const ovY = window.getComputedStyle(cur).overflowY;
      if (ovY === "auto" || ovY === "scroll") {
        scrollRoot = cur;
        break;
      }
      cur = cur.parentElement;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setInView(true);
          observer.disconnect();
        }
      },
      { root: scrollRoot, rootMargin: "600px" }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [inView]);

  useEffect(() => {
    if (!inView || dataUrl) return;
    if (!modelUrl) {
      if (fallbackThumbnailUrl) {
        setStatus("fallback");
        setErrorDetail("Model geometry URL missing; showing fallback.");
      } else {
        setStatus("error");
        setErrorDetail("3D model URL unavailable.");
      }
      return;
    }
    let cancelled = false;
    setStatus("loading");
    setErrorDetail(null);
    void renderGlbThumbnailDataUrl(cacheKey, modelUrl)
      .then((rendered) => {
        if (cancelled) return;
        setDataUrl(rendered);
        setStatus("ready");
        setErrorDetail(null);
      })
      .catch((err) => {
        if (cancelled) return;
        const msg =
          err instanceof Error ? err.message : "Failed to load 3D model preview";
        setErrorDetail(msg);
        setStatus(fallbackThumbnailUrl ? "fallback" : "error");
      });
    return () => {
      cancelled = true;
    };
  }, [inView, modelUrl, cacheKey, dataUrl, fallbackThumbnailUrl, retrySeq]);

  const effectiveStatus =
    status === "fallback" && (!fallbackThumbnailUrl || svgFailed)
      ? "error"
      : status;

  return (
    <div
      ref={containerRef}
      data-testid={`model-thumb-${assetId}`}
      data-thumb-status={effectiveStatus}
      data-thumb-error={errorDetail ?? undefined}
      title={errorDetail ? `Preview error: ${errorDetail}` : name}
      className={`relative flex h-full w-full items-center justify-center overflow-hidden bg-[radial-gradient(circle_at_50%_32%,#233146_0%,#0e1726_76%,#080e1a_100%)] ${className}`}
    >
      {/* Subtle orthographic studio dot floor under rendered asset */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 opacity-20"
        style={{
          backgroundImage:
            "radial-gradient(rgba(148,163,184,0.35) 1px, transparent 1px)",
          backgroundSize: "12px 12px",
        }}
      />

      {effectiveStatus === "ready" && dataUrl ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={dataUrl}
          alt={name}
          className="relative z-10 h-full w-full object-contain p-1.5 drop-shadow-[0_6px_12px_rgba(2,6,23,0.7)] transition-transform duration-150 group-hover:scale-[1.06]"
        />
      ) : effectiveStatus === "fallback" && fallbackThumbnailUrl && !svgFailed ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={fallbackThumbnailUrl}
            alt={name}
            onError={() => {
              setSvgFailed(true);
              setErrorDetail((prev) => prev || "Fallback thumbnail failed to load.");
            }}
            className="relative z-10 h-full w-full object-contain p-1.5 opacity-90 transition-transform duration-150 group-hover:scale-105"
          />
          {errorDetail && (
            <span
              className="pointer-events-none absolute bottom-1 right-1 z-20 inline-flex items-center gap-0.5 rounded bg-amber-950/85 px-1 py-0.5 text-[9px] text-amber-300"
              title={errorDetail}
            >
              <AlertCircle className="h-2.5 w-2.5" />
              <span>2D</span>
            </span>
          )}
        </>
      ) : effectiveStatus === "loading" || effectiveStatus === "idle" ? (
        <div className="relative z-10 flex w-full flex-col items-center justify-center gap-1.5 px-2 text-center">
          <div className="h-12 w-12 animate-pulse rounded-xl border border-stark-border/60 bg-stark-surface/65 p-3 text-stark-accent">
            <Loader2 className="h-full w-full animate-spin opacity-80" />
          </div>
          <span className="line-clamp-1 text-[10px] font-medium text-stark-muted">
            Rendering 3D…
          </span>
        </div>
      ) : (
        <div className="relative z-10 flex flex-col items-center justify-center gap-1 px-2 text-center">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-rose-500/40 bg-rose-950/50 text-rose-300">
            {errorDetail ? (
              <AlertCircle className="h-4 w-4" />
            ) : (
              <Box className="h-4 w-4" />
            )}
          </div>
          <span className="line-clamp-1 text-[10px] font-medium text-rose-200">
            Preview unavailable
          </span>
          <span
            className="line-clamp-2 max-w-full text-[9px] leading-tight text-stark-dim"
            title={errorDetail || categoryLabel || "3D asset error"}
          >
            {errorDetail || categoryLabel || "3D model failed to load"}
          </span>
          {modelUrl && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                memoryThumbnailCache.delete(cacheKey);
                setDataUrl(null);
                setSvgFailed(false);
                setErrorDetail(null);
                setStatus("loading");
                setRetrySeq((n) => n + 1);
              }}
              className="mt-0.5 rounded border border-stark-border bg-stark-surface px-1.5 py-0.5 text-[9px] text-stark-accent hover:border-stark-accent"
            >
              Retry
            </button>
          )}
        </div>
      )}
    </div>
  );
}
