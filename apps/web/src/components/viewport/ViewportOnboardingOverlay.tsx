"use client";

import { useEffect } from "react";
import {
  Box,
  CheckCircle2,
  Layers,
  LayoutTemplate,
  Sparkles,
  UploadCloud,
  X,
} from "lucide-react";

import { Button } from "@/components/ui";
import { useWorkspaceStore } from "@/stores/workspace-store";

const ONBOARDING_STEPS = [
  {
    id: 0,
    title: "Add an element",
    hint: "Drag any shape or furniture item from Elements onto the 3D floor.",
  },
  {
    id: 1,
    title: "Move directly",
    hint: "Click an object and drag it smoothly across the floor, or pull XYZ arrows.",
  },
  {
    id: 2,
    title: "Resize & Rotate",
    hint: "Drag corner squares to resize dimensions, or spin the top amber ring.",
  },
  {
    id: 3,
    title: "Style Material",
    hint: "Change color & PBR textures from the right Inspector or Materials tab.",
  },
] as const;

export function ViewportOnboardingOverlay({
  projectName,
  hasRenderableGeometry,
  hasSelection,
  assetCount,
  onQuickAddShape,
  onQuickAddWall,
  onOpenElements,
  onOpenTemplates,
  onOpenAI,
  onOpenAssets,
  onOpenReconstruct,
}: {
  projectName: string;
  hasRenderableGeometry: boolean;
  hasSelection: boolean;
  assetCount: number;
  onQuickAddShape?: () => void;
  onQuickAddWall?: () => void;
  onOpenElements?: () => void;
  onOpenTemplates?: () => void;
  onOpenAI?: () => void;
  onOpenAssets: () => void;
  onOpenReconstruct?: () => void;
}) {
  const {
    interactionMode,
    pendingPlacementAsset,
    onboardingDismissed,
    onboardingStep,
    setOnboardingDismissed,
    setOnboardingStep,
  } = useWorkspaceStore();

  useEffect(() => {
    if (onboardingDismissed) return;
    if (hasRenderableGeometry && onboardingStep === 0) {
      setOnboardingStep(1);
    } else if (hasSelection && onboardingStep <= 1) {
      setOnboardingStep(2);
    }
  }, [hasRenderableGeometry, hasSelection, onboardingDismissed, onboardingStep, setOnboardingStep]);

  return (
    <>
      {/* 1. Inviting Empty Canvas State */}
      {!hasRenderableGeometry && !pendingPlacementAsset && (
        <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center p-4">
          <div className="pointer-events-auto max-w-md rounded-starkLg border border-stark-borderStrong bg-stark-canvas/92 p-6 text-center shadow-2xl backdrop-blur-md">
            <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full border border-stark-accent/40 bg-stark-accentMuted/40 text-stark-accent">
              <Layers className="h-5 w-5" />
            </div>
            <p className="font-sans text-[11px] font-medium uppercase tracking-wider text-stark-accent">
              {projectName}
            </p>
            <h2 className="mt-1 font-sans text-base font-semibold tracking-tight text-stark-text">
              Start creating your 3D design
            </h2>
            <p className="mt-1.5 font-sans text-xs leading-relaxed text-stark-muted">
              Drag elements directly onto the floor, choose a room template, or ask the AI assistant to build your scene.
            </p>

            <div className="mt-4 grid grid-cols-2 gap-2">
              {onQuickAddShape && (
                <Button size="sm" variant="primary" onClick={onQuickAddShape}>
                  <Box className="h-3.5 w-3.5" />
                  <span>Add Shape</span>
                </Button>
              )}
              {onQuickAddWall && (
                <Button size="sm" variant="secondary" onClick={onQuickAddWall}>
                  <Layers className="h-3.5 w-3.5 text-cyan-300" />
                  <span>Add Building Wall</span>
                </Button>
              )}
              {onOpenElements && (
                <Button size="sm" variant="secondary" onClick={onOpenElements}>
                  <Layers className="h-3.5 w-3.5 text-stark-accent" />
                  <span>Browse Elements</span>
                </Button>
              )}
              {onOpenAI && (
                <Button size="sm" variant="outline" onClick={onOpenAI}>
                  <Sparkles className="h-3.5 w-3.5 text-stark-accent" />
                  <span>Start with AI</span>
                </Button>
              )}
            </div>

            <div className="mt-3 flex items-center justify-center gap-4 border-t border-stark-border/70 pt-3 font-sans text-[11px] text-stark-dim">
              {onOpenTemplates && (
                <button
                  type="button"
                  onClick={onOpenTemplates}
                  className="inline-flex items-center gap-1 hover:text-stark-accent"
                >
                  <LayoutTemplate className="h-3 w-3" />
                  <span>Room Templates</span>
                </button>
              )}
              <button
                type="button"
                onClick={onOpenAssets}
                className="inline-flex items-center gap-1 hover:text-stark-accent"
              >
                <UploadCloud className="h-3 w-3" />
                <span>
                  {assetCount > 0 ? `Uploads (${assetCount})` : "Upload Captures"}
                </span>
              </button>
              {onOpenReconstruct && (
                <button
                  type="button"
                  onClick={onOpenReconstruct}
                  className="inline-flex items-center gap-1 hover:text-stark-accent"
                >
                  <span>Reconstruct 3D</span>
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* 2. Calm Dismissible First-Time Onboarding Pill (Simple Mode) */}
      {interactionMode === "simple" &&
        !onboardingDismissed &&
        !pendingPlacementAsset &&
        hasRenderableGeometry && (
          <div
            onClick={(e) => e.stopPropagation()}
            className="absolute bottom-3 left-1/2 z-20 flex w-[92%] max-w-lg -translate-x-1/2 items-center justify-between gap-3 rounded-full border border-stark-borderStrong bg-stark-panel/92 px-3.5 py-2 font-sans text-xs shadow-xl backdrop-blur-md"
          >
            <div className="flex min-w-0 items-center gap-2.5">
              <div className="flex items-center gap-1">
                {ONBOARDING_STEPS.map((st) => (
                  <button
                    key={st.id}
                    type="button"
                    title={st.title}
                    onClick={() => setOnboardingStep(st.id)}
                    className={`h-2 w-5 rounded-full transition-colors ${
                      st.id === onboardingStep
                        ? "bg-stark-accent"
                        : st.id < onboardingStep
                          ? "bg-emerald-400/80"
                          : "bg-stark-borderStrong"
                    }`}
                  />
                ))}
              </div>
              <div className="min-w-0 truncate">
                <span className="font-semibold text-stark-text">
                  {ONBOARDING_STEPS[onboardingStep]?.title}:
                </span>{" "}
                <span className="text-stark-muted">
                  {ONBOARDING_STEPS[onboardingStep]?.hint}
                </span>
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-1">
              {onboardingStep < ONBOARDING_STEPS.length - 1 ? (
                <button
                  type="button"
                  onClick={() => setOnboardingStep(onboardingStep + 1)}
                  className="rounded-full bg-stark-accentMuted px-2.5 py-0.5 text-[11px] font-medium text-stark-accent hover:bg-stark-accent hover:text-white dark:hover:text-slate-950"
                >
                  Next
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => setOnboardingDismissed(true)}
                  className="inline-flex items-center gap-1 rounded-full bg-stark-ok/15 px-2.5 py-0.5 text-[11px] font-medium text-stark-ok hover:bg-stark-ok/25"
                >
                  <CheckCircle2 className="h-3 w-3" />
                  <span>Done</span>
                </button>
              )}
              <button
                type="button"
                aria-label="Dismiss guide"
                onClick={() => setOnboardingDismissed(true)}
                className="rounded-full p-1 text-stark-dim hover:bg-stark-hover hover:text-stark-text"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
    </>
  );
}
