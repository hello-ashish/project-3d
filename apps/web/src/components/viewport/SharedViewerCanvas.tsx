"use client";

import { OrbitControls, PerspectiveCamera } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import type { SceneNode } from "@stark/scene-schema";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Eye, MessageSquare } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";

import { ThemeToggleButton } from "@/components/ui";
import {
  fetchPublicSharedProject,
  getPublicSharedRepresentationUrl,
  type CameraViewItem,
} from "@/lib/api";
import { useThemeStore } from "@/stores/theme-store";

function disposeGroup(root: THREE.Object3D) {
  root.traverse((obj) => {
    const m = obj as THREE.Mesh;
    if (m.geometry) m.geometry.dispose();
    const mats = Array.isArray(m.material) ? m.material : [m.material];
    mats.forEach((mat) => {
      if (mat) mat.dispose();
    });
  });
}

function SharedLighting() {
  const { gl, scene } = useThree();
  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const rt = pmrem.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = rt.texture;
    return () => {
      scene.environment = null;
      rt.dispose();
      pmrem.dispose();
    };
  }, [gl, scene]);
  return null;
}

function SharedGlbNode({
  token,
  node,
}: {
  token: string;
  node: SceneNode;
}) {
  const [group, setGroup] = useState<THREE.Group | null>(null);

  useEffect(() => {
    if (!node.representationId || !node.visible) return;
    const ctrl = new AbortController();
    let loaded: THREE.Group | null = null;
    const url = getPublicSharedRepresentationUrl(token, node.representationId);
    fetch(url, { signal: ctrl.signal })
      .then((res) => {
        if (!res.ok) throw new Error("Failed to fetch shared GLB");
        return res.arrayBuffer();
      })
      .then((buf) => {
        const loader = new GLTFLoader();
        return new Promise<THREE.Group>((resolve, reject) => {
          loader.parse(
            buf,
            "",
            (gltf) => resolve(gltf.scene),
            (err) => reject(err)
          );
        });
      })
      .then((sc) => {
        if (ctrl.signal.aborted) {
          disposeGroup(sc);
          return;
        }
        const ov = node.materialOverrides as Record<string, unknown> | null;
        if (ov && typeof ov.baseColorHex === "string") {
          sc.traverse((child) => {
            const mesh = child as THREE.Mesh;
            if (!mesh.isMesh) return;
            const mat = mesh.material as THREE.MeshStandardMaterial;
            if (!mat) return;
            mat.color.set(String(ov.baseColorHex));
            if (typeof ov.roughness === "number") mat.roughness = ov.roughness;
            if (typeof ov.metallic === "number") mat.metalness = ov.metallic;
          });
        }
        loaded = sc;
        setGroup(sc);
      })
      .catch(() => {
        // ignore abort/transient errors in viewer
      });
    return () => {
      ctrl.abort();
      if (loaded) disposeGroup(loaded);
    };
  }, [token, node.representationId, node.visible, node.materialOverrides]);

  const tr = node.transform ?? {
    translation: { x: 0, y: 0, z: 0 },
    rotation: { x: 0, y: 0, z: 0, w: 1 },
    scale: { x: 1, y: 1, z: 1 },
  };
  const euler = new THREE.Euler().setFromQuaternion(
    new THREE.Quaternion(tr.rotation.x, tr.rotation.y, tr.rotation.z, tr.rotation.w)
  );

  if (!group || !node.visible) return null;
  return (
    <primitive
      object={group}
      position={[tr.translation.x, tr.translation.y, tr.translation.z]}
      rotation={[euler.x, euler.y, euler.z]}
      scale={[tr.scale.x, tr.scale.y, tr.scale.z]}
    />
  );
}

function SharedCameraController({ activeView }: { activeView: CameraViewItem | null }) {
  const { camera } = useThree();
  const ctrlRef = useRef<OrbitControlsImpl | null>(null);

  useEffect(() => {
    if (!activeView) return;
    camera.position.set(
      activeView.position.x,
      activeView.position.y,
      activeView.position.z
    );
    if (camera instanceof THREE.PerspectiveCamera && activeView.fov) {
      camera.fov = activeView.fov;
      camera.updateProjectionMatrix();
    }
    if (ctrlRef.current) {
      ctrlRef.current.target.set(
        activeView.target.x,
        activeView.target.y,
        activeView.target.z
      );
      ctrlRef.current.update();
    }
  }, [activeView, camera]);

  return (
    <>
      <PerspectiveCamera makeDefault position={[5.5, 3.8, 6.5]} fov={48} />
      <OrbitControls ref={ctrlRef} makeDefault enableDamping dampingFactor={0.08} />
    </>
  );
}

export function SharedViewerCanvas({
  token,
  embedMode = false,
}: {
  token: string;
  embedMode?: boolean;
}) {
  const theme = useThemeStore((s) => s.theme);
  const [viewIndex, setViewIndex] = useState<number>(0);
  const [showComments, setShowComments] = useState<boolean>(false);

  const shareQuery = useQuery({
    queryKey: ["public-share", token],
    queryFn: () => fetchPublicSharedProject(token),
    enabled: Boolean(token),
    retry: false,
  });

  if (shareQuery.isLoading) {
    return (
      <div className="flex h-screen w-full items-center justify-center bg-stark-canvas font-sans text-sm text-stark-muted">
        Loading shared 3D presentation...
      </div>
    );
  }

  if (shareQuery.isError || !shareQuery.data) {
    return (
      <div className="flex h-screen w-full items-center justify-center bg-stark-canvas p-6 font-sans text-sm text-stark-fault">
        Shared presentation link not found, expired, or revoked.
      </div>
    );
  }

  const data = shareQuery.data;
  const views = data.views ?? [];
  const activeView = views[viewIndex] ?? null;
  const bg = theme === "light" ? "#eef2f7" : "#090b0f";
  const gridColors: [string, string] =
    theme === "light" ? ["#94a3b8", "#cbd5e1"] : ["#1e3a5f", "#141c28"];
  const meshNodes = (data.scene?.nodes ?? []).filter(
    (n) => n.visible && Boolean(n.representationId)
  );

  return (
    <div
      data-testid={embedMode ? "embed-viewer-root" : "share-viewer-root"}
      className="flex h-screen w-full flex-col bg-stark-canvas text-stark-text"
    >
      {!embedMode && (
        <header className="flex shrink-0 items-center justify-between gap-3 border-b border-stark-border bg-stark-surface px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <span className="rounded bg-stark-accent/15 px-2 py-0.5 font-mono text-[10px] font-bold uppercase text-stark-accent">
              STARK 3D VIEWER
            </span>
            <h1 className="text-sm font-semibold">{data.projectName}</h1>
            <span className="inline-flex items-center gap-1 rounded border border-stark-border bg-stark-panel px-2 py-0.5 text-[11px] text-stark-muted">
              <Eye className="h-3 w-3" />
              <span>Read-Only</span>
            </span>
          </div>
          <div className="flex items-center gap-2">
            {data.comments.length > 0 && (
              <button
                type="button"
                onClick={() => setShowComments((v) => !v)}
                className="inline-flex items-center gap-1 rounded-starkSm border border-stark-border bg-stark-panel px-2.5 py-1 text-xs hover:border-stark-accent"
              >
                <MessageSquare className="h-3.5 w-3.5 text-stark-accent" />
                <span>Comments ({data.comments.length})</span>
              </button>
            )}
            <ThemeToggleButton showLabel />
          </div>
        </header>
      )}

      <div className="relative flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1">
          <Canvas shadows dpr={[1, 2]}>
            <color attach="background" args={[bg]} />
            <ambientLight intensity={0.45} />
            <directionalLight position={[8, 12, 6]} intensity={1.15} castShadow />
            <SharedLighting />
            <gridHelper args={[24, 24, gridColors[0], gridColors[1]]} />
            <SharedCameraController activeView={activeView} />
            {meshNodes.map((n) => (
              <SharedGlbNode key={n.id} token={token} node={n} />
            ))}
          </Canvas>

          {views.length > 0 && (
            <div className="absolute bottom-3 left-1/2 z-20 flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-stark-borderStrong bg-stark-panel/95 px-3 py-1.5 text-xs shadow-xl backdrop-blur-sm">
              <button
                type="button"
                onClick={() =>
                  setViewIndex((i) => (i - 1 + views.length) % views.length)
                }
                className="p-0.5 text-stark-muted hover:text-stark-accent"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              {views.map((v, idx) => (
                <button
                  key={v.id}
                  type="button"
                  onClick={() => setViewIndex(idx)}
                  className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                    idx === viewIndex
                      ? "bg-stark-accent text-white dark:text-slate-950"
                      : "text-stark-muted hover:text-stark-text"
                  }`}
                >
                  {v.name}
                </button>
              ))}
              <button
                type="button"
                onClick={() => setViewIndex((i) => (i + 1) % views.length)}
                className="p-0.5 text-stark-muted hover:text-stark-accent"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          )}

          {embedMode && (
            <div className="pointer-events-none absolute right-2 top-2 rounded bg-stark-panel/85 px-2 py-0.5 font-mono text-[9px] text-stark-muted">
              {data.projectName} · STARK 3D
            </div>
          )}
        </div>

        {!embedMode && showComments && (
          <aside className="w-72 shrink-0 overflow-y-auto border-l border-stark-border bg-stark-surface p-3 text-xs">
            <div className="mb-2 font-semibold text-stark-text">
              Design Review Comments
            </div>
            <div className="space-y-2">
              {data.comments.map((c) => (
                <div
                  key={c.id}
                  className="rounded border border-stark-border bg-stark-panel p-2"
                >
                  <div className="font-semibold text-stark-text">
                    {c.authorName}
                  </div>
                  <p className="mt-0.5 text-stark-muted">{c.body}</p>
                </div>
              ))}
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}
