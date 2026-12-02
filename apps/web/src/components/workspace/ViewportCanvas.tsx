"use client";

import { useEffect, useRef, useState } from "react";
import type { CameraPoseRecord, LengthUnit } from "@stark/shared-types";
import { UploadCloud } from "lucide-react";

import { Badge, Button } from "@/components/ui";
import { formatUnitShort } from "@/components/projects/project-meta";
import type { PointCloudPreviewPayload } from "@/lib/api";

interface ViewportCanvasProps {
  projectName: string;
  sceneName: string;
  unitSystem: LengthUnit;
  nodeCount: number;
  assetCount?: number;
  showGrid: boolean;
  showAxes: boolean;
  previewPoints?: PointCloudPreviewPayload | null;
  cameraPoses?: CameraPoseRecord[];
  onOpenAssets?: () => void;
}

interface Point3 {
  x: number;
  y: number;
  z: number;
}

function projectPoint(
  p: Point3,
  width: number,
  height: number,
  yaw: number,
  pitch: number,
  scale: number,
  camDist: number
): { x: number; y: number; depth: number } | null {
  const cosY = Math.cos(yaw);
  const sinY = Math.sin(yaw);
  const cosP = Math.cos(pitch);
  const sinP = Math.sin(pitch);

  const x1 = p.x * cosY - p.z * sinY;
  const z1 = p.x * sinY + p.z * cosY;
  const y1 = p.y;

  const y2 = y1 * cosP - z1 * sinP;
  const z2 = y1 * sinP + z1 * cosP;

  const denom = camDist - z2;
  if (denom <= 0.35) return null;

  const perspective = scale / denom;
  return {
    x: width * 0.5 + x1 * perspective,
    y: height * 0.54 - y2 * perspective,
    depth: z2,
  };
}

export function ViewportCanvas({
  projectName,
  sceneName,
  unitSystem,
  nodeCount,
  assetCount = 0,
  showGrid,
  showAxes,
  previewPoints,
  cameraPoses = [],
  onOpenAssets,
}: ViewportCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [orbit, setOrbit] = useState({ yaw: -Math.PI / 5.5, pitch: Math.PI / 6.2, dist: 14 });
  const dragRef = useRef<{ active: boolean; x: number; y: number }>({
    active: false,
    x: 0,
    y: 0,
  });

  const hasReconstructionPoints = Boolean(previewPoints && previewPoints.points.length > 0);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const render = () => {
      const parent = canvas.parentElement;
      if (!parent) return;

      const dpr = window.devicePixelRatio || 1;
      const width = parent.clientWidth;
      const height = parent.clientHeight;
      if (width === 0 || height === 0) return;

      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      const grad = ctx.createRadialGradient(
        width * 0.5,
        height * 0.5,
        20,
        width * 0.5,
        height * 0.5,
        Math.max(width, height) * 0.72
      );
      grad.addColorStop(0, "rgba(19, 27, 40, 0.55)");
      grad.addColorStop(1, "rgba(9, 11, 15, 0.95)");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, height);

      const { yaw, pitch, dist } = orbit;
      const scale = Math.min(width, height) * 1.15;

      // Center & normalize scale if displaying a reconstructed point cloud
      let centerOffset: Point3 = { x: 0, y: 0, z: 0 };
      let cloudNormScale = 1.0;
      if (previewPoints && previewPoints.points.length > 0) {
        let minX = Infinity, minY = Infinity, minZ = Infinity;
        let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
        for (const [px, py, pz] of previewPoints.points) {
          if (px < minX) minX = px;
          if (py < minY) minY = py;
          if (pz < minZ) minZ = pz;
          if (px > maxX) maxX = px;
          if (py > maxY) maxY = py;
          if (pz > maxZ) maxZ = pz;
        }
        centerOffset = {
          x: (minX + maxX) * 0.5,
          y: (minY + maxY) * 0.5,
          z: (minZ + maxZ) * 0.5,
        };
        const span = Math.max(maxX - minX, maxY - minY, maxZ - minZ, 1e-4);
        cloudNormScale = 6.0 / span;
      }

      // 3D Ground Grid
      if (showGrid) {
        const halfExtent = 8;
        for (let i = -halfExtent; i <= halfExtent; i += 1) {
          const isMajor = i === 0 || i % 4 === 0;
          const xStart = projectPoint({ x: i, y: 0, z: -halfExtent }, width, height, yaw, pitch, scale, dist);
          const xEnd = projectPoint({ x: i, y: 0, z: halfExtent }, width, height, yaw, pitch, scale, dist);
          if (xStart && xEnd) {
            ctx.beginPath();
            ctx.moveTo(xStart.x, xStart.y);
            ctx.lineTo(xEnd.x, xEnd.y);
            ctx.strokeStyle = isMajor ? "rgba(56, 189, 248, 0.16)" : "rgba(148, 163, 184, 0.07)";
            ctx.lineWidth = isMajor ? 1.1 : 0.75;
            ctx.stroke();
          }

          const zStart = projectPoint({ x: -halfExtent, y: 0, z: i }, width, height, yaw, pitch, scale, dist);
          const zEnd = projectPoint({ x: halfExtent, y: 0, z: i }, width, height, yaw, pitch, scale, dist);
          if (zStart && zEnd) {
            ctx.beginPath();
            ctx.moveTo(zStart.x, zStart.y);
            ctx.lineTo(zEnd.x, zEnd.y);
            ctx.strokeStyle = isMajor ? "rgba(56, 189, 248, 0.16)" : "rgba(148, 163, 184, 0.07)";
            ctx.lineWidth = isMajor ? 1.1 : 0.75;
            ctx.stroke();
          }
        }
      }

      // Coordinate Axes
      if (showAxes) {
        const origin = projectPoint({ x: 0, y: 0, z: 0 }, width, height, yaw, pitch, scale, dist);
        const axisLen = 2.6;
        const axes: Array<{ label: string; end: Point3; color: string }> = [
          { label: "+X", end: { x: axisLen, y: 0, z: 0 }, color: "#ef4444" },
          { label: "+Y", end: { x: 0, y: axisLen, z: 0 }, color: "#10b981" },
          { label: "+Z", end: { x: 0, y: 0, z: axisLen }, color: "#38bdf8" },
        ];
        if (origin) {
          for (const axis of axes) {
            const tip = projectPoint(axis.end, width, height, yaw, pitch, scale, dist);
            if (!tip) continue;
            ctx.beginPath();
            ctx.moveTo(origin.x, origin.y);
            ctx.lineTo(tip.x, tip.y);
            ctx.strokeStyle = axis.color;
            ctx.lineWidth = 2;
            ctx.stroke();

            ctx.fillStyle = axis.color;
            ctx.font = "600 11px ui-monospace, SFMono-Regular, Menlo, monospace";
            ctx.fillText(axis.label, tip.x + 5, tip.y + 4);
          }
        }
      }

      // Render Genuine Reconstructed Point Cloud Vertices
      if (previewPoints && previewPoints.points.length > 0) {
        const projected: Array<{ x: number; y: number; depth: number; rgb: [number, number, number] }> = [];
        for (let i = 0; i < previewPoints.points.length; i += 1) {
          const [px, py, pz] = previewPoints.points[i];
          const pNorm: Point3 = {
            x: (px - centerOffset.x) * cloudNormScale,
            y: (py - centerOffset.y) * cloudNormScale,
            z: (pz - centerOffset.z) * cloudNormScale,
          };
          const screen = projectPoint(pNorm, width, height, yaw, pitch, scale, dist);
          if (screen) {
            projected.push({
              x: screen.x,
              y: screen.y,
              depth: screen.depth,
              rgb: previewPoints.colors[i] ?? [56, 189, 248],
            });
          }
        }
        projected.sort((a, b) => a.depth - b.depth);
        for (const pt of projected) {
          ctx.fillStyle = `rgb(${pt.rgb[0]},${pt.rgb[1]},${pt.rgb[2]})`;
          ctx.fillRect(pt.x - 1, pt.y - 1, 2.2, 2.2);
        }

        // Render Registered Camera Positions
        for (const cam of cameraPoses) {
          if (!cam.registered) continue;
          const [cx, cy, cz] = cam.cameraCenter;
          const cNorm: Point3 = {
            x: (cx - centerOffset.x) * cloudNormScale,
            y: (cy - centerOffset.y) * cloudNormScale,
            z: (cz - centerOffset.z) * cloudNormScale,
          };
          const cScreen = projectPoint(cNorm, width, height, yaw, pitch, scale, dist);
          if (cScreen) {
            ctx.strokeStyle = "#f59e0b";
            ctx.lineWidth = 1.4;
            ctx.strokeRect(cScreen.x - 3.5, cScreen.y - 3.5, 7, 7);
          }
        }
      }
    };

    render();
    const observer = new ResizeObserver(() => render());
    if (canvas.parentElement) {
      observer.observe(canvas.parentElement);
    }
    return () => observer.disconnect();
  }, [showGrid, showAxes, orbit, previewPoints, cameraPoses]);

  return (
    <div
      className="relative h-full w-full overflow-hidden bg-stark-canvas"
      onMouseDown={(e) => {
        dragRef.current = { active: true, x: e.clientX, y: e.clientY };
      }}
      onMouseMove={(e) => {
        if (!dragRef.current.active) return;
        const dx = e.clientX - dragRef.current.x;
        const dy = e.clientY - dragRef.current.y;
        dragRef.current = { active: true, x: e.clientX, y: e.clientY };
        setOrbit((prev) => ({
          ...prev,
          yaw: prev.yaw + dx * 0.008,
          pitch: Math.max(-Math.PI / 2.2, Math.min(Math.PI / 2.2, prev.pitch + dy * 0.008)),
        }));
      }}
      onMouseUp={() => {
        dragRef.current.active = false;
      }}
      onMouseLeave={() => {
        dragRef.current.active = false;
      }}
      onWheel={(e) => {
        setOrbit((prev) => ({
          ...prev,
          dist: Math.max(4, Math.min(32, prev.dist + e.deltaY * 0.01)),
        }));
      }}
    >
      <canvas ref={canvasRef} className="block h-full w-full cursor-grab active:cursor-grabbing" />

      {/* Top-left Viewport HUD */}
      <div className="pointer-events-none absolute left-3 top-3 flex flex-wrap items-center gap-2 font-mono text-[10px]">
        <Badge tone="neutral">PERSPECTIVE · +Y UP</Badge>
        <Badge tone="neutral">1 UNIT = 1 {formatUnitShort(unitSystem).toUpperCase()}</Badge>
        <Badge tone="accent">{sceneName}</Badge>
        {hasReconstructionPoints && previewPoints && (
          <Badge tone="ok">
            {previewPoints.totalPoints.toLocaleString()} PTS · DRAG TO ORBIT
          </Badge>
        )}
      </div>

      {/* Bottom-left Origin Legend */}
      <div className="pointer-events-none absolute bottom-3 left-3 flex items-center gap-3 border border-stark-border bg-stark-surface/85 px-2.5 py-1 font-mono text-[10px]">
        <span className="text-stark-fault">X RIGHT</span>
        <span className="text-stark-ok">Y UP</span>
        <span className="text-stark-accent">Z FORWARD</span>
        {hasReconstructionPoints && (
          <span className="text-stark-warn">□ CAMERAS</span>
        )}
      </div>

      {/* Empty Scene Overlay when no geometry or reconstruction exists */}
      {nodeCount === 0 && !hasReconstructionPoints && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-6">
          <div className="pointer-events-auto max-w-md border border-stark-borderStrong bg-stark-panel/85 px-5 py-4 text-center backdrop-blur-sm">
            <div className="mx-auto mb-2.5 flex h-9 w-9 items-center justify-center border border-stark-accent/40 bg-stark-accentMuted/30 text-stark-accent">
              <UploadCloud className="h-4 w-4" />
            </div>
            <div className="font-mono text-[11px] font-semibold uppercase tracking-widest text-stark-text">
              {projectName} · EMPTY SCENE
            </div>
            <p className="mt-2 text-xs leading-relaxed text-stark-muted">
              Your workspace is ready. Upload photographs or other supported assets to
              begin a reconstruction.
            </p>
            <div className="mt-3 flex flex-col items-center gap-2">
              {onOpenAssets && (
                <Button variant="primary" size="sm" onClick={onOpenAssets}>
                  <UploadCloud className="h-3.5 w-3.5" />
                  <span>
                    {assetCount > 0
                      ? `VIEW ${assetCount} SOURCE IMAGE(S)`
                      : "OPEN ASSET INGESTION"}
                  </span>
                </Button>
              )}
              <div className="font-mono text-[10px] uppercase tracking-wider text-stark-dim">
                COLMAP + OPEN3D RECONSTRUCTION AVAILABLE IN RECONSTRUCT 3D TAB
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
