"use client";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { ChevronDown, ChevronUp, RotateCcw } from "lucide-react";

import {
  computeCameraSliderRange,
  type CameraSlideAxis,
} from "@/components/viewport/camera-framing-math";
import { useWorkspaceStore } from "@/stores/workspace-store";

const AXIS_SPECS: ReadonlyArray<{
  axis: CameraSlideAxis;
  label: string;
  color: string;
  badgeClass: string;
}> = [
  {
    axis: "x",
    label: "X",
    color: "#ef4444",
    badgeClass: "text-red-400 border-red-400/40 bg-red-500/10",
  },
  {
    axis: "y",
    label: "Y",
    color: "#10b981",
    badgeClass: "text-emerald-400 border-emerald-400/40 bg-emerald-500/10",
  },
  {
    axis: "z",
    label: "Z",
    color: "#38bdf8",
    badgeClass: "text-sky-400 border-sky-400/40 bg-sky-500/10",
  },
];

function CameraAxisRow({
  axis,
  label,
  color,
  badgeClass,
  value,
  onChangeAxis,
}: {
  axis: CameraSlideAxis;
  label: string;
  color: string;
  badgeClass: string;
  value: number;
  onChangeAxis: (axis: CameraSlideAxis, nextValue: number) => void;
}) {
  const isSlidingRef = useRef(false);
  const [range, setRange] = useState<[number, number]>(() =>
    computeCameraSliderRange(value)
  );
  const [min, max] = range;

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value.toFixed(1));

  // Re-evaluate slider bounds only when idle so the thumb never jumps mid-drag.
  useEffect(() => {
    if (!isSlidingRef.current) {
      const next = computeCameraSliderRange(value);
      setRange((prev) =>
        prev[0] === next[0] && prev[1] === next[1] ? prev : next
      );
    }
  }, [value]);

  useEffect(() => {
    if (!editing) {
      setDraft(value.toFixed(1));
    }
  }, [editing, value]);

  const commitDraft = () => {
    setEditing(false);
    const parsed = Number.parseFloat(draft);
    if (Number.isFinite(parsed)) {
      onChangeAxis(axis, parsed);
    } else {
      setDraft(value.toFixed(1));
    }
  };

  const clampedValue = Math.min(max, Math.max(min, value));
  const fillPct =
    max > min ? Math.min(100, Math.max(0, ((clampedValue - min) / (max - min)) * 100)) : 50;

  const finishSlide = () => {
    isSlidingRef.current = false;
    const next = computeCameraSliderRange(value);
    setRange((prev) =>
      prev[0] === next[0] && prev[1] === next[1] ? prev : next
    );
  };

  return (
    <div className="flex items-center gap-1.5">
      <span
        className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-[3px] border font-mono text-[9px] font-bold ${badgeClass}`}
      >
        {label}
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={0.1}
        value={clampedValue}
        aria-label={`Slide camera ${label} axis`}
        onPointerDown={(e) => {
          e.stopPropagation();
          isSlidingRef.current = true;
        }}
        onPointerUp={finishSlide}
        onPointerCancel={finishSlide}
        onBlur={finishSlide}
        onMouseDown={(e) => e.stopPropagation()}
        onTouchStart={(e) => e.stopPropagation()}
        onInput={(e) => {
          const parsed = Number.parseFloat((e.target as HTMLInputElement).value);
          if (Number.isFinite(parsed)) {
            onChangeAxis(axis, parsed);
          }
        }}
        onChange={(e) => {
          const parsed = Number.parseFloat(e.target.value);
          if (Number.isFinite(parsed)) {
            onChangeAxis(axis, parsed);
          }
        }}
        style={
          {
            "--slider-accent": color,
            "--slider-track-bg": `linear-gradient(to right, ${color} ${fillPct}%, rgba(30, 35, 46, 0.95) ${fillPct}%)`,
          } as CSSProperties
        }
        className="stark-range-slider min-w-0 flex-1"
      />
      <input
        type="number"
        step={0.25}
        aria-label={`Camera ${label} coordinate`}
        value={editing ? draft : value.toFixed(1)}
        onFocus={() => {
          setEditing(true);
          setDraft(value.toFixed(1));
        }}
        onChange={(e) => {
          const next = e.target.value;
          setDraft(next);
          const parsed = Number.parseFloat(next);
          if (Number.isFinite(parsed)) {
            onChangeAxis(axis, parsed);
          }
        }}
        onBlur={commitDraft}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            commitDraft();
            (e.currentTarget as HTMLInputElement).blur();
          } else if (e.key === "Escape") {
            setEditing(false);
            setDraft(value.toFixed(1));
            (e.currentTarget as HTMLInputElement).blur();
          }
        }}
        className="w-12 shrink-0 rounded-[3px] border border-stark-border bg-stark-surface px-1 py-0.5 text-right font-mono text-[10px] text-stark-text focus:border-stark-accent focus:outline-none stark-tabular"
      />
    </div>
  );
}

/**
 * Compact X/Y/Z camera slide bars HUD for gliding the viewport camera smoothly
 * along world coordinates while staying synchronized with OrbitControls and presets.
 */
export function CameraAxisSliders() {
  const [expanded, setExpanded] = useState(true);
  const cameraPosition = useWorkspaceStore((s) => s.cameraPosition);
  const setCameraAxisPosition = useWorkspaceStore((s) => s.setCameraAxisPosition);
  const triggerCameraCommand = useWorkspaceStore((s) => s.triggerCameraCommand);

  return (
    <div
      data-testid="camera-axis-sliders"
      onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
      onTouchStart={(e) => e.stopPropagation()}
      className="pointer-events-auto w-[236px] rounded-starkMd border border-stark-borderStrong bg-stark-surface/95 shadow-lg backdrop-blur-md"
    >
      <div className="flex items-center justify-between gap-2 px-2.5 py-1.5">
        <button
          type="button"
          aria-expanded={expanded}
          aria-label="Toggle camera X Y Z slide bars"
          onClick={() => setExpanded((prev) => !prev)}
          className="flex min-w-0 flex-1 items-center gap-1.5 text-left font-mono text-[10px] font-semibold uppercase tracking-wider text-stark-text hover:text-stark-accent"
        >
          <span>Camera Axis</span>
          <span className="text-[9px] text-stark-dim">(m)</span>
          {expanded ? (
            <ChevronUp className="ml-auto h-3 w-3 text-stark-dim" />
          ) : (
            <ChevronDown className="ml-auto h-3 w-3 text-stark-dim" />
          )}
        </button>
        <button
          type="button"
          title="Reset camera view"
          aria-label="Reset camera position"
          onClick={() => triggerCameraCommand("reset")}
          className="flex h-5 w-5 items-center justify-center rounded border border-stark-border bg-stark-surface text-stark-muted transition-colors hover:border-stark-accent hover:text-stark-accent"
        >
          <RotateCcw className="h-2.5 w-2.5" />
        </button>
      </div>

      {expanded && (
        <div className="space-y-1 border-t border-stark-border/80 px-2.5 py-1.5">
          {AXIS_SPECS.map((spec) => (
            <CameraAxisRow
              key={spec.axis}
              axis={spec.axis}
              label={spec.label}
              color={spec.color}
              badgeClass={spec.badgeClass}
              value={cameraPosition[spec.axis]}
              onChangeAxis={setCameraAxisPosition}
            />
          ))}
        </div>
      )}
    </div>
  );
}
