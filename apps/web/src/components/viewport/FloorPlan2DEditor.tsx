"use client";

import type { SceneNode } from "@stark/scene-schema";
import type { LengthUnit } from "@stark/shared-types";
import {
  BrickWall,
  Columns3,
  DoorOpen,
  Eye,
  EyeOff,
  Footprints,
  Grid3X3,
  Hand,
  Layers,
  LayoutGrid,
  Maximize2,
  MessageSquare,
  MousePointer2,
  PenTool,
  Plus,
  RotateCcw,
  Ruler,
  Scissors,
  Square,
  Trash2,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { formatUnitShort } from "@/components/projects/project-meta";
import {
  useAddWallOpeningMutation,
  useCreateAnnotationMutation,
  useCreateFloorplanRoomMutation,
  useCreateFloorplanWallMutation,
  useDeleteSceneNodeMutation,
  useInstantiateLibraryAssetMutation,
  useLibraryAssetsQuery,
  useSplitFloorplanWallMutation,
  useUpdateNodeParametersMutation,
  useUpdateSceneNodeMutation,
} from "@/lib/queries";
import { useThemeStore } from "@/stores/theme-store";
import {
  useWorkspaceStore,
  type PendingPlacementAsset,
  type Plan2DTool,
  type ViewportViewMode,
} from "@/stores/workspace-store";
import {
  checkPolygonValid2D,
  computeWallTransformFromEndpoints2D,
  detectClosedRoomLoop2D,
  findConnectedWallEndpoints2D,
  formatFloorplanArea,
  formatFloorplanLength,
  getNodeYawRad,
  getWallEndpoints2D,
  isFloorOrRoomNode2D,
  isWallNode2D,
  projectPointOntoWall2D,
  snapAnglePoint2D,
  snapPoint2D,
  type Point2D,
  type WallSegment2D,
} from "./floorplan-math";
import { buildNodeResizePayload, getNodeDimensions } from "./manipulation-math";

interface Drag2DState {
  kind:
    | "pan"
    | "move_node"
    | "wall_endpoint"
    | "resize_corner"
    | "draw_wall"
    | "draw_room";
  startClientX: number;
  startClientY: number;
  startPanX: number;
  startPanZ: number;
  node?: SceneNode;
  endpointKey?: "a" | "b";
  fixedPoint?: { x: number; z: number };
  originalEndpoint?: { x: number; z: number };
  startWall?: WallSegment2D;
  startX?: number;
  startZ?: number;
  curX?: number;
  curZ?: number;
  cornerSignX?: 1 | -1;
  cornerSignZ?: 1 | -1;
}

export function ViewportViewModeSwitch() {
  const { viewportViewMode, setViewportViewMode } = useWorkspaceStore();
  const options: Array<{ id: ViewportViewMode; label: string }> = [
    { id: "3d", label: "3D View" },
    { id: "2d", label: "2D Plan" },
    { id: "split", label: "Split 2D/3D" },
  ];
  return (
    <div
      data-testid="viewport-view-mode-switch"
      className="pointer-events-auto inline-flex items-center rounded-starkSm border border-stark-borderStrong bg-stark-panel/95 p-0.5 font-sans text-[11px] shadow-md backdrop-blur-sm"
    >
      {options.map((opt) => {
        const active = viewportViewMode === opt.id;
        return (
          <button
            key={opt.id}
            type="button"
            data-testid={`viewport-mode-${opt.id}`}
            onClick={() => setViewportViewMode(opt.id)}
            className={`rounded-[3px] px-2 py-0.5 font-medium transition-colors ${
              active
                ? "bg-stark-accent text-white dark:text-slate-950"
                : "text-stark-muted hover:text-stark-text"
            }`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

export function FloorPlan2DEditor({
  projectId,
  unitSystem,
  nodes,
  showViewSwitch = true,
}: {
  projectId: string;
  unitSystem: LengthUnit;
  nodes: SceneNode[];
  showViewSwitch?: boolean;
}) {
  const {
    selectedNodeId,
    selectedNodeIds,
    snapEnabled,
    translationSnap,
    showGrid,
    toggleGrid,
    modelLodLevel,
    plan2dTool,
    plan2dWallHeight,
    plan2dWallThickness,
    plan2dWallMaterial,
    plan2dFloorMaterial,
    plan2dIncludeCeiling,
    plan2dAngleSnap,
    plan2dDoorSwing,
    plan2dShowGhostFloors,
    floorLevels,
    activeFloorLevel,
    pendingPlacementAsset,
    setPlan2dTool,
    setPlan2dWallHeight,
    setPlan2dWallThickness,
    setPlan2dWallMaterial,
    setPlan2dFloorMaterial,
    setPlan2dIncludeCeiling,
    setPlan2dAngleSnap,
    setPlan2dDoorSwing,
    setPlan2dShowGhostFloors,
    setActiveFloorLevel,
    addFloorLevel,
    toggleFloorLevelVisibility,
    setSelectedNodeId,
    setPendingPlacementAsset,
    setSaveStatus,
  } = useWorkspaceStore();
  const theme = useThemeStore((s) => s.theme);
  const isLight = theme === "light";

  const createWallMutation = useCreateFloorplanWallMutation(projectId);
  const splitWallMutation = useSplitFloorplanWallMutation(projectId);
  const createRoomMutation = useCreateFloorplanRoomMutation(projectId);
  const addOpeningMutation = useAddWallOpeningMutation(projectId);
  const updateNodeMutation = useUpdateSceneNodeMutation(projectId);
  const updateParamsMutation = useUpdateNodeParametersMutation(projectId);
  const instantiateAssetMutation = useInstantiateLibraryAssetMutation(projectId);
  const deleteNodeMutation = useDeleteSceneNodeMutation(projectId);
  const createAnnotationMutation = useCreateAnnotationMutation(projectId);
  const archCatalogQuery = useLibraryAssetsQuery({
    category: "architecture",
    pageSize: 50,
  });

  const svgRef = useRef<SVGSVGElement | null>(null);
  const [svgSize, setSvgSize] = useState({ width: 800, height: 600 });
  const [pxPerMeter, setPxPerMeter] = useState(48);

  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const sync = () =>
      setSvgSize({
        width: el.clientWidth || 800,
        height: el.clientHeight || 600,
      });
    sync();
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const [panCenterWorld, setPanCenterWorld] = useState<{ x: number; z: number }>({
    x: 0,
    z: 0,
  });
  const [dragState, setDragState] = useState<Drag2DState | null>(null);
  const [livePreviewPos, setLivePreviewPos] = useState<{
    nodeId: string;
    x: number;
    z: number;
  } | null>(null);
  const [liveWallPreview, setLiveWallPreview] = useState<{
    ax: number;
    az: number;
    bx: number;
    bz: number;
    length: number;
  } | null>(null);
  const [liveRoomPreview, setLiveRoomPreview] = useState<{
    minX: number;
    minZ: number;
    maxX: number;
    maxZ: number;
  } | null>(null);
  const [hoverOpeningPreview, setHoverOpeningPreview] = useState<{
    wall: WallSegment2D;
    xOffset: number;
    worldX: number;
    worldZ: number;
    type: "door" | "window" | "opening";
  } | null>(null);
  const [wallChainAnchor, setWallChainAnchor] = useState<Point2D | null>(null);
  const [chainHoverPt, setChainHoverPt] = useState<Point2D | null>(null);
  const [polygonDraft, setPolygonDraft] = useState<Point2D[]>([]);
  const [measureDraft, setMeasureDraft] = useState<Point2D[]>([]);
  const [altSnapOverride, setAltSnapOverride] = useState(false);
  const [planNotice, setPlanNotice] = useState<string | null>(null);
  const [pendingDeleteConfirmId, setPendingDeleteConfirmId] = useState<string | null>(null);
  const [numericWallLength, setNumericWallLength] = useState<string>("3.5");
  const [showExactRoomForm, setShowExactRoomForm] = useState(false);
  const [exactRoomW, setExactRoomW] = useState("5.0");
  const [exactRoomD, setExactRoomD] = useState("4.0");
  const [exactRoomType, setExactRoomType] = useState("living_room");
  const [exactRoomName, setExactRoomName] = useState("Living Room");
  const [displayUnitSystem, setDisplayUnitSystem] = useState<"metric" | "imperial">("metric");

  useEffect(() => {
    for (const n of nodes) {
      const metaLvl = n.metadata?.floorLevel;
      if (typeof metaLvl === "number" && Number.isFinite(metaLvl)) {
        const exists = useWorkspaceStore
          .getState()
          .floorLevels.some((f) => f.level === metaLvl);
        if (!exists) {
          useWorkspaceStore.getState().setActiveFloorLevel(metaLvl);
        }
      }
    }
  }, [nodes]);

  const activeFloorDef = useMemo(
    () =>
      floorLevels.find((f) => f.level === activeFloorLevel) ?? {
        level: 0,
        name: "Ground Floor",
        elevation: 0,
        height: 3.0,
        visible: true,
      },
    [floorLevels, activeFloorLevel]
  );

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      setAltSnapOverride(ev.altKey);
      if (ev.key === "Escape") {
        setWallChainAnchor(null);
        setChainHoverPt(null);
        setPolygonDraft([]);
        setMeasureDraft([]);
        setPendingDeleteConfirmId(null);
        setPlanNotice(null);
      }
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onKey);
    };
  }, []);

  const unitShort = displayUnitSystem === "imperial" ? "ft" : formatUnitShort(unitSystem);
  const gridStep = translationSnap > 0 ? translationSnap : 0.25;

  const resolveNodeFloorLevel = (n: SceneNode): number => {
    if (typeof n.metadata?.floorLevel === "number") return n.metadata.floorLevel;
    if (typeof n.metadata?.elevation === "number") {
      return Math.round(Number(n.metadata.elevation) / 3.0);
    }
    const y = n.transform?.translation?.y ?? 0;
    if (y >= 2.2) return Math.round(y / 3.0);
    if (y <= -1.8) return Math.round(y / 3.0);
    return 0;
  };

  const visibleNodes = useMemo(
    () =>
      nodes.filter((n) => {
        if (
          !n.visible ||
          n.nodeType === "camera" ||
          n.nodeType === "light" ||
          n.nodeType === "group"
        ) {
          return false;
        }
        const lvl = resolveNodeFloorLevel(n);
        const def = floorLevels.find((f) => f.level === lvl);
        return def ? def.visible : true;
      }),
    [nodes, floorLevels]
  );

  const activeLevelNodes = useMemo(
    () =>
      visibleNodes.filter((n) => resolveNodeFloorLevel(n) === activeFloorLevel),
    [visibleNodes, activeFloorLevel]
  );

  const ghostLevelNodes = useMemo(
    () =>
      plan2dShowGhostFloors
        ? visibleNodes.filter(
            (n) =>
              resolveNodeFloorLevel(n) !== activeFloorLevel &&
              (isFloorOrRoomNode2D(n) || isWallNode2D(n))
          )
        : [],
    [visibleNodes, activeFloorLevel, plan2dShowGhostFloors]
  );

  const floorNodes = useMemo(
    () => activeLevelNodes.filter(isFloorOrRoomNode2D),
    [activeLevelNodes]
  );
  const wallNodes = useMemo(
    () => activeLevelNodes.filter(isWallNode2D),
    [activeLevelNodes]
  );
  const wallSegments = useMemo(
    () => wallNodes.map(getWallEndpoints2D),
    [wallNodes]
  );
  const annotationNodes = useMemo(
    () => activeLevelNodes.filter((n) => n.nodeType === "annotation"),
    [activeLevelNodes]
  );
  const objectNodes = useMemo(
    () =>
      activeLevelNodes.filter(
        (n) =>
          n.nodeType !== "annotation" &&
          !isFloorOrRoomNode2D(n) &&
          !isWallNode2D(n)
      ),
    [activeLevelNodes]
  );

  const detectedLoop = useMemo(() => {
    const loop = detectClosedRoomLoop2D(wallSegments, 0.25);
    if (!loop) return null;
    const cx =
      loop.points.reduce((acc, p) => acc + p.x, 0) / loop.points.length;
    const cz =
      loop.points.reduce((acc, p) => acc + p.z, 0) / loop.points.length;
    const alreadyFloored = floorNodes.some((fn) => {
      const ft = fn.transform?.translation ?? { x: 0, z: 0 };
      const dims = getNodeDimensions(fn);
      return (
        Math.hypot(ft.x - cx, ft.z - cz) < 0.7 &&
        Math.abs(dims.width * dims.depth - loop.areaSqm) < loop.areaSqm * 0.45
      );
    });
    return alreadyFloored ? null : loop;
  }, [wallSegments, floorNodes]);

  const selectedWallSegment = useMemo(
    () => wallSegments.find((s) => s.nodeId === selectedNodeId) ?? null,
    [wallSegments, selectedNodeId]
  );

  const clientToWorld = (clientX: number, clientY: number) => {
    const svg = svgRef.current;
    if (!svg) return { x: 0, z: 0 };
    const rect = svg.getBoundingClientRect();
    const dxPx = clientX - rect.left - rect.width * 0.5;
    const dyPx = clientY - rect.top - rect.height * 0.5;
    return {
      x: panCenterWorld.x + dxPx / pxPerMeter,
      z: panCenterWorld.z + dyPx / pxPerMeter,
    };
  };

  const fitToDrawing = () => {
    if (visibleNodes.length === 0) {
      setPanCenterWorld({ x: 0, z: 0 });
      setPxPerMeter(48);
      return;
    }
    let minX = Infinity;
    let maxX = -Infinity;
    let minZ = Infinity;
    let maxZ = -Infinity;
    for (const seg of wallSegments) {
      minX = Math.min(minX, seg.ax, seg.bx);
      maxX = Math.max(maxX, seg.ax, seg.bx);
      minZ = Math.min(minZ, seg.az, seg.bz);
      maxZ = Math.max(maxZ, seg.az, seg.bz);
    }
    for (const n of activeLevelNodes) {
      const pos = n.transform?.translation ?? { x: 0, z: 0 };
      const dims = getNodeDimensions(n);
      minX = Math.min(minX, pos.x - dims.width * 0.5);
      maxX = Math.max(maxX, pos.x + dims.width * 0.5);
      minZ = Math.min(minZ, pos.z - dims.depth * 0.5);
      maxZ = Math.max(maxZ, pos.z + dims.depth * 0.5);
    }
    if (!Number.isFinite(minX)) return;
    const spanX = Math.max(3.0, maxX - minX + 2.0);
    const spanZ = Math.max(3.0, maxZ - minZ + 2.0);
    const nextPpm = Math.max(
      20,
      Math.min(
        96,
        Math.round(
          Math.min(
            (svgSize.width * 0.78) / spanX,
            (svgSize.height * 0.74) / spanZ
          )
        )
      )
    );
    setPanCenterWorld({
      x: Number(((minX + maxX) * 0.5).toFixed(3)),
      z: Number(((minZ + maxZ) * 0.5).toFixed(3)),
    });
    setPxPerMeter(nextPpm);
  };

  const commitWallGeometry = async (
    wallNode: SceneNode,
    ax: number,
    az: number,
    bx: number,
    bz: number,
    height: number
  ) => {
    const baseElev =
      typeof wallNode.metadata?.elevation === "number"
        ? Number(wallNode.metadata.elevation)
        : (wallNode.transform?.translation?.y ?? height * 0.5) - height * 0.5;
    const comp = computeWallTransformFromEndpoints2D({
      ax,
      az,
      bx,
      bz,
      height,
      baseY: Math.max(-20, baseElev),
    });
    setSaveStatus("saving");
    try {
      const cfg = {
        ...(wallNode.parametricConfig ?? {}),
        length: comp.length,
        height,
      };
      await updateParamsMutation.mutateAsync({
        nodeId: wallNode.id,
        input: {
          parametricConfig: cfg,
          transform: {
            translation: comp.center,
            rotation: comp.rotation,
            scale: { x: 1, y: 1, z: 1 },
          },
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to update wall geometry"
      );
    }
  };

  const commitPolygonRoom = async (pts: Point2D[], name = "Polygon Room") => {
    const check = checkPolygonValid2D(pts);
    if (!check.valid) {
      setPlanNotice(check.error ?? "Invalid room boundary.");
      return;
    }
    setSaveStatus("saving");
    setPlanNotice(null);
    try {
      await createRoomMutation.mutateAsync({
        polygonPoints: pts,
        wallHeight: plan2dWallHeight,
        wallThickness: plan2dWallThickness,
        elevation: activeFloorDef.elevation,
        floorLevel: activeFloorDef.level,
        roomType: exactRoomType,
        floorMaterial: plan2dFloorMaterial,
        wallMaterial: plan2dWallMaterial,
        includeCeiling: plan2dIncludeCeiling,
        name,
      });
      setPolygonDraft([]);
      setSaveStatus("saved");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to create polygon room";
      setPlanNotice(msg);
      setSaveStatus("save_failed", msg);
    }
  };

  const handlePlaceArchElement = async (
    slug: "arch.column" | "arch.stairs",
    wx: number,
    wz: number
  ) => {
    const items = archCatalogQuery.data?.items ?? [];
    const hit = items.find((i) => i.slug === slug);
    if (!hit) {
      setPlanNotice(`Catalog element ${slug} is still loading.`);
      return;
    }
    setSaveStatus("saving");
    try {
      const baseH = slug === "arch.column" ? plan2dWallHeight : 1.5;
      const res = await instantiateAssetMutation.mutateAsync({
        assetId: hit.id,
        lod: modelLodLevel,
        position: {
          x: Number(wx.toFixed(4)),
          y: Number((activeFloorDef.elevation + 0.16 + baseH * 0.5).toFixed(4)),
          z: Number(wz.toFixed(4)),
        },
        instanceProperties: {
          floorLevel: activeFloorDef.level,
          elevation: activeFloorDef.elevation,
        },
      });
      setSelectedNodeId(res.insertedNodeId);
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : `Failed to place ${slug}`
      );
    }
  };

  const handleDeleteNodeWithSafety = async (target: SceneNode) => {
    if (target.locked) {
      setPlanNotice(`Unlock "${target.name}" before deleting.`);
      return;
    }
    const openings = Array.isArray(target.parametricConfig?.openings)
      ? (target.parametricConfig?.openings as Array<unknown>)
      : [];
    if (
      isWallNode2D(target) &&
      openings.length > 0 &&
      pendingDeleteConfirmId !== target.id
    ) {
      setPendingDeleteConfirmId(target.id);
      setPlanNotice(
        `"${target.name}" contains ${openings.length} opening(s). Click it again to confirm deletion.`
      );
      return;
    }
    setPendingDeleteConfirmId(null);
    setPlanNotice(null);
    setSaveStatus("saving");
    try {
      await deleteNodeMutation.mutateAsync(target.id);
      if (selectedNodeId === target.id) setSelectedNodeId(null);
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to delete node in 2D"
      );
    }
  };

  const commitMoveNode2D = async (node: SceneNode, nextX: number, nextZ: number) => {
    if (node.locked) return;
    setSaveStatus("saving");
    try {
      const curTr = node.transform ?? {
        translation: { x: 0, y: 0, z: 0 },
        rotation: { x: 0, y: 0, z: 0, w: 1 },
        scale: { x: 1, y: 1, z: 1 },
      };
      await updateNodeMutation.mutateAsync({
        nodeId: node.id,
        input: {
          transform: {
            ...curTr,
            translation: {
              x: Number(nextX.toFixed(4)),
              y: curTr.translation?.y ?? 0,
              z: Number(nextZ.toFixed(4)),
            },
          },
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to move object in 2D plan"
      );
    }
  };

  const handleSvgPointerDown = async (e: React.PointerEvent<SVGSVGElement>) => {
    setAltSnapOverride(e.altKey);
    const snapActive = snapEnabled && !e.altKey;
    if (e.button === 1 || plan2dTool === "pan" || (e.button === 0 && e.altKey)) {
      e.currentTarget.setPointerCapture(e.pointerId);
      setDragState({
        kind: "pan",
        startClientX: e.clientX,
        startClientY: e.clientY,
        startPanX: panCenterWorld.x,
        startPanZ: panCenterWorld.z,
      });
      return;
    }

    if (e.button !== 0) return;
    const rawPt = clientToWorld(e.clientX, e.clientY);

    if (pendingPlacementAsset) {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
      });
      setSaveStatus("saving");
      try {
        const py = Number(
          (
            activeFloorDef.elevation +
            (pendingPlacementAsset.dimensions?.height ?? 1) * 0.5
          ).toFixed(4)
        );
        const res = await instantiateAssetMutation.mutateAsync({
          assetId: pendingPlacementAsset.assetId,
          variantId: pendingPlacementAsset.variantId ?? null,
          lod: modelLodLevel,
          position: { x: snapped.x, y: py, z: snapped.z },
          instanceProperties: {
            floorLevel: activeFloorDef.level,
            elevation: activeFloorDef.elevation,
          },
        });
        setSelectedNodeId(res.insertedNodeId);
        setPendingPlacementAsset(null);
        setSaveStatus("saved");
      } catch (err) {
        setSaveStatus(
          "save_failed",
          err instanceof Error ? err.message : "Failed to place object in 2D"
        );
      }
      return;
    }

    if (plan2dTool === "column" || plan2dTool === "stair") {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
      });
      await handlePlaceArchElement(
        plan2dTool === "column" ? "arch.column" : "arch.stairs",
        snapped.x,
        snapped.z
      );
      return;
    }

    if (plan2dTool === "measure") {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
      });
      setMeasureDraft((prev) =>
        prev.length >= 2
          ? [{ x: snapped.x, z: snapped.z }]
          : [...prev, { x: snapped.x, z: snapped.z }]
      );
      return;
    }

    if (plan2dTool === "annotate") {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
      });
      const noteText =
        typeof window !== "undefined"
          ? window.prompt("Plan annotation note:", "Check clearance")
          : "Plan Note";
      if (!noteText) return;
      setSaveStatus("saving");
      try {
        await createAnnotationMutation.mutateAsync({
          label: noteText.slice(0, 60),
          note: noteText,
          position: {
            x: snapped.x,
            y: Number((activeFloorDef.elevation + 1.2).toFixed(3)),
            z: snapped.z,
          },
        });
        setSaveStatus("saved");
      } catch (err) {
        setSaveStatus(
          "save_failed",
          err instanceof Error ? err.message : "Failed to add 2D annotation"
        );
      }
      return;
    }

    if (plan2dTool === "polygon_room") {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
        anchorPoint: polygonDraft[polygonDraft.length - 1],
      });
      if (
        polygonDraft.length >= 3 &&
        Math.hypot(snapped.x - polygonDraft[0].x, snapped.z - polygonDraft[0].z) <
          0.35
      ) {
        await commitPolygonRoom(polygonDraft);
        return;
      }
      setPlanNotice(null);
      setPolygonDraft((prev) => [...prev, { x: snapped.x, z: snapped.z }]);
      return;
    }

    if (plan2dTool === "wall") {
      const startSnapped =
        wallChainAnchor ??
        snapPoint2D({
          x: rawPt.x,
          z: rawPt.z,
          wallSegments,
          gridStep,
          snapEnabled: snapActive,
        });
      e.currentTarget.setPointerCapture(e.pointerId);
      setDragState({
        kind: "draw_wall",
        startClientX: e.clientX,
        startClientY: e.clientY,
        startPanX: panCenterWorld.x,
        startPanZ: panCenterWorld.z,
        startX: startSnapped.x,
        startZ: startSnapped.z,
        curX: startSnapped.x,
        curZ: startSnapped.z,
      });
      setLiveWallPreview({
        ax: startSnapped.x,
        az: startSnapped.z,
        bx: startSnapped.x,
        bz: startSnapped.z,
        length: 0,
      });
      return;
    }

    if (plan2dTool === "room") {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
      });
      e.currentTarget.setPointerCapture(e.pointerId);
      setDragState({
        kind: "draw_room",
        startClientX: e.clientX,
        startClientY: e.clientY,
        startPanX: panCenterWorld.x,
        startPanZ: panCenterWorld.z,
        startX: snapped.x,
        startZ: snapped.z,
        curX: snapped.x,
        curZ: snapped.z,
      });
      setLiveRoomPreview({
        minX: snapped.x,
        minZ: snapped.z,
        maxX: snapped.x,
        maxZ: snapped.z,
      });
      return;
    }

    if (plan2dTool === "door" || plan2dTool === "window" || plan2dTool === "opening") {
      if (hoverOpeningPreview && !hoverOpeningPreview.wall.locked) {
        setSaveStatus("saving");
        try {
          await addOpeningMutation.mutateAsync({
            nodeId: hoverOpeningPreview.wall.nodeId,
            input: {
              type: plan2dTool,
              xOffset: hoverOpeningPreview.xOffset,
              width:
                plan2dTool === "door"
                  ? 0.95
                  : plan2dTool === "opening"
                    ? 1.15
                    : 1.25,
              height: plan2dTool === "door" || plan2dTool === "opening" ? 2.1 : 1.15,
              sillHeight: plan2dTool === "door" || plan2dTool === "opening" ? 0.0 : 0.95,
              panes: 2,
              openingDirection: plan2dTool === "door" ? plan2dDoorSwing : undefined,
            },
          });
          setSelectedNodeId(hoverOpeningPreview.wall.nodeId);
          setSaveStatus("saved");
        } catch (err) {
          setSaveStatus(
            "save_failed",
            err instanceof Error ? err.message : `Failed to add ${plan2dTool}`
          );
        }
      }
      return;
    }

    // Empty background click clears selection unless panning
    setSelectedNodeId(null);
    setPendingDeleteConfirmId(null);
  };

  const handleSvgPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const snapActive = snapEnabled && !e.altKey;
    setAltSnapOverride(e.altKey);
    const rawPt = clientToWorld(e.clientX, e.clientY);

    if (
      (plan2dTool === "door" ||
        plan2dTool === "window" ||
        plan2dTool === "opening") &&
      !dragState
    ) {
      let best: typeof hoverOpeningPreview = null;
      let bestDist = 0.75;
      const openW =
        plan2dTool === "door" ? 0.95 : plan2dTool === "opening" ? 1.15 : 1.25;
      for (const seg of wallSegments) {
        if (seg.locked || seg.length < openW + 0.25) continue;
        const proj = projectPointOntoWall2D(rawPt.x, rawPt.z, seg, openW);
        if (proj.distance < bestDist) {
          bestDist = proj.distance;
          best = {
            wall: seg,
            xOffset: proj.xOffset,
            worldX: proj.worldX,
            worldZ: proj.worldZ,
            type: plan2dTool,
          };
        }
      }
      setHoverOpeningPreview(best);
    } else if (
      hoverOpeningPreview &&
      plan2dTool !== "door" &&
      plan2dTool !== "window" &&
      plan2dTool !== "opening"
    ) {
      setHoverOpeningPreview(null);
    }

    if (plan2dTool === "wall" && wallChainAnchor && !dragState) {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
        anchorPoint: wallChainAnchor,
      });
      setChainHoverPt(
        snapAnglePoint2D(wallChainAnchor, snapped.x, snapped.z, {
          disabled: !snapActive || !plan2dAngleSnap,
        })
      );
    } else if (
      plan2dTool === "polygon_room" &&
      polygonDraft.length > 0 &&
      !dragState
    ) {
      const last = polygonDraft[polygonDraft.length - 1];
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
        anchorPoint: last,
      });
      setChainHoverPt(
        snapAnglePoint2D(last, snapped.x, snapped.z, {
          disabled: !snapActive || !plan2dAngleSnap,
        })
      );
    } else if (chainHoverPt && !wallChainAnchor && polygonDraft.length === 0) {
      setChainHoverPt(null);
    }

    if (!dragState) return;
    if (dragState.kind === "pan") {
      const dxPx = e.clientX - dragState.startClientX;
      const dyPx = e.clientY - dragState.startClientY;
      setPanCenterWorld({
        x: dragState.startPanX - dxPx / pxPerMeter,
        z: dragState.startPanZ - dyPx / pxPerMeter,
      });
      return;
    }

    if (dragState.kind === "draw_wall" && dragState.startX !== undefined && dragState.startZ !== undefined) {
      const anchor = { x: dragState.startX, z: dragState.startZ };
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
        anchorPoint: anchor,
      });
      const finalPt = snapped.snappedCorner
        ? { x: snapped.x, z: snapped.z }
        : snapAnglePoint2D(anchor, snapped.x, snapped.z, {
            disabled: !snapActive || !plan2dAngleSnap,
          });
      setDragState({ ...dragState, curX: finalPt.x, curZ: finalPt.z });
      setLiveWallPreview({
        ax: dragState.startX,
        az: dragState.startZ,
        bx: finalPt.x,
        bz: finalPt.z,
        length: Math.hypot(finalPt.x - dragState.startX, finalPt.z - dragState.startZ),
      });
      return;
    }

    if (dragState.kind === "draw_room" && dragState.startX !== undefined && dragState.startZ !== undefined) {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
      });
      setDragState({ ...dragState, curX: snapped.x, curZ: snapped.z });
      setLiveRoomPreview({
        minX: Math.min(dragState.startX, snapped.x),
        minZ: Math.min(dragState.startZ, snapped.z),
        maxX: Math.max(dragState.startX, snapped.x),
        maxZ: Math.max(dragState.startZ, snapped.z),
      });
      return;
    }

    if (dragState.kind === "wall_endpoint" && dragState.node && dragState.fixedPoint && dragState.startWall) {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        excludeWallId: dragState.node.id,
        gridStep,
        snapEnabled: snapActive,
        anchorPoint: dragState.fixedPoint,
      });
      const angleEnd = snapped.snappedCorner
        ? { x: snapped.x, z: snapped.z }
        : snapAnglePoint2D(dragState.fixedPoint, snapped.x, snapped.z, {
            disabled: !snapActive || !plan2dAngleSnap,
          });
      const ax = dragState.endpointKey === "a" ? angleEnd.x : dragState.fixedPoint.x;
      const az = dragState.endpointKey === "a" ? angleEnd.z : dragState.fixedPoint.z;
      const bx = dragState.endpointKey === "b" ? angleEnd.x : dragState.fixedPoint.x;
      const bz = dragState.endpointKey === "b" ? angleEnd.z : dragState.fixedPoint.z;
      setLiveWallPreview({
        ax,
        az,
        bx,
        bz,
        length: Math.hypot(bx - ax, bz - az),
      });
      return;
    }

    if (dragState.kind === "move_node" && dragState.node && dragState.startX !== undefined && dragState.startZ !== undefined) {
      const dx = rawPt.x - dragState.startX;
      const dz = rawPt.z - dragState.startZ;
      const baseT = dragState.node.transform?.translation ?? { x: 0, y: 0, z: 0 };
      let nx = baseT.x + dx;
      let nz = baseT.z + dz;
      if (snapActive && gridStep > 0) {
        nx = Math.round(nx / gridStep) * gridStep;
        nz = Math.round(nz / gridStep) * gridStep;
      }
      setLivePreviewPos({ nodeId: dragState.node.id, x: nx, z: nz });
      return;
    }

    if (dragState.kind === "resize_corner" && dragState.node) {
      const snapped = snapPoint2D({
        x: rawPt.x,
        z: rawPt.z,
        wallSegments,
        gridStep,
        snapEnabled: snapActive,
      });
      setDragState({ ...dragState, curX: snapped.x, curZ: snapped.z });
    }
  };

  const handleSvgPointerUp = async (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragState) return;
    if (e.currentTarget.hasPointerCapture?.(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }

    const activeDrag = dragState;
    setDragState(null);

    if (activeDrag.kind === "draw_wall" && liveWallPreview) {
      const preview = liveWallPreview;
      setLiveWallPreview(null);
      const clickDistancePx = Math.hypot(
        e.clientX - activeDrag.startClientX,
        e.clientY - activeDrag.startClientY
      );
      if (
        clickDistancePx < 6 &&
        !wallChainAnchor &&
        activeDrag.startX !== undefined &&
        activeDrag.startZ !== undefined
      ) {
        setWallChainAnchor({ x: activeDrag.startX, z: activeDrag.startZ });
        return;
      }
      if (preview.length >= 0.35) {
        setSaveStatus("saving");
        try {
          await createWallMutation.mutateAsync({
            ax: preview.ax,
            az: preview.az,
            bx: preview.bx,
            bz: preview.bz,
            height: plan2dWallHeight,
            thickness: plan2dWallThickness,
            material: plan2dWallMaterial,
            elevation: activeFloorDef.elevation,
            floorLevel: activeFloorDef.level,
          });
          setSaveStatus("saved");
          if (wallChainAnchor || e.shiftKey) {
            setWallChainAnchor({ x: preview.bx, z: preview.bz });
          }
        } catch (err) {
          setSaveStatus(
            "save_failed",
            err instanceof Error ? err.message : "Failed to create wall"
          );
        }
      }
      return;
    }

    if (activeDrag.kind === "draw_room" && liveRoomPreview) {
      const box = liveRoomPreview;
      setLiveRoomPreview(null);
      const w = box.maxX - box.minX;
      const d = box.maxZ - box.minZ;
      if (w >= 0.6 && d >= 0.6) {
        setSaveStatus("saving");
        try {
          await createRoomMutation.mutateAsync({
            centerX: Number(((box.minX + box.maxX) * 0.5).toFixed(4)),
            centerZ: Number(((box.minZ + box.maxZ) * 0.5).toFixed(4)),
            width: Number(w.toFixed(4)),
            depth: Number(d.toFixed(4)),
            wallHeight: plan2dWallHeight,
            wallThickness: plan2dWallThickness,
            elevation: activeFloorDef.elevation,
            floorLevel: activeFloorDef.level,
            roomType: exactRoomType,
            floorMaterial: plan2dFloorMaterial,
            wallMaterial: plan2dWallMaterial,
            includeCeiling: plan2dIncludeCeiling,
            name: exactRoomName.trim() || "Plan Room",
          });
          setSaveStatus("saved");
        } catch (err) {
          setSaveStatus(
            "save_failed",
            err instanceof Error ? err.message : "Failed to create room"
          );
        }
      }
      return;
    }

    if (activeDrag.kind === "wall_endpoint" && activeDrag.node && activeDrag.startWall && liveWallPreview) {
      const preview = liveWallPreview;
      setLiveWallPreview(null);
      if (preview.length >= 0.35) {
        const movedTarget =
          activeDrag.endpointKey === "a"
            ? { x: preview.ax, z: preview.az }
            : { x: preview.bx, z: preview.bz };
        const origCorner =
          activeDrag.originalEndpoint ??
          (activeDrag.endpointKey === "a"
            ? { x: activeDrag.startWall.ax, z: activeDrag.startWall.az }
            : { x: activeDrag.startWall.bx, z: activeDrag.startWall.bz });
        const connected = findConnectedWallEndpoints2D(origCorner, wallSegments, {
          excludeWallId: activeDrag.node.id,
          tolerance: 0.25,
        });

        await commitWallGeometry(
          activeDrag.node,
          preview.ax,
          preview.az,
          preview.bx,
          preview.bz,
          activeDrag.startWall.height
        );

        for (const nb of connected) {
          const nbNode = wallNodes.find((w) => w.id === nb.nodeId);
          if (!nbNode || nbNode.locked) continue;
          const nbAx = nb.endpoint === "a" ? movedTarget.x : nb.otherEnd.x;
          const nbAz = nb.endpoint === "a" ? movedTarget.z : nb.otherEnd.z;
          const nbBx = nb.endpoint === "b" ? movedTarget.x : nb.otherEnd.x;
          const nbBz = nb.endpoint === "b" ? movedTarget.z : nb.otherEnd.z;
          if (Math.hypot(nbBx - nbAx, nbBz - nbAz) >= 0.35) {
            await commitWallGeometry(nbNode, nbAx, nbAz, nbBx, nbBz, nb.segment.height);
          }
        }
      }
      return;
    }

    if (activeDrag.kind === "move_node" && activeDrag.node && livePreviewPos) {
      const nextPos = livePreviewPos;
      setLivePreviewPos(null);
      await commitMoveNode2D(activeDrag.node, nextPos.x, nextPos.z);
      return;
    }

    if (activeDrag.kind === "resize_corner" && activeDrag.node && activeDrag.curX !== undefined && activeDrag.curZ !== undefined && activeDrag.fixedPoint) {
      const targetNode = activeDrag.node;
      const dims = getNodeDimensions(targetNode);
      const nextW = Math.max(0.25, Math.abs(activeDrag.curX - activeDrag.fixedPoint.x));
      const nextD = Math.max(0.25, Math.abs(activeDrag.curZ - activeDrag.fixedPoint.z));
      const cx = (activeDrag.curX + activeDrag.fixedPoint.x) * 0.5;
      const cz = (activeDrag.curZ + activeDrag.fixedPoint.z) * 0.5;
      const nextTranslation = {
        x: Number(cx.toFixed(4)),
        y: targetNode.transform?.translation?.y ?? 0,
        z: Number(cz.toFixed(4)),
      };
      const payload = buildNodeResizePayload(
        targetNode,
        { width: nextW, height: dims.height, depth: nextD },
        nextTranslation
      );
      const nextTr = {
        translation:
          payload.mode === "scale" && payload.translation
            ? payload.translation
            : nextTranslation,
        rotation: targetNode.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 },
        scale:
          payload.mode === "scale"
            ? payload.scale
            : targetNode.transform?.scale ?? { x: 1, y: 1, z: 1 },
      };
      setSaveStatus("saving");
      try {
        if (payload.mode === "parametric") {
          await updateParamsMutation.mutateAsync({
            nodeId: targetNode.id,
            input: {
              parametricConfig: payload.parametricConfig,
              transform: nextTr,
            },
          });
        } else {
          await updateNodeMutation.mutateAsync({
            nodeId: targetNode.id,
            input: { transform: nextTr },
          });
        }
        setSaveStatus("saved");
      } catch (err) {
        setSaveStatus(
          "save_failed",
          err instanceof Error ? err.message : "Failed to resize in 2D plan"
        );
      }
    }
  };

  const tools: Array<{ id: Plan2DTool; label: string; icon: React.ReactNode }> = [
    { id: "select", label: "Select / Move", icon: <MousePointer2 className="h-3.5 w-3.5" /> },
    { id: "pan", label: "Pan", icon: <Hand className="h-3.5 w-3.5" /> },
    { id: "wall", label: "Draw Wall", icon: <BrickWall className="h-3.5 w-3.5" /> },
    { id: "room", label: "Draw Room", icon: <Square className="h-3.5 w-3.5" /> },
    { id: "polygon_room", label: "Polygon Room", icon: <PenTool className="h-3.5 w-3.5" /> },
    { id: "door", label: "Add Door", icon: <DoorOpen className="h-3.5 w-3.5" /> },
    { id: "window", label: "Add Window", icon: <LayoutGrid className="h-3.5 w-3.5" /> },
    { id: "opening", label: "Opening", icon: <Maximize2 className="h-3.5 w-3.5" /> },
    { id: "column", label: "Column", icon: <Columns3 className="h-3.5 w-3.5" /> },
    { id: "stair", label: "Stair", icon: <Footprints className="h-3.5 w-3.5" /> },
    { id: "measure", label: "Measure", icon: <Ruler className="h-3.5 w-3.5" /> },
    { id: "annotate", label: "Note", icon: <MessageSquare className="h-3.5 w-3.5" /> },
    { id: "delete", label: "Delete", icon: <Trash2 className="h-3.5 w-3.5" /> },
  ];

  const halfSpanX = 24;
  const halfSpanZ = 24;
  const gridLines: number[] = [];
  for (let i = -halfSpanX; i <= halfSpanX; i += 1) {
    gridLines.push(i);
  }

  return (
    <div
      data-testid="floorplan-2d-editor"
      className={`relative flex h-full w-full flex-col overflow-hidden ${
        isLight ? "bg-slate-50 text-slate-900" : "bg-[#090d14] text-slate-100"
      }`}
    >
      {/* 2D Floor Plan Tools Header */}
      <div className="z-20 flex flex-wrap items-center justify-between gap-2 border-b border-stark-border bg-stark-panel/95 px-2.5 py-1.5 text-[11px]">
        <div className="flex flex-wrap items-center gap-1">
          {showViewSwitch && <ViewportViewModeSwitch />}
          {tools.map((t) => (
            <button
              key={t.id}
              type="button"
              data-testid={`plan2d-tool-${t.id}`}
              onClick={() => {
                setPlan2dTool(t.id);
                if (t.id !== "wall") setWallChainAnchor(null);
                if (t.id !== "polygon_room") setPolygonDraft([]);
                setPendingDeleteConfirmId(null);
              }}
              className={`inline-flex items-center gap-1 rounded-starkSm border px-1.5 py-1 font-medium transition-colors ${
                plan2dTool === t.id
                  ? "border-stark-accent bg-stark-accent text-white dark:text-slate-950"
                  : "border-stark-border bg-stark-surface text-stark-muted hover:border-stark-accent hover:text-stark-text"
              }`}
            >
              {t.icon}
              <span>{t.label}</span>
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
          <label className="flex items-center gap-1 text-stark-muted">
            <span>Wall</span>
            <select
              aria-label="2D Wall Thickness"
              value={plan2dWallThickness}
              onChange={(e) => setPlan2dWallThickness(Number(e.target.value))}
              className="rounded border border-stark-border bg-stark-surface px-1 py-0.5 text-stark-text"
            >
              <option value={0.14}>0.14 {unitShort}</option>
              <option value={0.18}>0.18 {unitShort}</option>
              <option value={0.25}>0.25 {unitShort}</option>
            </select>
          </label>
          <select
            aria-label="2D Wall Height"
            value={plan2dWallHeight}
            onChange={(e) => setPlan2dWallHeight(Number(e.target.value))}
            className="rounded border border-stark-border bg-stark-surface px-1 py-0.5 text-stark-text"
            title="Wall Height"
          >
            <option value={2.4}>H 2.4{unitShort}</option>
            <option value={2.8}>H 2.8{unitShort}</option>
            <option value={3.2}>H 3.2{unitShort}</option>
            <option value={3.6}>H 3.6{unitShort}</option>
          </select>
          <select
            aria-label="2D Wall Material"
            value={plan2dWallMaterial}
            onChange={(e) => setPlan2dWallMaterial(e.target.value)}
            className="rounded border border-stark-border bg-stark-surface px-1 py-0.5 text-stark-text"
            title="Wall Finish"
          >
            <option value="painted_wall">Plaster</option>
            <option value="brick">Brick</option>
            <option value="concrete">Concrete</option>
            <option value="wood_cladding">Timber</option>
          </select>
          {plan2dTool === "door" && (
            <select
              aria-label="Door Swing Direction"
              value={plan2dDoorSwing}
              onChange={(e) =>
                setPlan2dDoorSwing(
                  e.target.value as
                    | "inward_right"
                    | "inward_left"
                    | "outward_right"
                    | "outward_left"
                )
              }
              className="rounded border border-stark-border bg-stark-surface px-1 py-0.5 text-stark-text"
            >
              <option value="inward_right">Swing In-R</option>
              <option value="inward_left">Swing In-L</option>
              <option value="outward_right">Swing Out-R</option>
              <option value="outward_left">Swing Out-L</option>
            </select>
          )}
          <button
            type="button"
            data-testid="plan2d-angle-snap"
            onClick={() => setPlan2dAngleSnap(!plan2dAngleSnap)}
            title="Toggle 45° / 90° Ortho Angle Constraints"
            className={`rounded border px-1.5 py-0.5 ${
              plan2dAngleSnap
                ? "border-stark-accent bg-stark-accent/15 text-stark-accent"
                : "border-stark-border bg-stark-surface text-stark-muted"
            }`}
          >
            45° {plan2dAngleSnap ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            data-testid="plan2d-grid-toggle"
            onClick={toggleGrid}
            title="Toggle Grid Visibility"
            className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 ${
              showGrid
                ? "border-stark-accent bg-stark-accent/15 text-stark-accent"
                : "border-stark-border bg-stark-surface text-stark-muted"
            }`}
          >
            <Grid3X3 className="h-3 w-3" />
          </button>
          <button
            type="button"
            data-testid="plan2d-exact-room-btn"
            onClick={() => setShowExactRoomForm((v) => !v)}
            className="rounded border border-stark-border bg-stark-surface px-1.5 py-0.5 text-stark-text hover:border-stark-accent"
          >
            Exact Room
          </button>
          {selectedWallSegment && selectedWallSegment.length >= 0.7 && (
            <button
              type="button"
              data-testid="plan2d-split-wall"
              onClick={async () => {
                setSaveStatus("saving");
                try {
                  await splitWallMutation.mutateAsync({
                    nodeId: selectedWallSegment.nodeId,
                    splitT: 0.5,
                  });
                  setSaveStatus("saved");
                } catch (err) {
                  setSaveStatus(
                    "save_failed",
                    err instanceof Error ? err.message : "Failed to split wall"
                  );
                }
              }}
              className="inline-flex items-center gap-1 rounded border border-amber-500/60 bg-amber-500/15 px-1.5 py-0.5 text-amber-500 hover:bg-amber-500/25"
            >
              <Scissors className="h-3 w-3" />
              <span>Split Wall</span>
            </button>
          )}
          {detectedLoop && (
            <button
              type="button"
              data-testid="plan2d-detect-room"
              onClick={() => void commitPolygonRoom(detectedLoop.points, "Enclosed Room")}
              className="rounded border border-emerald-500/70 bg-emerald-500/15 px-1.5 py-0.5 font-semibold text-emerald-500 hover:bg-emerald-500/25"
            >
              Fill Room ({detectedLoop.areaSqm}m²)
            </button>
          )}
          <div className="flex items-center gap-0.5 border border-stark-border bg-stark-surface px-1 py-0.5">
            <button
              type="button"
              onClick={() => setPxPerMeter((v) => Math.max(18, Math.round(v * 0.85)))}
              title="Zoom Out 2D Plan"
              className="p-0.5 text-stark-muted hover:text-stark-text"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <span className="px-1 text-stark-dim">{pxPerMeter}px/m</span>
            <button
              type="button"
              data-testid="plan2d-unit-toggle"
              onClick={() =>
                setDisplayUnitSystem((u) => (u === "metric" ? "imperial" : "metric"))
              }
              title="Toggle Metric / Imperial Plan Units"
              className="border-l border-r border-stark-border px-1 text-[9px] text-stark-muted hover:text-stark-accent"
            >
              {displayUnitSystem === "metric" ? "m" : "ft"}
            </button>
            <button
              type="button"
              onClick={() => setPxPerMeter((v) => Math.min(120, Math.round(v * 1.18)))}
              title="Zoom In 2D Plan"
              className="p-0.5 text-stark-muted hover:text-stark-text"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              data-testid="plan2d-fit-view"
              onClick={fitToDrawing}
              title="Fit Drawing to View"
              className="px-1 text-[9px] text-stark-muted hover:text-stark-accent"
            >
              Fit
            </button>
            <button
              type="button"
              onClick={() => {
                setPanCenterWorld({ x: 0, z: 0 });
                setPxPerMeter(48);
              }}
              title="Reset 2D View"
              className="p-0.5 text-stark-muted hover:text-stark-accent"
            >
              <RotateCcw className="h-3 w-3" />
            </button>
          </div>
        </div>
      </div>

      {/* Multi-Storey Floor Level Bar & Numeric Wall Length Bar */}
      <div
        data-testid="plan2d-floor-bar"
        className="z-20 flex flex-wrap items-center justify-between gap-2 border-b border-stark-border bg-stark-surface/90 px-2.5 py-1 font-mono text-[10px]"
      >
        <div className="flex flex-wrap items-center gap-1">
          <span className="inline-flex items-center gap-1 text-stark-muted">
            <Layers className="h-3 w-3" />
            <span>Storeys:</span>
          </span>
          {floorLevels.map((lvl) => {
            const isActive = lvl.level === activeFloorLevel;
            return (
              <div key={lvl.level} className="inline-flex items-center">
                <button
                  type="button"
                  data-testid={`plan2d-floor-${lvl.level}`}
                  onClick={() => setActiveFloorLevel(lvl.level)}
                  className={`rounded-l border px-1.5 py-0.5 ${
                    isActive
                      ? "border-stark-accent bg-stark-accent/20 font-semibold text-stark-accent"
                      : "border-stark-border bg-stark-panel text-stark-muted hover:text-stark-text"
                  }`}
                >
                  {lvl.name} ({lvl.elevation >= 0 ? `+${lvl.elevation.toFixed(1)}` : lvl.elevation.toFixed(1)}m)
                </button>
                <button
                  type="button"
                  aria-label={`Toggle ${lvl.name} visibility`}
                  data-testid={`plan2d-floor-vis-${lvl.level}`}
                  onClick={() => toggleFloorLevelVisibility(lvl.level)}
                  className="rounded-r border border-l-0 border-stark-border bg-stark-panel px-1 py-0.5 text-stark-muted hover:text-stark-text"
                  title={lvl.visible ? "Hide Storey in 2D & 3D" : "Show Storey in 2D & 3D"}
                >
                  {lvl.visible ? <Eye className="h-2.5 w-2.5" /> : <EyeOff className="h-2.5 w-2.5" />}
                </button>
              </div>
            );
          })}
          <button
            type="button"
            data-testid="plan2d-add-floor"
            onClick={() => addFloorLevel("above")}
            className="inline-flex items-center gap-0.5 rounded border border-stark-border bg-stark-panel px-1.5 py-0.5 text-stark-text hover:border-stark-accent"
          >
            <Plus className="h-2.5 w-2.5" />
            <span>Floor</span>
          </button>
          <button
            type="button"
            onClick={() => addFloorLevel("basement")}
            className="rounded border border-stark-border bg-stark-panel px-1.5 py-0.5 text-stark-muted hover:text-stark-text"
          >
            + Bsmt
          </button>
          <button
            type="button"
            onClick={() => setPlan2dShowGhostFloors(!plan2dShowGhostFloors)}
            className={`rounded border px-1.5 py-0.5 ${
              plan2dShowGhostFloors
                ? "border-sky-500/50 text-sky-500"
                : "border-stark-border text-stark-muted"
            }`}
          >
            Ghost Ref {plan2dShowGhostFloors ? "ON" : "OFF"}
          </button>
        </div>

        {/* Numeric Wall Length / Quick Wall Entry */}
        <div className="flex flex-wrap items-center gap-1.5">
          {wallChainAnchor && (
            <button
              type="button"
              onClick={() => setWallChainAnchor(null)}
              className="rounded border border-amber-500/60 bg-amber-500/15 px-1.5 py-0.5 text-amber-500"
            >
              End Chain (Esc)
            </button>
          )}
          {polygonDraft.length >= 3 && (
            <button
              type="button"
              data-testid="plan2d-finish-polygon"
              onClick={() => void commitPolygonRoom(polygonDraft)}
              className="rounded border border-emerald-500/70 bg-emerald-500/20 px-1.5 py-0.5 font-semibold text-emerald-500"
            >
              Finish Polygon ({polygonDraft.length} pts)
            </button>
          )}
          <form
            onSubmit={async (ev) => {
              ev.preventDefault();
              const parsedLen = Math.max(0.4, Math.min(40, Number(numericWallLength) || 0));
              if (!parsedLen) return;
              if (selectedWallSegment && wallNodes.find((w) => w.id === selectedWallSegment.nodeId)) {
                const wNode = wallNodes.find((w) => w.id === selectedWallSegment.nodeId)!;
                const ux = Math.cos(selectedWallSegment.yawRad);
                const uz = -Math.sin(selectedWallSegment.yawRad);
                await commitWallGeometry(
                  wNode,
                  selectedWallSegment.ax,
                  selectedWallSegment.az,
                  selectedWallSegment.ax + ux * parsedLen,
                  selectedWallSegment.az + uz * parsedLen,
                  selectedWallSegment.height
                );
              } else {
                const start = wallChainAnchor ?? {
                  x: Number(panCenterWorld.x.toFixed(2)),
                  z: Number(panCenterWorld.z.toFixed(2)),
                };
                const end = { x: Number((start.x + parsedLen).toFixed(4)), z: start.z };
                await createWallMutation.mutateAsync({
                  ax: start.x,
                  az: start.z,
                  bx: end.x,
                  bz: end.z,
                  height: plan2dWallHeight,
                  thickness: plan2dWallThickness,
                  material: plan2dWallMaterial,
                  elevation: activeFloorDef.elevation,
                  floorLevel: activeFloorDef.level,
                });
                if (plan2dTool === "wall") setWallChainAnchor(end);
              }
            }}
            className="flex items-center gap-1"
          >
            <input
              type="number"
              step="0.1"
              min="0.4"
              max="40"
              aria-label="Numeric Wall Length"
              value={numericWallLength}
              onChange={(e) => setNumericWallLength(e.target.value)}
              className="w-14 rounded border border-stark-border bg-stark-panel px-1 py-0.5 text-stark-text"
            />
            <button
              type="submit"
              data-testid="plan2d-apply-wall-length"
              className="rounded border border-stark-border bg-stark-panel px-1.5 py-0.5 text-stark-text hover:border-stark-accent"
            >
              {selectedWallSegment ? "Set Len" : "+ Wall (m)"}
            </button>
          </form>
        </div>
      </div>

      {/* Collapsible Exact Room Dimensions & Metadata Drawer */}
      {showExactRoomForm && (
        <form
          onSubmit={async (ev) => {
            ev.preventDefault();
            const rw = Math.max(0.8, Math.min(40, Number(exactRoomW) || 5.0));
            const rd = Math.max(0.8, Math.min(40, Number(exactRoomD) || 4.0));
            setSaveStatus("saving");
            try {
              await createRoomMutation.mutateAsync({
                centerX: Number(panCenterWorld.x.toFixed(3)),
                centerZ: Number(panCenterWorld.z.toFixed(3)),
                width: rw,
                depth: rd,
                wallHeight: plan2dWallHeight,
                wallThickness: plan2dWallThickness,
                elevation: activeFloorDef.elevation,
                floorLevel: activeFloorDef.level,
                roomType: exactRoomType,
                floorMaterial: plan2dFloorMaterial,
                wallMaterial: plan2dWallMaterial,
                includeCeiling: plan2dIncludeCeiling,
                name: exactRoomName.trim() || "Plan Room",
              });
              setShowExactRoomForm(false);
              setSaveStatus("saved");
            } catch (err) {
              setSaveStatus(
                "save_failed",
                err instanceof Error ? err.message : "Failed to create room"
              );
            }
          }}
          className="z-20 flex flex-wrap items-center gap-2 border-b border-stark-border bg-stark-panel px-3 py-1.5 font-mono text-[10px]"
        >
          <input
            type="text"
            value={exactRoomName}
            onChange={(e) => setExactRoomName(e.target.value)}
            placeholder="Room name"
            className="w-28 rounded border border-stark-border bg-stark-surface px-1.5 py-0.5 text-stark-text"
          />
          <select
            value={exactRoomType}
            onChange={(e) => setExactRoomType(e.target.value)}
            className="rounded border border-stark-border bg-stark-surface px-1 py-0.5 text-stark-text"
          >
            <option value="living_room">Living Room</option>
            <option value="bedroom">Bedroom</option>
            <option value="kitchen">Kitchen</option>
            <option value="bathroom">Bathroom</option>
            <option value="office">Home Office</option>
            <option value="custom">Custom</option>
          </select>
          <label className="flex items-center gap-1">
            W
            <input
              type="number"
              step="0.1"
              min="0.8"
              value={exactRoomW}
              onChange={(e) => setExactRoomW(e.target.value)}
              className="w-14 rounded border border-stark-border bg-stark-surface px-1 py-0.5 text-stark-text"
            />
          </label>
          <label className="flex items-center gap-1">
            D
            <input
              type="number"
              step="0.1"
              min="0.8"
              value={exactRoomD}
              onChange={(e) => setExactRoomD(e.target.value)}
              className="w-14 rounded border border-stark-border bg-stark-surface px-1 py-0.5 text-stark-text"
            />
          </label>
          <select
            value={plan2dFloorMaterial}
            onChange={(e) => setPlan2dFloorMaterial(e.target.value)}
            className="rounded border border-stark-border bg-stark-surface px-1 py-0.5 text-stark-text"
          >
            <option value="oak_floor">Oak Wood</option>
            <option value="tile_ceramic">Ceramic Tile</option>
            <option value="concrete">Concrete</option>
          </select>
          <label className="flex items-center gap-1 text-stark-muted">
            <input
              type="checkbox"
              checked={plan2dIncludeCeiling}
              onChange={(e) => setPlan2dIncludeCeiling(e.target.checked)}
            />
            <span>Ceiling</span>
          </label>
          <button
            type="submit"
            data-testid="plan2d-create-exact-room"
            className="rounded border border-stark-accent bg-stark-accent px-2 py-0.5 font-semibold text-white dark:text-slate-950"
          >
            Create Room
          </button>
        </form>
      )}

      {planNotice && (
        <div
          data-testid="plan2d-notice"
          className="z-20 flex items-center justify-between border-b border-amber-500/40 bg-amber-500/15 px-3 py-1 font-mono text-[11px] text-amber-600 dark:text-amber-300"
        >
          <span>{planNotice}</span>
          <button
            type="button"
            onClick={() => {
              setPlanNotice(null);
              setPendingDeleteConfirmId(null);
            }}
            className="ml-2 underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Synchronized 2D Architectural SVG Canvas */}
      <div
        className="relative min-h-0 flex-1 overflow-hidden"
        onWheel={(e) => {
          const factor = e.deltaY < 0 ? 1.08 : 0.92;
          setPxPerMeter((v) => Math.max(18, Math.min(130, Math.round(v * factor))));
        }}
        onDragOver={(e) => {
          if (
            pendingPlacementAsset ||
            e.dataTransfer.types.includes("application/x-stark-library-asset")
          ) {
            e.preventDefault();
          }
        }}
        onDrop={async (e) => {
          e.preventDefault();
          const raw = e.dataTransfer.getData("application/x-stark-library-asset");
          let parsed: PendingPlacementAsset | null = pendingPlacementAsset;
          if (!parsed && raw) {
            try {
              parsed = JSON.parse(raw) as PendingPlacementAsset;
            } catch {
              parsed = null;
            }
          }
          if (!parsed) return;
          const pt = clientToWorld(e.clientX, e.clientY);
          const snapped = snapPoint2D({
            x: pt.x,
            z: pt.z,
            wallSegments,
            gridStep,
            snapEnabled,
          });
          setSaveStatus("saving");
          try {
            const py = Number(((parsed.dimensions?.height ?? 1) * 0.5).toFixed(4));
            const res = await instantiateAssetMutation.mutateAsync({
              assetId: parsed.assetId,
              variantId: parsed.variantId ?? null,
              lod: modelLodLevel,
              position: { x: snapped.x, y: py, z: snapped.z },
            });
            setSelectedNodeId(res.insertedNodeId);
            setPendingPlacementAsset(null);
            setSaveStatus("saved");
          } catch (err) {
            setSaveStatus(
              "save_failed",
              err instanceof Error ? err.message : "Failed to drop object on 2D plan"
            );
          }
        }}
      >
        <svg
          ref={svgRef}
          data-testid="floorplan-2d-canvas"
          onPointerDown={(e) => void handleSvgPointerDown(e)}
          onPointerMove={handleSvgPointerMove}
          onPointerUp={(e) => void handleSvgPointerUp(e)}
          onPointerCancel={() => {
            setDragState(null);
            setLivePreviewPos(null);
            setLiveWallPreview(null);
            setLiveRoomPreview(null);
          }}
          className={`h-full w-full select-none touch-none ${
            plan2dTool === "select"
              ? "cursor-default"
              : plan2dTool === "pan"
                ? "cursor-grab"
                : "cursor-crosshair"
          }`}
        >
          <g
            transform={`translate(${
              svgSize.width * 0.5 - panCenterWorld.x * pxPerMeter
            }, ${
              svgSize.height * 0.5 - panCenterWorld.z * pxPerMeter
            })`}
          >
            {/* World Meter Grid */}
            {showGrid &&
              gridLines.map((m) => {
                const p = m * pxPerMeter;
                const stroke =
                  m === 0
                    ? "#0284c7"
                    : isLight
                      ? "#cbd5e1"
                      : "#1e293b";
                const sw = m === 0 ? 1.2 : 0.7;
                return (
                  <g key={`grid-${m}`}>
                    <line
                      x1={p}
                      y1={-halfSpanZ * pxPerMeter}
                      x2={p}
                      y2={halfSpanZ * pxPerMeter}
                      stroke={stroke}
                      strokeWidth={sw}
                    />
                    <line
                      x1={-halfSpanX * pxPerMeter}
                      y1={p}
                      x2={halfSpanX * pxPerMeter}
                      y2={p}
                      stroke={stroke}
                      strokeWidth={sw}
                    />
                  </g>
                );
              })}

            {/* Ghosted Reference From Other Storeys */}
            {ghostLevelNodes.map((gn) => {
              if (isWallNode2D(gn)) {
                const seg = getWallEndpoints2D(gn);
                return (
                  <line
                    key={`ghost-${gn.id}`}
                    x1={seg.ax * pxPerMeter}
                    y1={seg.az * pxPerMeter}
                    x2={seg.bx * pxPerMeter}
                    y2={seg.bz * pxPerMeter}
                    stroke="#64748b"
                    strokeWidth={Math.max(3, seg.thickness * pxPerMeter)}
                    strokeDasharray="4 4"
                    opacity={0.22}
                    pointerEvents="none"
                  />
                );
              }
              const dims = getNodeDimensions(gn);
              const tx = gn.transform?.translation?.x ?? 0;
              const tz = gn.transform?.translation?.z ?? 0;
              return (
                <rect
                  key={`ghost-${gn.id}`}
                  x={(tx - dims.width * 0.5) * pxPerMeter}
                  y={(tz - dims.depth * 0.5) * pxPerMeter}
                  width={dims.width * pxPerMeter}
                  height={dims.depth * pxPerMeter}
                  fill="none"
                  stroke="#64748b"
                  strokeDasharray="4 4"
                  opacity={0.2}
                  pointerEvents="none"
                />
              );
            })}

            {/* Floor / Room Slabs (Rectangular & Polygonal) */}
            {floorNodes.map((fn) => {
              const dims = getNodeDimensions(fn);
              const tx =
                livePreviewPos?.nodeId === fn.id
                  ? livePreviewPos.x
                  : fn.transform?.translation?.x ?? 0;
              const tz =
                livePreviewPos?.nodeId === fn.id
                  ? livePreviewPos.z
                  : fn.transform?.translation?.z ?? 0;
              const wPx = dims.width * pxPerMeter;
              const dPx = dims.depth * pxPerMeter;
              const cxPx = tx * pxPerMeter;
              const czPx = tz * pxPerMeter;
              const isSel = selectedNodeId === fn.id || selectedNodeIds.includes(fn.id);
              const rawPolyPts = Array.isArray(fn.parametricConfig?.polygonPoints)
                ? (fn.parametricConfig?.polygonPoints as Array<unknown>)
                : null;
              const polyPts: Point2D[] | null = rawPolyPts
                ? rawPolyPts
                    .map((pt) =>
                      Array.isArray(pt) && pt.length >= 2
                        ? { x: Number(pt[0]), z: Number(pt[1]) }
                        : pt && typeof pt === "object" && "x" in pt && "z" in pt
                          ? { x: Number((pt as Point2D).x), z: Number((pt as Point2D).z) }
                          : null
                    )
                    .filter((pt): pt is Point2D => pt !== null && Number.isFinite(pt.x) && Number.isFinite(pt.z))
                : null;
              const areaVal =
                typeof fn.metadata?.areaSqm === "number"
                  ? fn.metadata.areaSqm
                  : dims.width * dims.depth;
              const perimVal =
                typeof fn.metadata?.perimeterM === "number"
                  ? fn.metadata.perimeterM
                  : (dims.width + dims.depth) * 2;
              const areaLabel = formatFloorplanArea(areaVal, displayUnitSystem);
              const dimLabel = polyPts
                ? `${fn.name} · ${areaLabel} · P ${formatFloorplanLength(perimVal, displayUnitSystem)}`
                : `${fn.name !== "Room Floor Slab" && fn.name !== "Floor Slab" ? `${fn.name} · ` : ""}${dims.width.toFixed(1)}×${dims.depth.toFixed(1)}${unitShort} (${areaLabel})`;

              return (
                <g
                  key={fn.id}
                  data-testid={`plan2d-node-${fn.id}`}
                  onPointerDown={(ev) => {
                    ev.stopPropagation();
                    if (plan2dTool === "delete") {
                      void handleDeleteNodeWithSafety(fn);
                      return;
                    }
                    if (plan2dTool !== "select") return;
                    setSelectedNodeId(fn.id);
                    if (fn.locked || polyPts) return;
                    const pt = clientToWorld(ev.clientX, ev.clientY);
                    setDragState({
                      kind: "move_node",
                      startClientX: ev.clientX,
                      startClientY: ev.clientY,
                      startPanX: panCenterWorld.x,
                      startPanZ: panCenterWorld.z,
                      node: fn,
                      startX: pt.x,
                      startZ: pt.z,
                    });
                  }}
                  className={
                    plan2dTool === "delete"
                      ? "cursor-pointer"
                      : plan2dTool === "select"
                        ? "cursor-move"
                        : ""
                  }
                >
                  {polyPts && polyPts.length >= 3 ? (
                    <polygon
                      points={polyPts
                        .map((pt) => `${(tx + pt.x) * pxPerMeter},${(tz + pt.z) * pxPerMeter}`)
                        .join(" ")}
                      fill={
                        isSel
                          ? "rgba(56,189,248,0.16)"
                          : isLight
                            ? "rgba(226,232,240,0.65)"
                            : "rgba(30,41,59,0.55)"
                      }
                      stroke={isSel ? "#38bdf8" : isLight ? "#94a3b8" : "#475569"}
                      strokeWidth={isSel ? 2 : 1}
                      strokeDasharray={isSel ? undefined : "4 3"}
                    />
                  ) : (
                    <rect
                      x={cxPx - wPx * 0.5}
                      y={czPx - dPx * 0.5}
                      width={wPx}
                      height={dPx}
                      fill={
                        isSel
                          ? "rgba(56,189,248,0.16)"
                          : isLight
                            ? "rgba(226,232,240,0.65)"
                            : "rgba(30,41,59,0.55)"
                      }
                      stroke={isSel ? "#38bdf8" : isLight ? "#94a3b8" : "#475569"}
                      strokeWidth={isSel ? 2 : 1}
                      strokeDasharray={isSel ? undefined : "4 3"}
                    />
                  )}
                  <text
                    x={cxPx}
                    y={czPx}
                    textAnchor="middle"
                    dominantBaseline="central"
                    fontSize={10}
                    fontWeight={600}
                    fill={isLight ? "#334155" : "#94a3b8"}
                  >
                    {dimLabel}
                  </text>
                  {isSel && !fn.locked && !polyPts && (
                    <circle
                      cx={cxPx + wPx * 0.5}
                      cy={czPx + dPx * 0.5}
                      r={5}
                      fill="#38bdf8"
                      stroke="#ffffff"
                      strokeWidth={1.5}
                      className="cursor-nwse-resize"
                      onPointerDown={(ev) => {
                        ev.stopPropagation();
                        setDragState({
                          kind: "resize_corner",
                          startClientX: ev.clientX,
                          startClientY: ev.clientY,
                          startPanX: panCenterWorld.x,
                          startPanZ: panCenterWorld.z,
                          node: fn,
                          fixedPoint: {
                            x: tx - dims.width * 0.5,
                            z: tz - dims.depth * 0.5,
                          },
                          curX: tx + dims.width * 0.5,
                          curZ: tz + dims.depth * 0.5,
                        });
                      }}
                    />
                  )}
                </g>
              );
            })}

            {/* Parametric Walls + Carved Doors, Windows & Cased Pass-Through Openings */}
            {wallSegments.map((seg) => {
              const wallNode = wallNodes.find((w) => w.id === seg.nodeId);
              if (!wallNode) return null;
              const isPreviewingThis =
                dragState?.kind === "wall_endpoint" &&
                dragState.node?.id === seg.nodeId &&
                liveWallPreview;
              const ax = isPreviewingThis ? liveWallPreview!.ax : seg.ax;
              const az = isPreviewingThis ? liveWallPreview!.az : seg.az;
              const bx = isPreviewingThis ? liveWallPreview!.bx : seg.bx;
              const bz = isPreviewingThis ? liveWallPreview!.bz : seg.bz;
              const cx = (ax + bx) * 0.5;
              const cz = (az + bz) * 0.5;
              const len = Math.hypot(bx - ax, bz - az);
              const angleDeg = (Math.atan2(bz - az, bx - ax) * 180) / Math.PI;
              const lenPx = len * pxPerMeter;
              const thickPx = Math.max(6, seg.thickness * pxPerMeter);
              const isSel = selectedNodeId === seg.nodeId || selectedNodeIds.includes(seg.nodeId);
              const openings = Array.isArray(wallNode.parametricConfig?.openings)
                ? (wallNode.parametricConfig?.openings as Array<Record<string, unknown>>)
                : [];

              return (
                <g
                  key={seg.nodeId}
                  data-testid={`plan2d-wall-${seg.nodeId}`}
                  transform={`translate(${cx * pxPerMeter}, ${cz * pxPerMeter}) rotate(${angleDeg})`}
                  onPointerDown={async (ev) => {
                    if (plan2dTool === "delete") {
                      ev.stopPropagation();
                      await handleDeleteNodeWithSafety(wallNode);
                      return;
                    }
                    if (plan2dTool !== "select") return;
                    ev.stopPropagation();
                    setSelectedNodeId(seg.nodeId);
                    if (wallNode.locked) return;
                    const pt = clientToWorld(ev.clientX, ev.clientY);
                    setDragState({
                      kind: "move_node",
                      startClientX: ev.clientX,
                      startClientY: ev.clientY,
                      startPanX: panCenterWorld.x,
                      startPanZ: panCenterWorld.z,
                      node: wallNode,
                      startX: pt.x,
                      startZ: pt.z,
                    });
                  }}
                  className={
                    plan2dTool === "select"
                      ? "cursor-move"
                      : plan2dTool === "delete"
                        ? "cursor-pointer"
                        : ""
                  }
                >
                  <rect
                    x={-lenPx * 0.5}
                    y={-thickPx * 0.5}
                    width={lenPx}
                    height={thickPx}
                    fill={
                      pendingDeleteConfirmId === wallNode.id
                        ? "#ef4444"
                        : isSel
                          ? "#0ea5e9"
                          : isLight
                            ? "#1e293b"
                            : "#cbd5e1"
                    }
                    stroke={isSel ? "#38bdf8" : "#0f172a"}
                    strokeWidth={isSel ? 1.5 : 0.8}
                  />

                  {openings.map((op, idx) => {
                    const opType =
                      op.type === "door"
                        ? "door"
                        : op.type === "opening"
                          ? "opening"
                          : "window";
                    const xOffPx = Number(op.xOffset ?? 0) * pxPerMeter;
                    const opWPx = Math.max(8, Number(op.width ?? 1.0) * pxPerMeter);
                    const swingDir = String(op.openingDirection ?? "inward_right");
                    const swingSignY = swingDir.startsWith("outward") ? -1 : 1;
                    const hingeLeft = swingDir.endsWith("right");
                    const hingeX = hingeLeft
                      ? xOffPx - opWPx * 0.5
                      : xOffPx + opWPx * 0.5;
                    const latchX = hingeLeft
                      ? xOffPx + opWPx * 0.5
                      : xOffPx - opWPx * 0.5;
                    const baseY = swingSignY * thickPx * 0.5;
                    const swingY = swingSignY * (thickPx * 0.5 + opWPx);
                    return (
                      <g key={String(op.id ?? idx)}>
                        <rect
                          x={xOffPx - opWPx * 0.5}
                          y={-thickPx * 0.5 - 1}
                          width={opWPx}
                          height={thickPx + 2}
                          fill={isLight ? "#f8fafc" : "#090d14"}
                        />
                        {opType === "window" ? (
                          <line
                            x1={xOffPx - opWPx * 0.5}
                            y1={0}
                            x2={xOffPx + opWPx * 0.5}
                            y2={0}
                            stroke="#38bdf8"
                            strokeWidth={2.5}
                          />
                        ) : opType === "opening" ? (
                          <g>
                            <line
                              x1={xOffPx - opWPx * 0.5}
                              y1={-thickPx * 0.5}
                              x2={xOffPx - opWPx * 0.5}
                              y2={thickPx * 0.5}
                              stroke="#a855f7"
                              strokeWidth={2.5}
                            />
                            <line
                              x1={xOffPx + opWPx * 0.5}
                              y1={-thickPx * 0.5}
                              x2={xOffPx + opWPx * 0.5}
                              y2={thickPx * 0.5}
                              stroke="#a855f7"
                              strokeWidth={2.5}
                            />
                            <line
                              x1={xOffPx - opWPx * 0.5}
                              y1={0}
                              x2={xOffPx + opWPx * 0.5}
                              y2={0}
                              stroke="#a855f7"
                              strokeWidth={1}
                              strokeDasharray="3 2"
                            />
                          </g>
                        ) : (
                          <g>
                            <line
                              x1={hingeX}
                              y1={baseY}
                              x2={hingeX}
                              y2={swingY}
                              stroke="#f59e0b"
                              strokeWidth={2}
                            />
                            <path
                              d={`M ${hingeX} ${swingY} A ${opWPx} ${opWPx} 0 0 ${
                                swingSignY > 0 === hingeLeft ? 0 : 1
                              } ${latchX} ${baseY}`}
                              fill="none"
                              stroke="#f59e0b"
                              strokeWidth={1.2}
                              strokeDasharray="3 2"
                            />
                          </g>
                        )}
                      </g>
                    );
                  })}

                  <text
                    x={0}
                    y={-thickPx * 0.5 - 6}
                    textAnchor="middle"
                    fontSize={9}
                    fontWeight={600}
                    fill={isSel ? "#38bdf8" : isLight ? "#475569" : "#94a3b8"}
                  >
                    {formatFloorplanLength(len, displayUnitSystem)}
                  </text>
                </g>
              );
            })}

            {/* Selected Wall Endpoint Handles (A & B) */}
            {wallSegments.map((seg) => {
              const wallNode = wallNodes.find((w) => w.id === seg.nodeId);
              if (
                !wallNode ||
                wallNode.locked ||
                plan2dTool !== "select" ||
                selectedNodeId !== seg.nodeId
              ) {
                return null;
              }
              return (
                <g key={`handles-${seg.nodeId}`}>
                  {(
                    [
                      { key: "a" as const, x: seg.ax, z: seg.az, oppX: seg.bx, oppZ: seg.bz },
                      { key: "b" as const, x: seg.bx, z: seg.bz, oppX: seg.ax, oppZ: seg.az },
                    ] as const
                  ).map((h) => (
                    <circle
                      key={h.key}
                      data-testid={`plan2d-wall-handle-${h.key}`}
                      cx={h.x * pxPerMeter}
                      cy={h.z * pxPerMeter}
                      r={6}
                      fill="#38bdf8"
                      stroke="#ffffff"
                      strokeWidth={1.8}
                      className="cursor-pointer"
                      onPointerDown={(ev) => {
                        ev.stopPropagation();
                        setDragState({
                          kind: "wall_endpoint",
                          startClientX: ev.clientX,
                          startClientY: ev.clientY,
                          startPanX: panCenterWorld.x,
                          startPanZ: panCenterWorld.z,
                          node: wallNode,
                          endpointKey: h.key,
                          fixedPoint: { x: h.oppX, z: h.oppZ },
                          originalEndpoint: { x: h.x, z: h.z },
                          startWall: seg,
                        });
                      }}
                    />
                  ))}
                </g>
              );
            })}

            {/* Furniture, Stairs, Columns & Other 3D Object Footprints */}
            {objectNodes.map((obj) => {
              const dims = getNodeDimensions(obj);
              const tx =
                livePreviewPos?.nodeId === obj.id
                  ? livePreviewPos.x
                  : obj.transform?.translation?.x ?? 0;
              const tz =
                livePreviewPos?.nodeId === obj.id
                  ? livePreviewPos.z
                  : obj.transform?.translation?.z ?? 0;
              const yawDeg = (-getNodeYawRad(obj) * 180) / Math.PI;
              const wPx = Math.max(10, dims.width * pxPerMeter);
              const dPx = Math.max(10, dims.depth * pxPerMeter);
              const isSel = selectedNodeId === obj.id || selectedNodeIds.includes(obj.id);
              const slug = String(obj.metadata?.librarySlug ?? "");
              const isStair = slug === "arch.stairs" || obj.name.toLowerCase().includes("stair");
              const isColumn = slug === "arch.column" || obj.name.toLowerCase().includes("column");

              return (
                <g
                  key={obj.id}
                  data-testid={`plan2d-obj-${obj.id}`}
                  transform={`translate(${tx * pxPerMeter}, ${tz * pxPerMeter}) rotate(${yawDeg})`}
                  onPointerDown={async (ev) => {
                    if (plan2dTool === "delete") {
                      ev.stopPropagation();
                      await handleDeleteNodeWithSafety(obj);
                      return;
                    }
                    if (plan2dTool !== "select") return;
                    ev.stopPropagation();
                    setSelectedNodeId(obj.id);
                    if (obj.locked) return;
                    const pt = clientToWorld(ev.clientX, ev.clientY);
                    setDragState({
                      kind: "move_node",
                      startClientX: ev.clientX,
                      startClientY: ev.clientY,
                      startPanX: panCenterWorld.x,
                      startPanZ: panCenterWorld.z,
                      node: obj,
                      startX: pt.x,
                      startZ: pt.z,
                    });
                  }}
                  className={
                    plan2dTool === "select"
                      ? "cursor-move"
                      : plan2dTool === "delete"
                        ? "cursor-pointer"
                        : ""
                  }
                >
                  {isColumn ? (
                    <g>
                      <rect
                        x={-wPx * 0.5}
                        y={-dPx * 0.5}
                        width={wPx}
                        height={dPx}
                        fill={isSel ? "#0ea5e9" : "#64748b"}
                        stroke={isSel ? "#38bdf8" : "#0f172a"}
                        strokeWidth={1.5}
                      />
                      <line
                        x1={-wPx * 0.5}
                        y1={-dPx * 0.5}
                        x2={wPx * 0.5}
                        y2={dPx * 0.5}
                        stroke="#ffffff"
                        strokeWidth={1}
                      />
                    </g>
                  ) : (
                    <rect
                      x={-wPx * 0.5}
                      y={-dPx * 0.5}
                      width={wPx}
                      height={dPx}
                      rx={isStair ? 0 : 3}
                      fill={
                        isSel
                          ? "rgba(56,189,248,0.28)"
                          : isLight
                            ? "rgba(14,165,233,0.14)"
                            : "rgba(56,189,248,0.18)"
                      }
                      stroke={isSel ? "#0284c7" : "#38bdf8"}
                      strokeWidth={isSel ? 2 : 1.1}
                    />
                  )}
                  {isStair &&
                    Array.from({ length: 6 }).map((_, si) => {
                      const treadY = -dPx * 0.5 + ((si + 1) * dPx) / 7;
                      return (
                        <line
                          key={si}
                          x1={-wPx * 0.5}
                          y1={treadY}
                          x2={wPx * 0.5}
                          y2={treadY}
                          stroke="#38bdf8"
                          strokeWidth={1}
                        />
                      );
                    })}
                  <circle cx={0} cy={dPx * 0.5 - 3} r={2} fill="#38bdf8" />
                  <text
                    x={0}
                    y={0}
                    textAnchor="middle"
                    dominantBaseline="central"
                    fontSize={9}
                    fontWeight={600}
                    fill={isLight ? "#0f172a" : "#e2e8f0"}
                  >
                    {obj.name.slice(0, 14)}
                  </text>
                </g>
              );
            })}

            {/* Synchronized Plan Annotations */}
            {annotationNodes.map((ann) => {
              const ax = ann.transform?.translation?.x ?? 0;
              const az = ann.transform?.translation?.z ?? 0;
              return (
                <g
                  key={`ann-${ann.id}`}
                  transform={`translate(${ax * pxPerMeter}, ${az * pxPerMeter})`}
                  onPointerDown={async (ev) => {
                    if (plan2dTool === "delete") {
                      ev.stopPropagation();
                      await handleDeleteNodeWithSafety(ann);
                    }
                  }}
                >
                  <circle r={6} fill="#f97316" stroke="#ffffff" strokeWidth={1.5} />
                  <text
                    x={10}
                    y={3}
                    fontSize={10}
                    fontWeight={600}
                    fill="#f97316"
                  >
                    {ann.name}
                  </text>
                </g>
              );
            })}

            {/* Wall Chaining Preview Line */}
            {plan2dTool === "wall" && wallChainAnchor && chainHoverPt && !liveWallPreview && (
              <g pointerEvents="none">
                <line
                  x1={wallChainAnchor.x * pxPerMeter}
                  y1={wallChainAnchor.z * pxPerMeter}
                  x2={chainHoverPt.x * pxPerMeter}
                  y2={chainHoverPt.z * pxPerMeter}
                  stroke="#38bdf8"
                  strokeWidth={Math.max(4, plan2dWallThickness * pxPerMeter)}
                  strokeDasharray="6 4"
                  opacity={0.7}
                />
                <circle
                  cx={wallChainAnchor.x * pxPerMeter}
                  cy={wallChainAnchor.z * pxPerMeter}
                  r={5}
                  fill="#38bdf8"
                />
                <text
                  x={((wallChainAnchor.x + chainHoverPt.x) * 0.5) * pxPerMeter}
                  y={((wallChainAnchor.z + chainHoverPt.z) * 0.5) * pxPerMeter - 12}
                  textAnchor="middle"
                  fontSize={10}
                  fontWeight={700}
                  fill="#0284c7"
                >
                  {formatFloorplanLength(
                    Math.hypot(
                      chainHoverPt.x - wallChainAnchor.x,
                      chainHoverPt.z - wallChainAnchor.z
                    ),
                    displayUnitSystem
                  )}
                </text>
              </g>
            )}

            {/* Polygon Room Draft Preview */}
            {polygonDraft.length > 0 && (
              <g pointerEvents="none">
                <polyline
                  points={[
                    ...polygonDraft,
                    ...(chainHoverPt ? [chainHoverPt] : []),
                  ]
                    .map((p) => `${p.x * pxPerMeter},${p.z * pxPerMeter}`)
                    .join(" ")}
                  fill="rgba(56,189,248,0.14)"
                  stroke="#0ea5e9"
                  strokeWidth={2}
                />
                {polygonDraft.map((pt, idx) => (
                  <circle
                    key={`poly-pt-${idx}`}
                    cx={pt.x * pxPerMeter}
                    cy={pt.z * pxPerMeter}
                    r={idx === 0 && polygonDraft.length >= 3 ? 6 : 4}
                    fill={idx === 0 ? "#10b981" : "#38bdf8"}
                    stroke="#ffffff"
                    strokeWidth={1.2}
                  />
                ))}
              </g>
            )}

            {/* 2D Measurement Tool Overlay */}
            {measureDraft.length >= 1 && (
              <g pointerEvents="none">
                <circle
                  cx={measureDraft[0].x * pxPerMeter}
                  cy={measureDraft[0].z * pxPerMeter}
                  r={4.5}
                  fill="#10b981"
                />
                {measureDraft.length === 2 && (
                  <>
                    <line
                      x1={measureDraft[0].x * pxPerMeter}
                      y1={measureDraft[0].z * pxPerMeter}
                      x2={measureDraft[1].x * pxPerMeter}
                      y2={measureDraft[1].z * pxPerMeter}
                      stroke="#10b981"
                      strokeWidth={2}
                      strokeDasharray="4 3"
                    />
                    <circle
                      cx={measureDraft[1].x * pxPerMeter}
                      cy={measureDraft[1].z * pxPerMeter}
                      r={4.5}
                      fill="#10b981"
                    />
                    <text
                      x={((measureDraft[0].x + measureDraft[1].x) * 0.5) * pxPerMeter}
                      y={((measureDraft[0].z + measureDraft[1].z) * 0.5) * pxPerMeter - 10}
                      textAnchor="middle"
                      fontSize={11}
                      fontWeight={700}
                      fill="#10b981"
                    >
                      {formatFloorplanLength(
                        Math.hypot(
                          measureDraft[1].x - measureDraft[0].x,
                          measureDraft[1].z - measureDraft[0].z
                        ),
                        displayUnitSystem
                      )}
                    </text>
                  </>
                )}
              </g>
            )}

            {/* Active Wall Draw Preview */}
            {liveWallPreview && (
              <g pointerEvents="none">
                <line
                  x1={liveWallPreview.ax * pxPerMeter}
                  y1={liveWallPreview.az * pxPerMeter}
                  x2={liveWallPreview.bx * pxPerMeter}
                  y2={liveWallPreview.bz * pxPerMeter}
                  stroke="#38bdf8"
                  strokeWidth={Math.max(4, plan2dWallThickness * pxPerMeter)}
                  strokeLinecap="square"
                  opacity={0.75}
                />
                <text
                  x={((liveWallPreview.ax + liveWallPreview.bx) * 0.5) * pxPerMeter}
                  y={((liveWallPreview.az + liveWallPreview.bz) * 0.5) * pxPerMeter - 12}
                  textAnchor="middle"
                  fontSize={11}
                  fontWeight={700}
                  fill="#0284c7"
                >
                  {formatFloorplanLength(liveWallPreview.length, displayUnitSystem)}
                </text>
              </g>
            )}

            {/* Active Room Rectangle Preview */}
            {liveRoomPreview && (
              <g pointerEvents="none">
                <rect
                  x={liveRoomPreview.minX * pxPerMeter}
                  y={liveRoomPreview.minZ * pxPerMeter}
                  width={(liveRoomPreview.maxX - liveRoomPreview.minX) * pxPerMeter}
                  height={(liveRoomPreview.maxZ - liveRoomPreview.minZ) * pxPerMeter}
                  fill="rgba(56,189,248,0.18)"
                  stroke="#0284c7"
                  strokeWidth={2}
                  strokeDasharray="5 3"
                />
                <text
                  x={((liveRoomPreview.minX + liveRoomPreview.maxX) * 0.5) * pxPerMeter}
                  y={((liveRoomPreview.minZ + liveRoomPreview.maxZ) * 0.5) * pxPerMeter}
                  textAnchor="middle"
                  fontSize={11}
                  fontWeight={700}
                  fill="#0284c7"
                >
                  {(liveRoomPreview.maxX - liveRoomPreview.minX).toFixed(1)} ×{" "}
                  {(liveRoomPreview.maxZ - liveRoomPreview.minZ).toFixed(1)} {unitShort}
                </text>
              </g>
            )}

            {/* Hover Door / Window / Opening Snap Preview */}
            {hoverOpeningPreview && (
              <g pointerEvents="none">
                <circle
                  cx={hoverOpeningPreview.worldX * pxPerMeter}
                  cy={hoverOpeningPreview.worldZ * pxPerMeter}
                  r={7}
                  fill={
                    hoverOpeningPreview.type === "door"
                      ? "#f59e0b"
                      : hoverOpeningPreview.type === "opening"
                        ? "#a855f7"
                        : "#38bdf8"
                  }
                  opacity={0.85}
                />
              </g>
            )}
          </g>
        </svg>

        {/* Scale Bar & Live Status HUD */}
        <div className="pointer-events-none absolute bottom-2 left-2 flex items-center gap-2.5 rounded border border-stark-border bg-stark-panel/90 px-2.5 py-1 font-mono text-[10px] text-stark-muted">
          <div className="flex items-center gap-1.5">
            <div
              className="h-1.5 border-b-2 border-l-2 border-r-2 border-stark-accent"
              style={{ width: `${pxPerMeter}px` }}
            />
            <span>{displayUnitSystem === "imperial" ? "3' 3\"" : "1.0m"}</span>
          </div>
          <span>·</span>
          <span>
            {activeFloorDef.name} · Alt: {altSnapOverride ? "Snaps PAUSED" : snapEnabled ? "Snaps ON" : "Snaps OFF"}
          </span>
        </div>
      </div>
    </div>
  );
}
