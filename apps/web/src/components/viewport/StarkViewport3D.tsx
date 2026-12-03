"use client";

import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { GizmoHelper, GizmoViewport } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import type { SceneNode } from "@stark/scene-schema";
import type {
  CameraPoseRecord,
  LengthUnit,
  Representation,
  ScaleStatus,
} from "@stark/shared-types";
import {
  Crop,
  EyeOff,
  FlipHorizontal2,
  History,
  Layers,
  MessageSquarePlus,
  Ruler,
  Scissors,
  Trash2,
  X,
} from "lucide-react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

import { nodeToPasteSnapshot } from "@/lib/api";
import { formatUnitShort } from "@/components/projects/project-meta";
import { Badge, Button } from "@/components/ui";
import {
  useAlignDistributeNodesMutation,
  useApplyMaterialMutation,
  useBatchTransformNodesMutation,
  useCreateAnnotationMutation,
  useDeleteSceneNodeMutation,
  useDuplicateSceneNodeMutation,
  useExecuteBooleanCsgMutation,
  useGeometryEditMutation,
  useGroupSceneNodesMutation,
  useInstantiateLibraryAssetMutation,
  usePasteSceneNodesMutation,
  useProjectCommentsQuery,
  useUngroupSceneNodeMutation,
  useUpdateNodeParametersMutation,
  useUpdateSceneNodeMutation,
} from "@/lib/queries";
import {
  sendPresenceHeartbeat,
  type PresenceParticipantItem,
} from "@/lib/api";
import {
  useWorkspaceStore,
  type FloorLevelDefinition,
  type PendingPlacementAsset,
  type PlacementSurfaceMode,
  type RepresentationFilter,
  type ViewportAppearance,
  type ViewportViewingMode,
} from "@/stores/workspace-store";
import { useThemeStore } from "@/stores/theme-store";
import { CameraAxisSliders } from "./CameraAxisSliders";
import { CameraFrustums } from "./CameraFrustums";
import { CameraRig } from "./CameraRig";
import {
  DirectTransformHandles,
  type LiveTransformDiagnostics,
  type ScreenAnchorInfo,
} from "./DirectTransformHandles";
import { FloatingSelectionBar } from "./FloatingSelectionBar";
import { FloorPlan2DEditor, ViewportViewModeSwitch } from "./FloorPlan2DEditor";
import { GaussianSplatObject } from "./GaussianSplatObject";
import { buildNodeResizePayload } from "./manipulation-math";
import { MeshObject } from "./MeshObject";
import { PlacementGhost3D, type PlacementResult } from "./PlacementGhost3D";
import { PointCloudObject } from "./PointCloudObject";
import { registerLiveSceneObject } from "./spatial-data";
import { SpatialGraphObject } from "./SpatialGraphObject";
import {
  AIProposalPreview3D,
  AnnotationMarker3D,
  ClipPlaneVisual,
  CollaboratorCursors3D,
  CommentPins3D,
  computeMeasureReadout,
  MultiObjectPivotGizmo,
  ViewportMeasurements3D,
  ViewportOctreePickerBridge,
  ViewportRulers3D,
  WorkplaneVisual3D,
  type ViewportPickApi,
} from "./ViewportEditOverlays";
import { ViewportOnboardingOverlay } from "./ViewportOnboardingOverlay";
import {
  buildThreeClipPlanes,
  type RegisteredPointCloud,
} from "./viewport-registry";

interface StarkViewport3DProps {
  projectId: string;
  projectName: string;
  sceneName: string;
  unitSystem: LengthUnit;
  scaleStatus?: ScaleStatus;
  nodes: SceneNode[];
  representations: Representation[];
  assetCount: number;
  onOpenAssets: () => void;
  onOpenReconstruct: () => void;
  onOpenElements?: () => void;
  onOpenTemplates?: () => void;
  onOpenAI?: () => void;
  onQuickAddShape?: () => void;
  onQuickAddWall?: () => void;
}

interface CloudStats {
  nodeId: string;
  totalVertices: number;
  renderedVertices: number;
  downsampledByBudget: boolean;
  hasConfidenceScalar: boolean;
}

interface ViewportPerfMetrics {
  fps: number;
  drawCalls: number;
  triangles: number;
  geometries: number;
  textures: number;
  cameraPos?: { x: number; y: number; z: number };
}

const ViewportTelemetryCollector = memo(function ViewportTelemetryCollector({
  onMetrics,
}: {
  onMetrics: (m: ViewportPerfMetrics) => void;
}) {
  const { gl, camera } = useThree();
  const framesRef = useRef(0);
  const elapsedRef = useRef(0);

  useFrame((_state, delta) => {
    const camPos = {
      x: Number(camera.position.x.toFixed(4)),
      y: Number(camera.position.y.toFixed(4)),
      z: Number(camera.position.z.toFixed(4)),
    };
    if (typeof window !== "undefined") {
      const w = window as unknown as {
        __STARK_VIEWPORT_METRICS__?: ViewportPerfMetrics;
      };
      w.__STARK_VIEWPORT_METRICS__ = {
        fps: w.__STARK_VIEWPORT_METRICS__?.fps ?? 0,
        drawCalls: gl.info.render.calls,
        triangles: gl.info.render.triangles,
        geometries: gl.info.memory.geometries,
        textures: gl.info.memory.textures,
        cameraPos: camPos,
      };
    }

    framesRef.current += 1;
    elapsedRef.current += delta;
    if (elapsedRef.current >= 0.65) {
      const fps = Math.round(framesRef.current / elapsedRef.current);
      const metrics: ViewportPerfMetrics = {
        fps,
        drawCalls: gl.info.render.calls,
        triangles: gl.info.render.triangles,
        geometries: gl.info.memory.geometries,
        textures: gl.info.memory.textures,
        cameraPos: camPos,
      };
      framesRef.current = 0;
      elapsedRef.current = 0;
      if (typeof window !== "undefined") {
        (window as unknown as Record<string, unknown>).__STARK_VIEWPORT_METRICS__ = metrics;
      }
      onMetrics(metrics);
    }
  });

  return null;
});

function PbrEnvironmentLighting({ enabled }: { enabled: boolean }) {
  const { gl, scene } = useThree();
  useEffect(() => {
    if (!enabled) {
      scene.environment = null;
      return;
    }
    const pmrem = new THREE.PMREMGenerator(gl);
    pmrem.compileEquirectangularShader();
    const roomEnv = new RoomEnvironment();
    const envTarget = pmrem.fromScene(roomEnv, 0.04);
    scene.environment = envTarget.texture;
    return () => {
      scene.environment = null;
      envTarget.dispose();
      roomEnv.dispose();
      pmrem.dispose();
    };
  }, [gl, scene, enabled]);
  return null;
}

function SceneNodeGroupWrapper({
  node,
  onRegisterNodeGroup,
  children,
}: {
  node: SceneNode;
  onRegisterNodeGroup: (nodeId: string, group: THREE.Group | null) => void;
  children: ReactNode;
}) {
  const localRef = useRef<THREE.Group | null>(null);
  const pos = node.transform?.translation ?? { x: 0, y: 0, z: 0 };
  const rot = node.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 };
  const scl = node.transform?.scale ?? { x: 1, y: 1, z: 1 };

  // Explicitly force-sync live Three.js transform props whenever transform or regenerated GLB updates
  // (prevents R3F prop-diff staleness from compounding preview scale onto regenerated meshes).
  useLayoutEffect(() => {
    const grp = localRef.current;
    if (!grp) return;
    grp.position.set(pos.x, pos.y, pos.z);
    grp.quaternion.set(rot.x, rot.y, rot.z, rot.w);
    grp.scale.set(scl.x, scl.y, scl.z);
    grp.updateMatrixWorld(true);
  }, [
    pos.x,
    pos.y,
    pos.z,
    rot.x,
    rot.y,
    rot.z,
    rot.w,
    scl.x,
    scl.y,
    scl.z,
    node.representationId,
    node.parametricConfig,
  ]);

  return (
    <group
      ref={(el) => {
        localRef.current = el;
        onRegisterNodeGroup(node.id, el);
      }}
      userData={{ starkNodeId: node.id }}
      position={[pos.x, pos.y, pos.z]}
      quaternion={[rot.x, rot.y, rot.z, rot.w]}
      scale={[scl.x, scl.y, scl.z]}
    >
      {children}
    </group>
  );
}

function SceneNodeTreeRenderer({
  projectId,
  parentId,
  nodesByParent,
  repMap,
  parentVisible,
  selectedNodeId,
  selectedNodeIds,
  representationFilter,
  viewingMode,
  viewportAppearance,
  hasMeshRepresentation,
  hasComponentNodes,
  hasSplatRepresentation,
  showBoundingBoxes,
  showCameras,
  floorLevels,
  clippingPlanes,
  onSelectNode,
  onCloudStats,
  onRegisterCloud,
  onRegisterNodeGroup,
  onPickSurfacePoint,
  onGeometryLoaded,
}: {
  projectId: string;
  parentId: string | null;
  nodesByParent: Map<string | null, SceneNode[]>;
  repMap: Map<string, Representation>;
  parentVisible: boolean;
  selectedNodeId: string | null;
  selectedNodeIds: string[];
  representationFilter: RepresentationFilter;
  viewingMode: ViewportViewingMode;
  viewportAppearance: ViewportAppearance;
  hasMeshRepresentation: boolean;
  hasComponentNodes: boolean;
  hasSplatRepresentation: boolean;
  showBoundingBoxes: boolean;
  showCameras: boolean;
  floorLevels: FloorLevelDefinition[];
  clippingPlanes: THREE.Plane[];
  onSelectNode: (id: string, additive?: boolean) => void;
  onCloudStats: (stats: CloudStats) => void;
  onRegisterCloud: (entry: RegisteredPointCloud | null, nodeId: string) => void;
  onRegisterNodeGroup: (nodeId: string, group: THREE.Group | null) => void;
  onPickSurfacePoint: (point: [number, number, number], nodeId: string) => void;
  onGeometryLoaded: (nodeId: string) => void;
}) {
  const children = nodesByParent.get(parentId) ?? [];

  return (
    <>
      {children.map((node) => {
        const rep = node.representationId
          ? repMap.get(node.representationId)
          : undefined;
        const isFilteredKind =
          rep !== undefined && representationFilter === rep.kind;

        const semanticLabels = Array.isArray(node.metadata?.semanticLabels)
          ? (node.metadata.semanticLabels as string[])
          : [];
        const isAiDesign =
          semanticLabels.includes("ai_design") ||
          Boolean(node.metadata?.proceduralSpec);
        const isExtractedComp = Boolean(node.metadata?.isExtractedComponent);
        const isParametric =
          Boolean(node.metadata?.parametricComponent) ||
          Boolean(node.metadata?.componentType) ||
          Boolean(node.assetDefinitionId);
        const isEditedOrManualComp =
          Boolean(node.metadata?.manuallyCorrected) ||
          node.metadata?.sourceEvidence === "manual_parametric";
        const isUnifiedMesh = Boolean(node.metadata?.isUnifiedBuildingMesh);

        const isMeshMode =
          viewportAppearance === "high_graphics" ||
          viewportAppearance === "low_graphics" ||
          viewportAppearance === "sketch_3d" ||
          viewportAppearance === "wireframe";

        let appearanceVisible = node.visible;
        if (representationFilter === "all") {
          if (viewingMode === "component") {
            if (node.nodeType === "mesh") {
              if (isExtractedComp || isParametric || isAiDesign) {
                appearanceVisible = node.visible;
              } else if (isUnifiedMesh && hasComponentNodes) {
                appearanceVisible = false;
              } else {
                appearanceVisible = node.visible;
              }
            } else if (
              node.nodeType === "point_cloud" ||
              node.nodeType === "gaussian_splat" ||
              node.nodeType === "spatial_graph"
            ) {
              appearanceVisible = false;
            }
          } else if (viewingMode === "point_cloud" || viewportAppearance === "dots") {
            if (node.nodeType === "point_cloud") {
              appearanceVisible = true;
            } else if (
              node.nodeType === "gaussian_splat" ||
              node.nodeType === "spatial_graph"
            ) {
              appearanceVisible = false;
            } else if (node.nodeType === "mesh") {
              appearanceVisible = isAiDesign && node.visible;
            }
          } else if (viewportAppearance === "splat") {
            if (node.nodeType === "gaussian_splat") {
              appearanceVisible = true;
            } else if (node.nodeType === "mesh") {
              appearanceVisible = isAiDesign && node.visible;
            } else if (node.nodeType === "point_cloud") {
              appearanceVisible = !hasSplatRepresentation && node.visible;
            } else if (node.nodeType === "spatial_graph") {
              appearanceVisible = false;
            }
          } else if (viewingMode === "game" || viewingMode === "edit" || isMeshMode) {
            if (node.nodeType === "mesh") {
              if (isExtractedComp) {
                appearanceVisible = isEditedOrManualComp && node.visible;
              } else {
                appearanceVisible = isAiDesign || isParametric ? node.visible : node.visible || !hasComponentNodes;
              }
            } else if (node.nodeType === "point_cloud") {
              appearanceVisible = !hasMeshRepresentation && node.visible;
            } else if (node.nodeType === "gaussian_splat") {
              appearanceVisible = false;
            } else if (node.nodeType === "spatial_graph") {
              appearanceVisible = viewportAppearance === "wireframe";
            }
          }
        }

        const nodeFloorLevel =
          typeof node.metadata?.floorLevel === "number"
            ? node.metadata.floorLevel
            : typeof node.metadata?.elevation === "number"
              ? Math.round(Number(node.metadata.elevation) / 3.0)
              : null;
        const matchedFloor =
          nodeFloorLevel !== null
            ? floorLevels.find((f) => f.level === nodeFloorLevel)
            : undefined;
        const floorLevelVisible = matchedFloor ? matchedFloor.visible : true;

        const effectiveVisible =
          parentVisible &&
          floorLevelVisible &&
          (appearanceVisible || isFilteredKind);
        const isSelected =
          selectedNodeId === node.id || selectedNodeIds.includes(node.id);

        const showThisPointCloud =
          node.nodeType === "point_cloud" &&
          (representationFilter === "all" ||
            representationFilter === "point_cloud");

        const showThisMesh =
          node.nodeType === "mesh" &&
          (representationFilter === "all" ||
            representationFilter === "triangle_mesh");

        const showThisSpatialGraph =
          node.nodeType === "spatial_graph" &&
          (representationFilter === "all" ||
            representationFilter === "spatial_graph");

        const showThisGaussianSplat =
          node.nodeType === "gaussian_splat" &&
          (representationFilter === "all" ||
            representationFilter === "gaussian_splat");

        const cameraPoses =
          node.nodeType === "camera" &&
            Array.isArray(node.metadata?.cameraPoses)
            ? (node.metadata.cameraPoses as CameraPoseRecord[])
            : [];

        const hiddenPointIndices = Array.isArray(
          node.metadata?.hiddenPointIndices
        )
          ? (node.metadata.hiddenPointIndices as number[])
          : [];

        return (
          <SceneNodeGroupWrapper
            key={node.id}
            node={node}
            onRegisterNodeGroup={onRegisterNodeGroup}
          >
            {rep && showThisPointCloud && (
              <PointCloudObject
                projectId={projectId}
                representationId={rep.id}
                nodeId={node.id}
                visible={effectiveVisible}
                isSelected={isSelected}
                showBoundingBox={showBoundingBoxes}
                hiddenPointIndices={hiddenPointIndices}
                clippingPlanes={clippingPlanes}
                onSelect={onSelectNode}
                onStatsLoaded={onCloudStats}
                onRegisterCloud={onRegisterCloud}
              />
            )}

            {rep && showThisMesh && (
              <MeshObject
                projectId={projectId}
                representationId={rep.id}
                format={rep.format}
                nodeId={node.id}
                visible={effectiveVisible}
                isSelected={isSelected}
                showBoundingBox={showBoundingBoxes}
                clippingPlanes={clippingPlanes}
                materialOverrides={
                  (node.materialOverrides as Record<string, unknown> | null) ??
                  null
                }
                onSelect={onSelectNode}
                onPickSurfacePoint={onPickSurfacePoint}
                onGeometryLoaded={onGeometryLoaded}
              />
            )}

            {rep && showThisSpatialGraph && (
              <SpatialGraphObject
                projectId={projectId}
                representationId={rep.id}
                nodeId={node.id}
                visible={effectiveVisible}
                isSelected={isSelected}
                showBoundingBox={showBoundingBoxes}
                clippingPlanes={clippingPlanes}
                onSelect={onSelectNode}
              />
            )}

            {rep && showThisGaussianSplat && (
              <GaussianSplatObject
                projectId={projectId}
                representationId={rep.id}
                format={rep.format}
                nodeId={node.id}
                visible={effectiveVisible}
                isSelected={isSelected}
                showBoundingBox={showBoundingBoxes}
                onSelect={onSelectNode}
              />
            )}

            {node.nodeType === "camera" && cameraPoses.length > 0 && (
              <CameraFrustums
                poses={cameraPoses}
                visible={effectiveVisible && showCameras}
              />
            )}

            {node.nodeType === "annotation" && effectiveVisible && (
              <AnnotationMarker3D
                node={node}
                isSelected={isSelected}
                onSelect={onSelectNode}
              />
            )}

            <SceneNodeTreeRenderer
              projectId={projectId}
              parentId={node.id}
              nodesByParent={nodesByParent}
              repMap={repMap}
              parentVisible={effectiveVisible}
              selectedNodeId={selectedNodeId}
              selectedNodeIds={selectedNodeIds}
              representationFilter={representationFilter}
              viewingMode={viewingMode}
              viewportAppearance={viewportAppearance}
              hasMeshRepresentation={hasMeshRepresentation}
              hasComponentNodes={hasComponentNodes}
              hasSplatRepresentation={hasSplatRepresentation}
              showBoundingBoxes={showBoundingBoxes}
              showCameras={showCameras}
              floorLevels={floorLevels}
              clippingPlanes={clippingPlanes}
              onSelectNode={onSelectNode}
              onCloudStats={onCloudStats}
              onRegisterCloud={onRegisterCloud}
              onRegisterNodeGroup={onRegisterNodeGroup}
              onPickSurfacePoint={onPickSurfacePoint}
              onGeometryLoaded={onGeometryLoaded}
            />
          </SceneNodeGroupWrapper>
        );
      })}
    </>
  );
}

export function StarkViewport3D({
  projectId,
  projectName,
  sceneName,
  unitSystem,
  scaleStatus = "arbitrary",
  nodes,
  representations,
  assetCount,
  onOpenAssets,
  onOpenReconstruct,
  onOpenElements,
  onOpenTemplates,
  onOpenAI,
  onQuickAddShape,
  onQuickAddWall,
}: StarkViewport3DProps) {
  const {
    interactionMode,
    viewportViewMode,
    activeTool,
    showGrid,
    showAxes,
    showBoundingBoxes,
    showCameras,
    cameraMode,
    viewingMode,
    setViewingMode,
    viewportAppearance,
    setViewportAppearance,
    representationFilter,
    selectedNodeId,
    selectedNodeIds,
    pendingPlacementAsset,
    draggedMaterialPreview,
    pendingDragMaterialMeta,
    placementSurfaceMode,
    modelLodLevel,
    snapEnabled,
    surfaceSnapEnabled,
    showInteractionDiagnostics,
    setSelectedNodeId,
    setSelectedNodeIds,
    toggleSelectNodeId,
    setClipboardSnapshots,
    clipboardNodeIds,
    clipboardSnapshots,
    setPendingPlacementAsset,
    setDraggedMaterialPreview,
    setPendingDragMaterialMeta,
    rotatePendingPlacement,
    setPlacementSurfaceMode,
    setSnapEnabled,
    setSurfaceSnapEnabled,
    triggerCameraCommand,
    selectedPointIndices,
    previousPointIndices,
    selectionPointCloudNodeId,
    selectRegionRadius,
    setPointSelection,
    invertPointSelection,
    clearPointSelection,
    restorePreviousPointSelection,
    clipPlane,
    setClipPlane,
    measureMode,
    measurePoints,
    setMeasureMode,
    addMeasurePoint,
    clearMeasurePoints,
    pendingAnnotationPos,
    setPendingAnnotationPos,
    floorLevels,
    setSaveStatus,
  } = useWorkspaceStore();

  const updateNodeMutation = useUpdateSceneNodeMutation(projectId);
  const updateParamsMutation = useUpdateNodeParametersMutation(projectId);
  const instantiateLibraryMutation = useInstantiateLibraryAssetMutation(projectId);
  const duplicateNodeMutation = useDuplicateSceneNodeMutation(projectId);
  const pasteNodesMutation = usePasteSceneNodesMutation(projectId);
  const deleteNodeMutation = useDeleteSceneNodeMutation(projectId);
  const groupNodesMutation = useGroupSceneNodesMutation(projectId);
  const ungroupNodeMutation = useUngroupSceneNodeMutation(projectId);
  const batchTransformMutation = useBatchTransformNodesMutation(projectId);
  const alignNodesMutation = useAlignDistributeNodesMutation(projectId);
  const booleanCsgMutation = useExecuteBooleanCsgMutation(projectId);
  const commentsQuery = useProjectCommentsQuery(projectId);
  const applyMaterialMutation = useApplyMaterialMutation(projectId);
  const geometryEditMutation = useGeometryEditMutation(projectId);
  const createAnnotationMutation = useCreateAnnotationMutation(projectId);

  const [presenceParticipants, setPresenceParticipants] = useState<
    PresenceParticipantItem[]
  >([]);

  useEffect(() => {
    let active = true;
    const pulse = () => {
      void sendPresenceHeartbeat(projectId, { selectedNodeIds })
        .then((rows) => {
          if (active) setPresenceParticipants(rows);
        })
        .catch(() => {
          // Best-effort collaborator presence heartbeat
        });
    };
    pulse();
    const id = window.setInterval(pulse, 15_000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [projectId, selectedNodeIds]);

  const theme = useThemeStore((s) => s.theme);
  const [webglSupported, setWebglSupported] = useState<boolean>(true);
  const [statsByNode, setStatsByNode] = useState<Record<string, CloudStats>>({});

  useEffect(() => {
    try {
      const testCanvas = document.createElement("canvas");
      const gl =
        testCanvas.getContext("webgl2") ||
        testCanvas.getContext("webgl") ||
        testCanvas.getContext("experimental-webgl");
      setWebglSupported(Boolean(gl));
    } catch {
      setWebglSupported(false);
    }
  }, []);
  const [perfMetrics, setPerfMetrics] = useState<ViewportPerfMetrics | null>(null);
  const [selectedGroupObj, setSelectedGroupObj] = useState<THREE.Group | null>(
    null
  );
  const [geometryRevision, setGeometryRevision] = useState(0);
  const [liveDiagnostics, setLiveDiagnostics] =
    useState<LiveTransformDiagnostics | null>(null);
  const handleGeometryLoaded = useCallback(() => {
    setGeometryRevision((rev) => rev + 1);
  }, []);
  const [annLabel, setAnnLabel] = useState("");
  const [annNote, setAnnNote] = useState("");
  const [placeX, setPlaceX] = useState("0");
  const [placeY, setPlaceY] = useState("0.5");
  const [placeZ, setPlaceZ] = useState("0");
  const [contextMenu, setContextMenu] = useState<{
    x: number;
    y: number;
  } | null>(null);

  // Marquee drag state & Drag/Placement cursor refs
  const containerRef = useRef<HTMLDivElement | null>(null);
  const pickApiRef = useRef<ViewportPickApi | null>(null);
  const pointerDownXYRef = useRef<[number, number] | null>(null);
  const placementPointerRef = useRef<[number, number] | null>(null);
  const latestPlacementRef = useRef<PlacementResult | null>(null);
  const computeDropPlacementRef = useRef<
    ((cx: number, cy: number, dims: { width: number; height: number; depth: number }) => PlacementResult) | null
  >(null);
  const [selectionAnchor, setSelectionAnchor] = useState<ScreenAnchorInfo | null>(null);
  const [viewportDims, setViewportDims] = useState<{ w: number; h: number }>({
    w: 960,
    h: 640,
  });

  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const obs = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (rect) {
        setViewportDims({ w: Math.round(rect.width), h: Math.round(rect.height) });
      }
    });
    obs.observe(el);
    return () => obs.disconnect();
  }, []);
  const cloudRegistryRef = useRef<Map<string, RegisteredPointCloud>>(new Map());
  const nodeGroupMapRef = useRef<Map<string, THREE.Group>>(new Map());

  const [marquee, setMarquee] = useState<{
    active: boolean;
    startLocal: [number, number];
    endLocal: [number, number];
    startClient: [number, number];
    endClient: [number, number];
    lassoLocal: [number, number][];
    lassoClient: [number, number][];
  } | null>(null);

  const handleCloudStats = useCallback((stats: CloudStats) => {
    setStatsByNode((prev) => ({ ...prev, [stats.nodeId]: stats }));
  }, []);

  const handleRegisterCloud = useCallback(
    (entry: RegisteredPointCloud | null, nodeId: string) => {
      if (entry) {
        cloudRegistryRef.current.set(nodeId, entry);
      } else {
        cloudRegistryRef.current.delete(nodeId);
      }
    },
    []
  );

  const handleRegisterNodeGroup = useCallback(
    (nodeId: string, group: THREE.Group | null) => {
      registerLiveSceneObject(nodeId, group);
      if (group) {
        nodeGroupMapRef.current.set(nodeId, group);
        if (nodeId === selectedNodeId) {
          setSelectedGroupObj(group);
        }
      } else {
        nodeGroupMapRef.current.delete(nodeId);
        if (nodeId === selectedNodeId) {
          setSelectedGroupObj(null);
        }
      }
    },
    [selectedNodeId]
  );

  const handleSelectNode = useCallback(
    (nodeId: string | null, additive = false) => {
      if (nodeId && additive) {
        toggleSelectNodeId(nodeId);
      } else {
        setSelectedNodeId(nodeId);
      }
      setSelectedGroupObj(
        nodeId ? (nodeGroupMapRef.current.get(nodeId) ?? null) : null
      );
    },
    [setSelectedNodeId, toggleSelectNodeId]
  );

  const selectedNodesList = useMemo(
    () =>
      nodes.filter(
        (n) => n.id === selectedNodeId || selectedNodeIds.includes(n.id)
      ),
    [nodes, selectedNodeId, selectedNodeIds]
  );

  const placingInFlightRef = useRef(false);

  const commitPlaceAsset = useCallback(
    async (
      asset: PendingPlacementAsset,
      pos: { x: number; y: number; z: number },
      rotDeg: { x: number; y: number; z: number } = { x: 0, y: 0, z: 0 }
    ) => {
      if (placingInFlightRef.current) return;
      placingInFlightRef.current = true;
      setPendingPlacementAsset(null);
      setSaveStatus("saving");
      try {
        const res = await instantiateLibraryMutation.mutateAsync({
          assetId: asset.assetId,
          variantId: asset.variantId,
          lod: modelLodLevel,
          position: pos,
          rotationDeg: rotDeg,
        });
        setSelectedNodeId(res.insertedNodeId);
        setSaveStatus("saved");
      } catch (err) {
        setSaveStatus(
          "save_failed",
          err instanceof Error ? err.message : "Placement failed"
        );
      } finally {
        placingInFlightRef.current = false;
      }
    },
    [
      instantiateLibraryMutation,
      modelLodLevel,
      setPendingPlacementAsset,
      setSaveStatus,
      setSelectedNodeId,
    ]
  );

  const restoreGroupTransformFromNode = useCallback(
    (nodeId: string) => {
      const target = nodes.find((n) => n.id === nodeId);
      const grp = nodeGroupMapRef.current.get(nodeId);
      if (!target || !grp) return;
      const t = target.transform?.translation ?? { x: 0, y: 0, z: 0 };
      const r = target.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 };
      const s = target.transform?.scale ?? { x: 1, y: 1, z: 1 };
      grp.position.set(t.x, t.y, t.z);
      grp.quaternion.set(r.x, r.y, r.z, r.w);
      grp.scale.set(s.x, s.y, s.z);
      grp.updateMatrixWorld(true);
    },
    [nodes]
  );

  const handleCommitResize = useCallback(
    async (
      node: SceneNode,
      nextDims: { width: number; height: number; depth: number },
      nextTranslation?: { x: number; y: number; z: number }
    ) => {
      setSaveStatus("saving");
      try {
        const payload = buildNodeResizePayload(node, nextDims, nextTranslation);
        if (payload.mode === "parametric") {
          const baseTransform = node.transform ?? {
            translation: { x: 0, y: 0, z: 0 },
            rotation: { x: 0, y: 0, z: 0, w: 1 },
            scale: { x: 1, y: 1, z: 1 },
          };
          await updateParamsMutation.mutateAsync({
            nodeId: node.id,
            input: {
              parametricConfig: payload.parametricConfig,
              // Commit any opposite-corner translation shift + reset scale=1 atomically in 1 Undo step
              transform: {
                translation: nextTranslation ?? baseTransform.translation,
                rotation: baseTransform.rotation,
                scale: { x: 1, y: 1, z: 1 },
              },
            },
          });
          setSaveStatus("saved");
          return;
        }

        await updateNodeMutation.mutateAsync({
          nodeId: node.id,
          input: {
            transform: {
              ...(node.transform ?? {
                translation: { x: 0, y: 0, z: 0 },
                rotation: { x: 0, y: 0, z: 0, w: 1 },
              }),
              ...(payload.translation ? { translation: payload.translation } : {}),
              scale: payload.scale,
            },
          },
        });
        setSaveStatus("saved");
      } catch (err) {
        restoreGroupTransformFromNode(node.id);
        setSaveStatus(
          "save_failed",
          err instanceof Error ? err.message : "Resize failed"
        );
      }
    },
    [
      restoreGroupTransformFromNode,
      setSaveStatus,
      updateNodeMutation,
      updateParamsMutation,
    ]
  );

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? null,
    [nodes, selectedNodeId]
  );

  const nodesByParent = useMemo(() => {
    const map = new Map<string | null, SceneNode[]>();
    const sorted = [...nodes].sort(
      (a, b) => (a.sortOrder ?? 0) - (b.sortOrder ?? 0)
    );
    for (const node of sorted) {
      const key = node.parentId ?? null;
      const arr = map.get(key) ?? [];
      arr.push(node);
      map.set(key, arr);
    }
    return map;
  }, [nodes]);

  const repMap = useMemo(() => {
    const map = new Map<string, Representation>();
    for (const r of representations) {
      map.set(r.id, r);
    }
    return map;
  }, [representations]);

  const clippingPlanes = useMemo(
    () => buildThreeClipPlanes(clipPlane),
    [clipPlane]
  );

  const { sceneBoundsBox, selectedBoundsBox } = useMemo(() => {
    const sceneBox = new THREE.Box3();
    let selBox: THREE.Box3 | null = null;

    for (const n of nodes) {
      if (n.bounds) {
        const b = new THREE.Box3(
          new THREE.Vector3(n.bounds.min.x, n.bounds.min.y, n.bounds.min.z),
          new THREE.Vector3(n.bounds.max.x, n.bounds.max.y, n.bounds.max.z)
        );
        sceneBox.union(b);
        if (n.id === selectedNodeId) {
          selBox = b;
        }
      }
    }

    return {
      sceneBoundsBox: sceneBox.isEmpty() ? null : sceneBox,
      selectedBoundsBox: selBox,
    };
  }, [nodes, selectedNodeId]);

  const getSelectedWorldBox = useCallback((): THREE.Box3 | null => {
    const targets = selectedNodeIds.length > 0
      ? selectedNodeIds
      : selectedNodeId
        ? [selectedNodeId]
        : [];
    if (targets.length === 0) return selectedBoundsBox;
    const box = new THREE.Box3();
    for (const id of targets) {
      const grp = nodeGroupMapRef.current.get(id);
      if (grp) {
        grp.updateMatrixWorld(true);
        const childBox = new THREE.Box3().setFromObject(grp);
        if (!childBox.isEmpty()) box.union(childBox);
      }
    }
    return box.isEmpty() ? selectedBoundsBox : box;
  }, [selectedNodeId, selectedNodeIds, selectedBoundsBox]);

  const getSceneWorldBox = useCallback((): THREE.Box3 | null => {
    const box = new THREE.Box3();
    nodeGroupMapRef.current.forEach((grp) => {
      grp.updateMatrixWorld(true);
      const childBox = new THREE.Box3().setFromObject(grp);
      if (!childBox.isEmpty()) box.union(childBox);
    });
    return box.isEmpty() ? sceneBoundsBox : box;
  }, [sceneBoundsBox]);

  const handleCanvasClickPick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (contextMenu) setContextMenu(null);
    if (pendingPlacementAsset) {
      placementPointerRef.current = [e.clientX, e.clientY];
      const computed =
        computeDropPlacementRef.current?.(
          e.clientX,
          e.clientY,
          pendingPlacementAsset.dimensions
        ) ?? latestPlacementRef.current;
      const targetPos = computed?.position ?? {
        x: 0,
        y: pendingPlacementAsset.dimensions.height * 0.5,
        z: 0,
      };
      const targetRot = computed?.rotationDeg ?? {
        x: 0,
        y: 0,
        z: 0,
      };
      void commitPlaceAsset(pendingPlacementAsset, targetPos, targetRot);
      return;
    }
    if (!pickApiRef.current) return;
    if (pointerDownXYRef.current) {
      const dx = e.clientX - pointerDownXYRef.current[0];
      const dy = e.clientY - pointerDownXYRef.current[1];
      if (dx * dx + dy * dy > 25) return; // Ignore camera orbit/pan drags
    }
    if (activeTool === "select") {
      if (e.altKey) {
        const res = pickApiRef.current.pickRegionSphere(
          e.clientX,
          e.clientY,
          selectRegionRadius
        );
        if (res) {
          handleSelectNode(res.nodeId);
          setPointSelection(
            res.nodeId,
            res.indices,
            e.shiftKey ? "add" : "replace"
          );
        }
      } else {
        const hit = pickApiRef.current.pickRayPoint(e.clientX, e.clientY);
        if (hit) {
          handleSelectNode(hit.nodeId);
          setPointSelection(
            hit.nodeId,
            [hit.index],
            e.shiftKey ? "add" : "replace"
          );
        }
      }
      return;
    }

    if (activeTool === "measure") {
      const hit = pickApiRef.current.pickRayPoint(e.clientX, e.clientY);
      if (hit) {
        addMeasurePoint(hit.worldPoint);
      }
      return;
    }

    if (activeTool === "annotate") {
      const hit = pickApiRef.current.pickRayPoint(e.clientX, e.clientY);
      if (hit) {
        setPendingAnnotationPos(hit.worldPoint);
        setAnnLabel(`Note ${nodes.filter((n) => n.nodeType === "annotation").length + 1}`);
        setAnnNote("");
      }
    }
  };

  const handlePickSurfacePoint = useCallback(
    (point: [number, number, number]) => {
      if (activeTool === "measure") {
        addMeasurePoint(point);
      } else if (activeTool === "annotate") {
        setPendingAnnotationPos(point);
        setAnnLabel(`Note ${nodes.filter((n) => n.nodeType === "annotation").length + 1}`);
        setAnnNote("");
      }
    },
    [activeTool, addMeasurePoint, nodes, setPendingAnnotationPos]
  );

  const isMarqueeTool =
    activeTool === "box" || activeTool === "lasso" || activeTool === "crop";

  const handleMarqueePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isMarqueeTool || e.button !== 0 || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const lx = e.clientX - rect.left;
    const ly = e.clientY - rect.top;
    setMarquee({
      active: true,
      startLocal: [lx, ly],
      endLocal: [lx, ly],
      startClient: [e.clientX, e.clientY],
      endClient: [e.clientX, e.clientY],
      lassoLocal: [[lx, ly]],
      lassoClient: [[e.clientX, e.clientY]],
    });
  };

  const handleMarqueePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!marquee?.active || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const lx = e.clientX - rect.left;
    const ly = e.clientY - rect.top;
    setMarquee((prev) =>
      prev
        ? {
          ...prev,
          endLocal: [lx, ly],
          endClient: [e.clientX, e.clientY],
          lassoLocal: [...prev.lassoLocal, [lx, ly]],
          lassoClient: [...prev.lassoClient, [e.clientX, e.clientY]],
        }
        : null
    );
  };

  const handleMarqueePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!marquee?.active || !pickApiRef.current) {
      setMarquee(null);
      return;
    }

    const mode = e.shiftKey ? "add" : "replace";
    if (activeTool === "lasso") {
      const res = pickApiRef.current.pickScreenLasso(
        marquee.lassoClient,
        selectedNodeId
      );
      if (res) {
        handleSelectNode(res.nodeId);
        setPointSelection(res.nodeId, res.indices, mode);
      }
    } else {
      const res = pickApiRef.current.pickScreenRect(
        marquee.startClient[0],
        marquee.startClient[1],
        marquee.endClient[0],
        marquee.endClient[1],
        selectedNodeId
      );
      if (res) {
        handleSelectNode(res.nodeId);
        setPointSelection(res.nodeId, res.indices, mode);
      }
    }
    setMarquee(null);
  };

  const handleCommitGizmoTransform = useCallback(
    async (
      nodeId: string,
      translation: { x: number; y: number; z: number },
      rotation: { x: number; y: number; z: number; w: number },
      scale: { x: number; y: number; z: number }
    ) => {
      setSaveStatus("saving");
      try {
        await updateNodeMutation.mutateAsync({
          nodeId,
          input: { transform: { translation, rotation, scale } },
        });
        setSaveStatus("saved");
      } catch (err) {
        restoreGroupTransformFromNode(nodeId);
        setSaveStatus(
          "save_failed",
          err instanceof Error ? err.message : "Failed to save transform"
        );
      }
    },
    [restoreGroupTransformFromNode, setSaveStatus, updateNodeMutation]
  );

  const handleQuickPointOp = async (
    operation: "delete_points" | "hide_points" | "crop"
  ) => {
    if (!selectionPointCloudNodeId || selectedPointIndices.length === 0) return;
    setSaveStatus("saving");
    try {
      await geometryEditMutation.mutateAsync({
        operation,
        nodeId: selectionPointCloudNodeId,
        indices: selectedPointIndices,
      });
      clearPointSelection();
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Geometry operation failed"
      );
    }
  };

  const handleAnnotationSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!pendingAnnotationPos || !annLabel.trim()) return;
    setSaveStatus("saving");
    try {
      await createAnnotationMutation.mutateAsync({
        label: annLabel.trim(),
        note: annNote.trim() || undefined,
        position: {
          x: pendingAnnotationPos[0],
          y: pendingAnnotationPos[1],
          z: pendingAnnotationPos[2],
        },
        scaleStatus,
      });
      setPendingAnnotationPos(null);
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to create annotation"
      );
    }
  };

  const measureReadout = useMemo(
    () => computeMeasureReadout(measureMode, measurePoints),
    [measureMode, measurePoints]
  );

  const hasMeshRepresentation = useMemo(
    () => nodes.some((n) => n.nodeType === "mesh"),
    [nodes]
  );
  const hasComponentNodes = useMemo(
    () =>
      nodes.some(
        (n) =>
          Boolean(n.metadata?.isExtractedComponent) ||
          Boolean(n.metadata?.parametricComponent) ||
          Boolean(n.metadata?.componentType)
      ),
    [nodes]
  );
  const hasSplatRepresentation = useMemo(
    () => nodes.some((n) => n.nodeType === "gaussian_splat"),
    [nodes]
  );

  const activePointCloudIds = useMemo(
    () => new Set(nodes.filter((n) => n.nodeType === "point_cloud" && n.visible).map((n) => n.id)),
    [nodes]
  );
  const activeStats = Object.values(statsByNode).filter((s) =>
    activePointCloudIds.has(s.nodeId)
  );
  const hasRenderableGeometry = representations.length > 0 || nodes.length > 0;
  const totalRenderedPoints = activeStats.reduce(
    (acc, s) => acc + s.renderedVertices,
    0
  );
  const anyDownsampled = activeStats.some((s) => s.downsampledByBudget);

  const activeCloudEntry = selectionPointCloudNodeId
    ? cloudRegistryRef.current.get(selectionPointCloudNodeId)
    : undefined;

  const canvasBg =
    viewportAppearance === "sketch_3d"
      ? "#f1f5f9"
      : viewportAppearance === "wireframe"
        ? theme === "light"
          ? "#e2ecf7"
          : "#050d1a"
        : theme === "light"
          ? "#eef2f7"
          : "#090b0f";
  const gridColors: [string, string] =
    viewportAppearance === "sketch_3d"
      ? ["#94a3b8", "#cbd5e1"]
      : viewportAppearance === "wireframe"
        ? theme === "light"
          ? ["#0284c7", "#bae6fd"]
          : ["#0284c7", "#0c2238"]
        : theme === "light"
          ? ["#94a3b8", "#cbd5e1"]
          : ["#1e3a5f", "#141c28"];
  const viewingModes: Array<{ id: ViewportViewingMode; label: string }> = [
    { id: "game", label: "Game Mode" },
    { id: "edit", label: "Edit Mode" },
    { id: "point_cloud", label: "Point Cloud" },
    { id: "component", label: "Components" },
  ];

  const appearancePresets: Array<{ id: ViewportAppearance; label: string }> = [
    { id: "high_graphics", label: "High" },
    { id: "low_graphics", label: "Low" },
    { id: "sketch_3d", label: "3D Sketch" },
    { id: "wireframe", label: "Wireframe" },
    { id: "dots", label: "3D Dots" },
    { id: "splat", label: "Splat" },
  ];

  return (
    <div
      ref={containerRef}
      onPointerDown={(e) => {
        pointerDownXYRef.current = [e.clientX, e.clientY];
      }}
      onPointerMove={(e) => {
        if (pendingPlacementAsset) {
          placementPointerRef.current = [e.clientX, e.clientY];
        }
      }}
      onDragOver={(e) => {
        if (
          pendingPlacementAsset ||
          e.dataTransfer.types.includes("application/x-stark-library-asset") ||
          e.dataTransfer.types.includes("application/x-stark-material")
        ) {
          e.preventDefault();
          e.dataTransfer.dropEffect = "copy";
          placementPointerRef.current = [e.clientX, e.clientY];
          if (e.dataTransfer.types.includes("application/x-stark-material")) {
            const hit = pickApiRef.current?.pickSceneMeshHit(
              e.clientX,
              e.clientY
            );
            if (hit?.nodeId) {
              const hitNode = nodes.find((n) => n.id === hit.nodeId);
              setDraggedMaterialPreview({
                nodeId: hit.nodeId,
                nodeName: hitNode?.name ?? "Object",
                slotName: hit.slotName || "Surface",
                materialName: pendingDragMaterialMeta?.name ?? "Material",
              });
            } else if (draggedMaterialPreview) {
              setDraggedMaterialPreview(null);
            }
          }
        }
      }}
      onDragLeave={(e) => {
        if (!containerRef.current?.contains(e.relatedTarget as Node | null)) {
          setDraggedMaterialPreview(null);
        }
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDraggedMaterialPreview(null);
        setPendingDragMaterialMeta(null);
        const matRaw = e.dataTransfer.getData("application/x-stark-material");
        if (matRaw) {
          try {
            const matData = JSON.parse(matRaw) as {
              materialId?: string;
              overrides?: Record<string, unknown>;
            };
            if (matData.materialId || matData.overrides) {
              const hit = pickApiRef.current?.pickSceneMeshHit(
                e.clientX,
                e.clientY
              );
              const targetNodeIds = hit?.nodeId
                ? [hit.nodeId]
                : selectedNodeIds.length > 0
                  ? selectedNodeIds
                  : selectedNodeId
                    ? [selectedNodeId]
                    : [];
              if (targetNodeIds.length > 0) {
                if (hit?.nodeId) {
                  setSelectedNodeId(hit.nodeId);
                }
                const targetSlot =
                  e.shiftKey && hit?.slotName ? hit.slotName : "all";
                setSaveStatus("saving");
                void applyMaterialMutation
                  .mutateAsync({
                    nodeIds: targetNodeIds,
                    materialId: matData.materialId ?? null,
                    overrides: matData.overrides,
                    slotName: targetSlot,
                  })
                  .then(() => setSaveStatus("saved"))
                  .catch((err) =>
                    setSaveStatus(
                      "save_failed",
                      err instanceof Error
                        ? err.message
                        : "Material drop failed"
                    )
                  );
              }
            }
          } catch {
            // ignore malformed material drag payload
          }
          return;
        }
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
        placementPointerRef.current = [e.clientX, e.clientY];
        const computed =
          computeDropPlacementRef.current?.(
            e.clientX,
            e.clientY,
            parsed.dimensions
          ) ?? latestPlacementRef.current;
        const pos = computed?.position ?? {
          x: 0,
          y: parsed.dimensions.height * 0.5,
          z: 0,
        };
        const rotDeg = computed?.rotationDeg ?? {
          x: 0,
          y: 0,
          z: 0,
        };
        void commitPlaceAsset(parsed, pos, rotDeg);
      }}
      onContextMenu={(e) => {
        if (viewportViewMode === "2d") return;
        e.preventDefault();
        const rect = containerRef.current?.getBoundingClientRect();
        if (!rect) return;
        setContextMenu({
          x: Math.min(rect.width - 175, Math.max(8, e.clientX - rect.left)),
          y: Math.min(rect.height - 260, Math.max(8, e.clientY - rect.top)),
        });
      }}
      onClick={(e) => {
        if (viewportViewMode === "2d") return;
        handleCanvasClickPick(e);
      }}
      className="relative flex h-full w-full overflow-hidden bg-stark-canvas"
    >
      {(viewportViewMode === "2d" || viewportViewMode === "split") && (
        <div
          className={
            viewportViewMode === "split"
              ? "relative h-full w-1/2 min-w-0 border-r border-stark-border"
              : "relative h-full w-full min-w-0"
          }
        >
          <FloorPlan2DEditor
            projectId={projectId}
            unitSystem={unitSystem}
            nodes={nodes}
            showViewSwitch={viewportViewMode === "2d"}
          />
        </div>
      )}
      {viewportViewMode !== "2d" && (
        <div
          className={
            viewportViewMode === "split"
              ? "relative h-full w-1/2 min-w-0"
              : "relative h-full w-full min-w-0"
          }
        >
      {!webglSupported ? (
        <div className="flex h-full w-full items-center justify-center p-6">
          <div className="max-w-md rounded-starkLg border border-stark-warn/50 bg-stark-panel p-6 text-center shadow-xl">
            <h3 className="font-sans text-sm font-semibold text-stark-text">
              3D Hardware Rendering Unavailable
            </h3>
            <p className="mt-2 font-sans text-xs leading-relaxed text-stark-muted">
              Your browser or display environment could not initialize a WebGL context. Project management, Assets, Quality Reports, AI Assistant, Scene Hierarchy, and .starkproj / GLB exports remain active.
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              <Button size="sm" variant="secondary" onClick={onOpenAssets}>
                Open Assets
              </Button>
              {onOpenAI && (
                <Button size="sm" variant="outline" onClick={onOpenAI}>
                  Ask AI
                </Button>
              )}
            </div>
          </div>
        </div>
      ) : (
        <Canvas
          shadows="soft"
          dpr={viewportAppearance === "low_graphics" ? [1, 1] : [1, 2]}
          gl={{
            antialias: viewportAppearance !== "low_graphics",
            powerPreference: "high-performance",
            localClippingEnabled: true,
            toneMapping: THREE.ACESFilmicToneMapping,
            toneMappingExposure: 1.04,
          }}
          onPointerMissed={(e) => {
            if (pendingPlacementAsset) return;
            if (pointerDownXYRef.current) {
              const dx = e.clientX - pointerDownXYRef.current[0];
              const dy = e.clientY - pointerDownXYRef.current[1];
              if (dx * dx + dy * dy > 25) return;
            }
            if (
              activeTool === "select" ||
              activeTool === "move" ||
              activeTool === "rotate" ||
              activeTool === "scale" ||
              activeTool === "push_pull"
            ) {
              handleSelectNode(null);
            }
          }}
        >
          <color attach="background" args={[canvasBg]} />
          <PbrEnvironmentLighting
            enabled={viewportAppearance !== "sketch_3d" && viewportAppearance !== "low_graphics"}
          />
          <hemisphereLight
            args={
              viewportAppearance === "sketch_3d"
                ? ["#ffffff", "#cbd5e1", 1.15]
                : ["#e0f2fe", "#1e293b", 0.75]
            }
          />
          <ambientLight
            intensity={viewportAppearance === "sketch_3d" ? 0.95 : 0.45}
          />
          <directionalLight
            position={[12, 18, 14]}
            intensity={1.55}
            castShadow={viewportAppearance !== "low_graphics"}
            shadow-mapSize={[2048, 2048]}
            shadow-bias={-0.0005}
            shadow-camera-left={-18}
            shadow-camera-right={18}
            shadow-camera-top={18}
            shadow-camera-bottom={-18}
            shadow-camera-near={0.5}
            shadow-camera-far={60}
          />
          <directionalLight position={[-10, 9, 10]} intensity={0.65} />
          <directionalLight position={[-6, -4, -10]} intensity={0.45} />

          <CameraRig
            sceneBoundsBox={sceneBoundsBox}
            selectedBoundsBox={selectedBoundsBox}
            getSelectedWorldBox={getSelectedWorldBox}
            getSceneWorldBox={getSceneWorldBox}
          />

          <ViewportOctreePickerBridge
            apiRef={pickApiRef}
            registryRef={cloudRegistryRef}
          />

          <ViewportTelemetryCollector onMetrics={setPerfMetrics} />

          {showGrid && (
            <gridHelper args={[24, 24, gridColors[0], gridColors[1]]} />
          )}
          {showAxes && <axesHelper args={[2.5]} />}

          <SceneNodeTreeRenderer
            projectId={projectId}
            parentId={null}
            nodesByParent={nodesByParent}
            repMap={repMap}
            parentVisible={true}
            selectedNodeId={selectedNodeId}
            selectedNodeIds={selectedNodeIds}
            representationFilter={representationFilter}
            viewingMode={viewingMode}
            viewportAppearance={viewportAppearance}
            hasMeshRepresentation={hasMeshRepresentation}
            hasComponentNodes={hasComponentNodes}
            hasSplatRepresentation={hasSplatRepresentation}
            showBoundingBoxes={showBoundingBoxes}
            showCameras={showCameras}
            floorLevels={floorLevels}
            clippingPlanes={clippingPlanes}
            onSelectNode={handleSelectNode}
            onCloudStats={handleCloudStats}
            onRegisterCloud={handleRegisterCloud}
            onRegisterNodeGroup={handleRegisterNodeGroup}
            onPickSurfacePoint={handlePickSurfacePoint}
            onGeometryLoaded={handleGeometryLoaded}
          />

          {selectedNodeIds.length <= 1 && (
            <DirectTransformHandles
              nodes={nodes}
              selectedNode={selectedNode}
              selectedObject={selectedGroupObj}
              nodeGroupMapRef={nodeGroupMapRef}
              geometryRevision={geometryRevision}
              unitSystem={unitSystem}
              scaleStatus={scaleStatus}
              onSelectNode={(nid, additive) => handleSelectNode(nid, additive)}
              onCommitTransform={(nid, t, r, s) =>
                void handleCommitGizmoTransform(nid, t, r, s)
              }
              onCommitResize={(n, dims, nextTrans) =>
                void handleCommitResize(n, dims, nextTrans)
              }
              onScreenAnchorUpdate={setSelectionAnchor}
              onLiveDiagnosticsUpdate={setLiveDiagnostics}
            />
          )}

          {selectedNodesList.length >= 2 && (
            <MultiObjectPivotGizmo
              selectedNodes={selectedNodesList}
              nodeGroupMapRef={nodeGroupMapRef}
              onCommitBatchTransform={(updates) => {
                setSaveStatus("saving");
                void batchTransformMutation
                  .mutateAsync(updates)
                  .then(() => setSaveStatus("saved"))
                  .catch((err) =>
                    setSaveStatus(
                      "save_failed",
                      err instanceof Error ? err.message : "Batch transform failed"
                    )
                  );
              }}
            />
          )}

          <PlacementGhost3D
            nodes={nodes}
            pointerClientRef={placementPointerRef}
            latestPlacementRef={latestPlacementRef}
            computeDropPlacementRef={computeDropPlacementRef}
          />

          <ViewportMeasurements3D
            unitSystem={unitSystem}
            scaleStatus={scaleStatus}
          />

          <ViewportRulers3D unitSystem={unitSystem} />

          <WorkplaneVisual3D />

          <CommentPins3D
            comments={commentsQuery.data ?? []}
            nodes={nodes}
            onSelectCommentNode={(nid) => {
              if (nid) handleSelectNode(nid);
            }}
          />

          <CollaboratorCursors3D participants={presenceParticipants} />

          <ClipPlaneVisual clipPlane={clipPlane} />

          <AIProposalPreview3D nodes={nodes} />

          <GizmoHelper alignment="bottom-right" margin={[64, 64]}>
            <GizmoViewport
              axisColors={["#ef4444", "#10b981", "#38bdf8"]}
              labelColor="#e2e8f0"
            />
          </GizmoHelper>
        </Canvas>
      )}
      </div>
      )}

      {/* Active Drag-and-Drop Material Target Preview HUD */}
      {draggedMaterialPreview && (
        <div className="pointer-events-none absolute left-1/2 top-12 z-30 flex -translate-x-1/2 items-center gap-2 border border-cyan-400/80 bg-stark-surface/95 px-3 py-1.5 font-mono text-[10px] text-stark-text shadow-2xl">
          <span className="h-2 w-2 rounded-full bg-cyan-400" />
          <span>
            Drop <strong className="text-stark-accent">{draggedMaterialPreview.materialName}</strong> onto{" "}
            <strong>{draggedMaterialPreview.nodeName}</strong> · Slot:{" "}
            <span className="text-cyan-300">{draggedMaterialPreview.slotName}</span>
          </span>
          <span className="text-[9px] text-stark-dim">(Hold Shift for slot only)</span>
        </div>
      )}

      {/* Active Drag-and-Drop / Click-to-Place HUD */}
      {pendingPlacementAsset && (
        <div
          onClick={(e) => e.stopPropagation()}
          className="absolute left-1/2 top-12 z-30 flex -translate-x-1/2 flex-wrap items-center gap-2 border border-stark-accent/80 bg-stark-surface/95 px-3 py-2 font-mono text-[10px] shadow-2xl"
        >
          <span className="font-semibold text-stark-accent">
            PLACING: {pendingPlacementAsset.name}
          </span>
          <div className="flex items-center border border-stark-border">
            {(["surface", "ground", "wall"] as PlacementSurfaceMode[]).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setPlacementSurfaceMode(m)}
                className={`px-1.5 py-0.5 uppercase ${placementSurfaceMode === m
                  ? "bg-stark-accent text-white dark:text-slate-950 font-semibold"
                  : "text-stark-muted hover:text-stark-text"
                  }`}
              >
                {m}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => setSnapEnabled(!snapEnabled)}
            className={`border px-1.5 py-0.5 uppercase ${snapEnabled
              ? "border-stark-ok/60 bg-stark-ok/15 text-stark-ok"
              : "border-stark-border text-stark-dim"
              }`}
          >
            Grid Snap {snapEnabled ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            onClick={() => setSurfaceSnapEnabled(!surfaceSnapEnabled)}
            className={`border px-1.5 py-0.5 uppercase ${surfaceSnapEnabled
              ? "border-stark-accent/60 bg-stark-accent/15 text-stark-accent"
              : "border-stark-border text-stark-dim"
              }`}
          >
            Surface Snap
          </button>
          <button
            type="button"
            title="Rotate object 90° before placing"
            onClick={() => rotatePendingPlacement(90)}
            className="border border-stark-border px-1.5 py-0.5 uppercase text-stark-text hover:border-stark-accent hover:text-stark-accent"
          >
            Rotate +90° ({pendingPlacementAsset.rotationOffsetDeg ?? 0}°)
          </button>
          <div className="flex items-center gap-1 border-l border-stark-border pl-2">
            <span className="text-stark-dim">XYZ:</span>
            <input
              type="number"
              step="0.25"
              value={placeX}
              onChange={(e) => setPlaceX(e.target.value)}
              aria-label="Place X coordinate"
              className="w-12 border border-stark-border bg-stark-panel px-1 py-0.5 text-stark-text"
            />
            <input
              type="number"
              step="0.25"
              value={placeY}
              onChange={(e) => setPlaceY(e.target.value)}
              aria-label="Place Y coordinate"
              className="w-12 border border-stark-border bg-stark-panel px-1 py-0.5 text-stark-text"
            />
            <input
              type="number"
              step="0.25"
              value={placeZ}
              onChange={(e) => setPlaceZ(e.target.value)}
              aria-label="Place Z coordinate"
              className="w-12 border border-stark-border bg-stark-panel px-1 py-0.5 text-stark-text"
            />
            <button
              type="button"
              onClick={() =>
                void commitPlaceAsset(pendingPlacementAsset, {
                  x: Number.parseFloat(placeX) || 0,
                  y: Number.parseFloat(placeY) || 0,
                  z: Number.parseFloat(placeZ) || 0,
                })
              }
              className="border border-stark-accent bg-stark-accentMuted px-2 py-0.5 text-stark-accent hover:bg-stark-accent hover:text-white dark:hover:text-slate-950"
            >
              Place
            </button>
          </div>
          <button
            type="button"
            onClick={() => setPendingPlacementAsset(null)}
            className="border border-stark-border px-1.5 py-0.5 text-stark-muted hover:text-stark-fault"
          >
            Cancel (Esc)
          </button>
        </div>
      )}

      {/* Multi-Object Alignment, Group & Arrangement Bar */}
      {selectedNodesList.length >= 2 && (
        <div
          onClick={(e) => e.stopPropagation()}
          className="absolute bottom-14 left-1/2 z-20 flex -translate-x-1/2 flex-wrap items-center gap-1 border border-stark-accent/70 bg-stark-canvas/95 px-2.5 py-1.5 font-mono text-[10px] shadow-xl"
        >
          <span className="mr-1 font-semibold text-stark-accent">
            {selectedNodesList.length} SELECTED
          </span>
          {(
            [
              ["left", "Align L"],
              ["center_x", "Center X"],
              ["right", "Align R"],
              ["front", "Front"],
              ["center_z", "Center Z"],
              ["back", "Back"],
              ["bottom", "Ground/Bot"],
              ["center_y", "Mid Y"],
              ["top", "Align Top"],
              ["distribute_x", "Dist X"],
              ["distribute_y", "Dist Y"],
              ["distribute_z", "Dist Z"],
            ] as const
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              onClick={() =>
                void alignNodesMutation.mutateAsync({
                  nodeIds: selectedNodesList.map((n) => n.id),
                  mode,
                })
              }
              className="border border-stark-border bg-stark-panel px-1.5 py-0.5 text-stark-text hover:border-stark-accent hover:text-stark-accent"
            >
              {label}
            </button>
          ))}
          <button
            type="button"
            onClick={() =>
              void groupNodesMutation.mutateAsync({
                nodeIds: selectedNodesList.map((n) => n.id),
                name: `Group (${selectedNodesList.length})`,
              })
            }
            className="border border-stark-accent/60 bg-stark-accentMuted px-2 py-0.5 text-stark-accent hover:bg-stark-accent hover:text-slate-950"
          >
            Group
          </button>
          <button
            type="button"
            title="Duplicate selected objects"
            onClick={() => {
              setSaveStatus("saving");
              void Promise.all(
                selectedNodesList.map((n) =>
                  duplicateNodeMutation.mutateAsync({
                    nodeId: n.id,
                    input: { offset: { x: 0.6, y: 0, z: 0.6 } },
                  })
                )
              )
                .then(() => setSaveStatus("saved"))
                .catch(() => setSaveStatus("save_failed", "Duplicate selection failed"));
            }}
            className="border border-stark-border px-1.5 py-0.5 text-stark-muted hover:border-stark-accent hover:text-stark-text"
          >
            Dup
          </button>
          <button
            type="button"
            title="Toggle Lock on selected objects"
            onClick={() => {
              const allLocked = selectedNodesList.every((n) => n.locked);
              setSaveStatus("saving");
              void Promise.all(
                selectedNodesList.map((n) =>
                  updateNodeMutation.mutateAsync({
                    nodeId: n.id,
                    input: { locked: !allLocked },
                  })
                )
              )
                .then(() => setSaveStatus("saved"))
                .catch(() => setSaveStatus("save_failed", "Lock toggle failed"));
            }}
            className="border border-stark-border px-1.5 py-0.5 text-stark-muted hover:border-stark-accent hover:text-stark-text"
          >
            {selectedNodesList.every((n) => n.locked) ? "Unlock" : "Lock"}
          </button>
          <button
            type="button"
            title="Delete unlocked selected objects"
            onClick={() => {
              const unlocked = selectedNodesList.filter((n) => !n.locked);
              if (unlocked.length === 0) return;
              setSaveStatus("saving");
              void Promise.all(
                unlocked.map((n) => deleteNodeMutation.mutateAsync(n.id))
              )
                .then(() => {
                  setSelectedNodeIds([]);
                  setSaveStatus("saved");
                })
                .catch(() => setSaveStatus("save_failed", "Delete selection failed"));
            }}
            className="border border-stark-border px-1.5 py-0.5 text-stark-fault hover:border-stark-fault"
          >
            Del
          </button>
          {interactionMode === "advanced" &&
            selectedNodesList.length === 2 &&
            selectedNodesList.every((n) => n.nodeType === "mesh" && n.representationId) && (
              <>
                {(["union", "subtract", "intersect"] as const).map((op) => (
                  <button
                    key={op}
                    type="button"
                    disabled={booleanCsgMutation.isPending}
                    onClick={() => {
                      setSaveStatus("saving");
                      void booleanCsgMutation
                        .mutateAsync({
                          primaryNodeId: selectedNodesList[0].id,
                          secondaryNodeId: selectedNodesList[1].id,
                          operation: op,
                          deleteInputs: true,
                        })
                        .then(() => setSaveStatus("saved"))
                        .catch((err) =>
                          setSaveStatus(
                            "save_failed",
                            err instanceof Error ? err.message : "Boolean CSG failed"
                          )
                        );
                    }}
                    className="border border-amber-500/60 bg-amber-500/15 px-1.5 py-0.5 uppercase text-amber-600 hover:bg-amber-500/30 dark:text-amber-300 disabled:opacity-40"
                  >
                    CSG {op}
                  </button>
                ))}
              </>
            )}
          <button
            type="button"
            onClick={() => setSelectedNodeIds([])}
            className="border border-stark-border px-1.5 py-0.5 text-stark-dim hover:text-stark-text"
          >
            Clear
          </button>
        </div>
      )}

      {/* Viewport Right-Click Context Menu */}
      {contextMenu && (
        <div
          onClick={(e) => e.stopPropagation()}
          style={{ left: `${contextMenu.x}px`, top: `${contextMenu.y}px` }}
          className="absolute z-40 w-44 border border-stark-borderStrong bg-stark-panel py-1 font-mono text-[11px] shadow-2xl"
        >
          {selectedNode ? (
            <>
              <button
                type="button"
                onClick={async () => {
                  setContextMenu(null);
                  setSaveStatus("saving");
                  try {
                    await duplicateNodeMutation.mutateAsync({ nodeId: selectedNode.id });
                    setSaveStatus("saved");
                  } catch (err) {
                    setSaveStatus(
                      "save_failed",
                      err instanceof Error ? err.message : "Duplicate failed"
                    );
                  }
                }}
                className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted hover:text-stark-accent"
              >
                <span>Duplicate</span>
                <span className="text-[9px] text-stark-dim">Ctrl+D</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  const ids =
                    selectedNodeIds.length > 0 ? selectedNodeIds : [selectedNode.id];
                  setClipboardSnapshots(nodes.filter((n) => ids.includes(n.id)));
                  setContextMenu(null);
                }}
                className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted hover:text-stark-accent"
              >
                <span>Copy</span>
                <span className="text-[9px] text-stark-dim">Ctrl+C</span>
              </button>
              {!selectedNode.locked && (
                <button
                  type="button"
                  onClick={async () => {
                    const ids =
                      selectedNodeIds.length > 0 ? selectedNodeIds : [selectedNode.id];
                    const snaps = nodes.filter(
                      (n) => ids.includes(n.id) && !n.locked
                    );
                    setContextMenu(null);
                    if (snaps.length > 0) {
                      setClipboardSnapshots(snaps);
                      setSaveStatus("saving");
                      try {
                        await Promise.all(
                          snaps.map((s) => deleteNodeMutation.mutateAsync(s.id))
                        );
                        setSelectedNodeId(null);
                        setSaveStatus("saved");
                      } catch (err) {
                        setSaveStatus(
                          "save_failed",
                          err instanceof Error ? err.message : "Cut failed"
                        );
                      }
                    }
                  }}
                  className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted hover:text-stark-accent"
                >
                  <span>Cut</span>
                  <span className="text-[9px] text-stark-dim">Ctrl+X</span>
                </button>
              )}
              {(clipboardSnapshots.length > 0 || clipboardNodeIds.length > 0) && (
                <button
                  type="button"
                  onClick={async () => {
                    setContextMenu(null);
                    setSaveStatus("saving");
                    try {
                      if (clipboardSnapshots.length > 0) {
                        await pasteNodesMutation.mutateAsync({
                          items: clipboardSnapshots.map(nodeToPasteSnapshot),
                        });
                      } else {
                        await Promise.all(
                          clipboardNodeIds.map((cid) =>
                            duplicateNodeMutation.mutateAsync({ nodeId: cid })
                          )
                        );
                      }
                      setSaveStatus("saved");
                    } catch (err) {
                      setSaveStatus(
                        "save_failed",
                        err instanceof Error ? err.message : "Paste failed"
                      );
                    }
                  }}
                  className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted hover:text-stark-accent"
                >
                  <span>Paste</span>
                  <span className="text-[9px] text-stark-dim">Ctrl+V</span>
                </button>
              )}
              {selectedNodesList.length >= 2 && (
                <button
                  type="button"
                  onClick={async () => {
                    setContextMenu(null);
                    setSaveStatus("saving");
                    try {
                      await groupNodesMutation.mutateAsync({
                        nodeIds: selectedNodesList.map((n) => n.id),
                        name: `Group (${selectedNodesList.length})`,
                      });
                      setSaveStatus("saved");
                    } catch (err) {
                      setSaveStatus(
                        "save_failed",
                        err instanceof Error ? err.message : "Group failed"
                      );
                    }
                  }}
                  className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted hover:text-stark-accent"
                >
                  <span>Group Selected</span>
                </button>
              )}
              {selectedNode.nodeType === "group" && (
                <button
                  type="button"
                  onClick={async () => {
                    setContextMenu(null);
                    setSaveStatus("saving");
                    try {
                      await ungroupNodeMutation.mutateAsync(selectedNode.id);
                      setSaveStatus("saved");
                    } catch (err) {
                      setSaveStatus(
                        "save_failed",
                        err instanceof Error ? err.message : "Ungroup failed"
                      );
                    }
                  }}
                  className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted hover:text-stark-accent"
                >
                  <span>Ungroup</span>
                </button>
              )}
              <button
                type="button"
                onClick={async () => {
                  setContextMenu(null);
                  setSaveStatus("saving");
                  try {
                    await updateNodeMutation.mutateAsync({
                      nodeId: selectedNode.id,
                      input: { visible: !selectedNode.visible },
                    });
                    setSaveStatus("saved");
                  } catch (err) {
                    setSaveStatus(
                      "save_failed",
                      err instanceof Error ? err.message : "Visibility update failed"
                    );
                  }
                }}
                className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
              >
                <span>{selectedNode.visible ? "Hide" : "Show"}</span>
              </button>
              <button
                type="button"
                onClick={async () => {
                  setContextMenu(null);
                  setSaveStatus("saving");
                  try {
                    await updateNodeMutation.mutateAsync({
                      nodeId: selectedNode.id,
                      input: { locked: !selectedNode.locked },
                    });
                    setSaveStatus("saved");
                  } catch (err) {
                    setSaveStatus(
                      "save_failed",
                      err instanceof Error ? err.message : "Lock toggle failed"
                    );
                  }
                }}
                className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
              >
                <span>{selectedNode.locked ? "Unlock" : "Lock"}</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setContextMenu(null);
                  triggerCameraCommand("focus");
                }}
                className="flex w-full justify-between px-3 py-1 text-left text-stark-text hover:bg-stark-accentMuted"
              >
                <span>Focus</span>
                <span className="text-[9px] text-stark-dim">F</span>
              </button>
              {!selectedNode.locked && (
                <button
                  type="button"
                  onClick={async () => {
                    setContextMenu(null);
                    setSaveStatus("saving");
                    try {
                      await deleteNodeMutation.mutateAsync(selectedNode.id);
                      setSelectedNodeId(null);
                      setSaveStatus("saved");
                    } catch (err) {
                      setSaveStatus(
                        "save_failed",
                        err instanceof Error ? err.message : "Delete failed"
                      );
                    }
                  }}
                  className="flex w-full justify-between border-t border-stark-border px-3 py-1 text-left text-stark-fault hover:bg-stark-fault/15"
                >
                  <span>Delete</span>
                  <span className="text-[9px]">Del</span>
                </button>
              )}
            </>
          ) : (
            <div className="px-3 py-1.5 text-[10px] text-stark-dim">
              Select a 3D object or drag from Elements
            </div>
          )}
        </div>
      )}

      {/* 2D Marquee Overlay for Box / Crop / Lasso Point Selection */}
      {isMarqueeTool && (
        <div
          onPointerDown={handleMarqueePointerDown}
          onPointerMove={handleMarqueePointerMove}
          onPointerUp={handleMarqueePointerUp}
          className="absolute inset-0 z-10 cursor-crosshair"
        >
          {marquee?.active && (
            <svg className="pointer-events-none h-full w-full">
              {activeTool === "lasso" ? (
                <polyline
                  fill="rgba(56, 189, 248, 0.14)"
                  stroke="#38bdf8"
                  strokeWidth={1.5}
                  strokeDasharray="4 3"
                  points={marquee.lassoLocal
                    .map(([x, y]) => `${x},${y}`)
                    .join(" ")}
                />
              ) : (
                <rect
                  x={Math.min(marquee.startLocal[0], marquee.endLocal[0])}
                  y={Math.min(marquee.startLocal[1], marquee.endLocal[1])}
                  width={Math.abs(marquee.endLocal[0] - marquee.startLocal[0])}
                  height={Math.abs(marquee.endLocal[1] - marquee.startLocal[1])}
                  fill="rgba(56, 189, 248, 0.14)"
                  stroke="#38bdf8"
                  strokeWidth={1.5}
                  strokeDasharray="4 3"
                />
              )}
            </svg>
          )}
          <div className="pointer-events-none absolute left-1/2 top-12 -translate-x-1/2 border border-stark-accent/60 bg-stark-canvas/90 px-2.5 py-1 font-mono text-[10px] text-stark-accent">
            {activeTool === "lasso"
              ? "Drag freeform lasso to select points · Shift+Drag to add"
              : activeTool === "crop"
                ? "Drag crop box to select points to keep · Shift+Drag to add"
                : "Drag box to select points · Shift+Drag to add"}
          </div>
        </div>
      )}

      {/* Canva Floating Object Toolbar (single selection) */}
      {selectedNodeIds.length <= 1 && !pendingPlacementAsset && webglSupported && (
        <FloatingSelectionBar
          projectId={projectId}
          selectedNode={selectedNode}
          anchor={selectionAnchor}
          containerWidth={viewportDims.w}
          containerHeight={viewportDims.h}
        />
      )}

      {/* Developer Interaction Diagnostics HUD (opt-in via View menu) */}
      {showInteractionDiagnostics && (
        <div
          data-testid="interaction-diagnostics-hud"
          className={`pointer-events-none absolute left-3 z-20 max-w-xs rounded-starkMd border border-stark-accent/40 bg-stark-surface/95 px-3 py-2 font-mono text-[10px] text-stark-text shadow-xl backdrop-blur-md ${
            interactionMode === "advanced" ? "top-12" : "top-3"
          }`}
        >
          <div className="mb-1 flex items-center justify-between border-b border-stark-accent/20 pb-1 text-[9px] font-semibold uppercase tracking-wider text-stark-accent">
            <span>Interaction Diagnostics</span>
            <span>{liveDiagnostics?.dragMode ?? "idle"}</span>
          </div>
          {liveDiagnostics ? (
            <div className="space-y-0.5 leading-tight">
              <div>
                Node: <span className="font-semibold text-stark-text">{liveDiagnostics.nodeName}</span> (
                {liveDiagnostics.parametricMode ? "Parametric" : "Transform"})
              </div>
              <div>
                Tool/Space: {liveDiagnostics.activeTool.toUpperCase()} /{" "}
                {liveDiagnostics.transformSpace.toUpperCase()}
              </div>
              <div>
                Dims: {liveDiagnostics.worldDims.w} × {liveDiagnostics.worldDims.h} ×{" "}
                {liveDiagnostics.worldDims.d}m
              </div>
              <div>
                Center: ({liveDiagnostics.worldCenter.x}, {liveDiagnostics.worldCenter.y},{" "}
                {liveDiagnostics.worldCenter.z})
              </div>
              <div>
                Scale: ({liveDiagnostics.localScale.x}, {liveDiagnostics.localScale.y},{" "}
                {liveDiagnostics.localScale.z}) · Parent:{" "}
                {liveDiagnostics.parentId ? "Nested" : "Root"}
              </div>
            </div>
          ) : (
            <div className="text-stark-dim">Select an object to inspect live bounds & transforms</div>
          )}
        </div>
      )}

      {/* Top Viewport HUD Row (Unified flex bar prevents overlap at 1280px widths) */}
      {viewportViewMode !== "2d" && (
      <div
        className={`pointer-events-none absolute right-3 top-3 z-20 flex flex-wrap items-start justify-between gap-2 ${
          viewportViewMode === "split" ? "left-[calc(50%+0.75rem)]" : "left-3"
        }`}
      >
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5 font-mono text-[10px]">
          <ViewportViewModeSwitch />
          {interactionMode === "advanced" && viewportViewMode !== "split" && (() => {
            const hudCalibrated =
              scaleStatus !== "arbitrary" ||
              Boolean(
                selectedNode?.assetDefinitionId ||
                  selectedNode?.geometryType === "parametric" ||
                  selectedNode?.metadata?.librarySlug ||
                  selectedNode?.metadata?.parametricComponent
              );
            return (
              <>
                <Badge tone="neutral">
                  {cameraMode === "perspective" ? "PERSPECTIVE" : "ORTHOGRAPHIC"} · +Y UP
                </Badge>
                <Badge tone={hudCalibrated ? "neutral" : "warn"}>
                  1 UNIT = 1 {formatUnitShort(unitSystem).toUpperCase()} ·{" "}
                  {hudCalibrated ? "CALIBRATED" : scaleStatus.toUpperCase()}
                </Badge>
                <Badge tone="accent">{sceneName}</Badge>
                {totalRenderedPoints > 0 && (
                  <Badge tone="ok">
                    {totalRenderedPoints.toLocaleString()} PTS
                    {anyDownsampled ? " (BUDGETED)" : ""}
                  </Badge>
                )}
                {activeTool === "select" && (
                  <Badge tone="neutral">
                    Click: Point · Alt+Click: Sphere ({selectRegionRadius}u) · Shift: Add
                  </Badge>
                )}
              </>
            );
          })()}
        </div>

        {/* Top-right Viewport HUD Stack: Modes, Camera X/Y/Z Axis Slide Bars, Measure & Clip */}
        <div className={`flex flex-col items-end gap-1.5 ${viewportViewMode === "split" ? "min-w-0 max-w-full" : "shrink-0"}`}>
          {interactionMode === "advanced" && (
          <div
            onClick={(e) => e.stopPropagation()}
            className="pointer-events-auto flex flex-col items-end gap-1"
          >
            <div className="flex flex-wrap items-center gap-0.5 border border-stark-accent/60 bg-stark-canvas/95 p-0.5 font-mono text-[10px] shadow">
              <span className="flex items-center gap-1 px-1.5 py-0.5 text-[9px] uppercase tracking-wider text-stark-dim">
                <Layers className="h-3 w-3 text-stark-accent" />
                <span className="hidden sm:inline">Mode</span>
              </span>
              {viewingModes.map((m) => {
                const active = viewingMode === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setViewingMode(m.id)}
                    className={`px-2 py-0.5 uppercase tracking-wide transition-colors ${active
                      ? "bg-stark-accent text-stark-canvas font-semibold"
                      : "text-stark-muted hover:bg-stark-panel hover:text-stark-text"
                      }`}
                  >
                    {m.label}
                  </button>
                );
              })}
            </div>
            <div className="flex flex-wrap items-center gap-0.5 border border-stark-borderStrong bg-stark-canvas/90 p-0.5 font-mono text-[10px] shadow">
              {appearancePresets.map((preset) => {
                const active = viewportAppearance === preset.id;
                return (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => setViewportAppearance(preset.id)}
                    className={`px-1.5 py-0.5 text-[9px] uppercase tracking-wide transition-colors ${active
                      ? "bg-stark-accentMuted text-stark-accent font-semibold"
                      : "text-stark-muted hover:bg-stark-panel hover:text-stark-text"
                      }`}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {webglSupported && <CameraAxisSliders />}

        {/* Measure Tool Overlay */}
        {activeTool === "measure" && (
          <div
            onClick={(e) => e.stopPropagation()}
            className="pointer-events-auto flex flex-col gap-1.5 border border-stark-accent/60 bg-stark-canvas/95 p-2.5 font-mono text-[11px]"
          >
          <div className="flex items-center justify-between gap-3">
            <span className="flex items-center gap-1.5 font-semibold text-stark-accent">
              <Ruler className="h-3.5 w-3.5" />
              <span>MEASURE</span>
            </span>
            <div className="flex border border-stark-border">
              <button
                type="button"
                onClick={() => setMeasureMode("distance")}
                className={`px-2 py-0.5 text-[10px] ${measureMode === "distance"
                  ? "bg-stark-accentMuted text-stark-accent"
                  : "text-stark-muted"
                  }`}
              >
                DISTANCE (2 PT)
              </button>
              <button
                type="button"
                onClick={() => setMeasureMode("angle")}
                className={`border-l border-stark-border px-2 py-0.5 text-[10px] ${measureMode === "angle"
                  ? "bg-stark-accentMuted text-stark-accent"
                  : "text-stark-muted"
                  }`}
              >
                ANGLE (3 PT)
              </button>
            </div>
          </div>
          <div className="text-[10px] text-stark-muted">
            {measureMode === "distance"
              ? `Click ${2 - measurePoints.length} point(s) to measure distance.`
              : `Click ${3 - measurePoints.length} point(s) (A → Vertex → C).`}
          </div>
          {measureReadout && (
            <div className="border border-stark-borderStrong bg-stark-panel px-2 py-1 text-stark-text">
              Result:{" "}
              <span className="font-semibold text-stark-accent">
                {measureReadout.label}
                {measureMode === "distance"
                  ? ` ${formatUnitShort(unitSystem)}`
                  : ""}
              </span>
            </div>
          )}
          {scaleStatus === "arbitrary" && (
            <div className="text-[10px] text-stark-warn">
              Scale is arbitrary (uncalibrated SfM units).
            </div>
          )}
          {measurePoints.length > 0 && (
            <button
              type="button"
              onClick={clearMeasurePoints}
              className="self-end text-[10px] text-stark-dim hover:text-stark-text"
            >
              Clear Points
            </button>
          )}
        </div>
      )}

        {/* Clip Plane Quick HUD */}
        {(activeTool === "clip" || clipPlane.enabled) && (
          <div
            onClick={(e) => e.stopPropagation()}
            className="pointer-events-auto flex flex-col gap-1.5 border border-stark-borderStrong bg-stark-canvas/95 p-2.5 font-mono text-[10px]"
          >
          <div className="flex items-center justify-between gap-3">
            <span className="font-semibold uppercase text-stark-accent">
              Clip Plane
            </span>
            <button
              type="button"
              onClick={() => setClipPlane({ enabled: !clipPlane.enabled })}
              className={`border px-1.5 py-0.5 ${clipPlane.enabled
                ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                : "border-stark-border text-stark-muted"
                }`}
            >
              {clipPlane.enabled ? "ON" : "OFF"}
            </button>
          </div>
          <div className="flex items-center gap-1">
            {(["x", "y", "z"] as const).map((axis) => (
              <button
                key={axis}
                type="button"
                onClick={() => setClipPlane({ axis, enabled: true })}
                className={`border px-2 py-0.5 uppercase ${clipPlane.axis === axis
                  ? "border-stark-accent text-stark-accent"
                  : "border-stark-border text-stark-muted"
                  }`}
              >
                {axis}
              </button>
            ))}
            <button
              type="button"
              title="Flip clip direction"
              onClick={() =>
                setClipPlane({ inverted: !clipPlane.inverted, enabled: true })
              }
              className="ml-auto flex items-center gap-1 border border-stark-border px-1.5 py-0.5 text-stark-muted hover:text-stark-text"
            >
              <FlipHorizontal2 className="h-3 w-3" />
              <span>Flip</span>
            </button>
          </div>
          <input
            type="range"
            min={-5}
            max={5}
            step={0.05}
            value={clipPlane.offset}
            onChange={(e) =>
              setClipPlane({
                offset: Number(e.target.value),
                enabled: true,
              })
            }
            className="w-40 accent-stark-accent"
          />
          <div className="text-[9px] text-stark-dim">
            Offset: {clipPlane.offset.toFixed(2)} {formatUnitShort(unitSystem)} (non-destructive)
          </div>
        </div>
      )}
        </div>
      </div>
      )}

      {/* Pending Annotation Popover */}
      {pendingAnnotationPos && (
        <form
          onSubmit={(e) => void handleAnnotationSubmit(e)}
          onClick={(e) => e.stopPropagation()}
          className="absolute left-1/2 top-16 z-30 w-72 -translate-x-1/2 space-y-2 border border-stark-accent bg-stark-panel p-3 font-mono text-[11px] shadow-xl"
        >
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-semibold text-stark-accent">
              <MessageSquarePlus className="h-3.5 w-3.5" />
              <span>NEW ANNOTATION</span>
            </span>
            <button
              type="button"
              onClick={() => setPendingAnnotationPos(null)}
              className="text-stark-dim hover:text-stark-text"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="text-[10px] text-stark-dim">
            Pos: ({pendingAnnotationPos[0].toFixed(2)},{" "}
            {pendingAnnotationPos[1].toFixed(2)},{" "}
            {pendingAnnotationPos[2].toFixed(2)})
          </div>
          <input
            type="text"
            required
            placeholder="Annotation label"
            value={annLabel}
            onChange={(e) => setAnnLabel(e.target.value)}
            className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-stark-text"
          />
          <textarea
            rows={2}
            placeholder="Optional measurement or engineering note"
            value={annNote}
            onChange={(e) => setAnnNote(e.target.value)}
            className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-stark-text"
          />
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => setPendingAnnotationPos(null)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={createAnnotationMutation.isPending}
            >
              Place Pin
            </Button>
          </div>
        </form>
      )}

      {/* Selected Points Action Bar */}
      {selectedPointIndices.length > 0 && selectionPointCloudNodeId && (
        <div
          onClick={(e) => e.stopPropagation()}
          className="absolute bottom-11 left-1/2 z-20 flex -translate-x-1/2 flex-wrap items-center gap-1.5 border border-stark-warn/60 bg-stark-canvas/95 px-2.5 py-1.5 font-mono text-[10px] shadow-lg"
        >
          <span className="font-semibold text-stark-warn">
            {selectedPointIndices.length.toLocaleString()} PTS SELECTED
          </span>
          <button
            type="button"
            disabled={geometryEditMutation.isPending}
            onClick={() => void handleQuickPointOp("crop")}
            className="flex items-center gap-1 border border-stark-borderStrong bg-stark-panel px-2 py-0.5 text-stark-text hover:border-stark-accent hover:text-stark-accent"
          >
            <Crop className="h-3 w-3" />
            <span>Crop</span>
          </button>
          <button
            type="button"
            disabled={geometryEditMutation.isPending}
            onClick={() => void handleQuickPointOp("hide_points")}
            className="flex items-center gap-1 border border-stark-borderStrong bg-stark-panel px-2 py-0.5 text-stark-text hover:border-stark-warn hover:text-stark-warn"
          >
            <EyeOff className="h-3 w-3" />
            <span>Hide</span>
          </button>
          <button
            type="button"
            disabled={geometryEditMutation.isPending}
            onClick={() => void handleQuickPointOp("delete_points")}
            className="flex items-center gap-1 border border-stark-fault/60 bg-stark-panel px-2 py-0.5 text-stark-fault hover:bg-stark-fault/15"
          >
            <Trash2 className="h-3 w-3" />
            <span>Delete</span>
          </button>
          {activeCloudEntry && (
            <button
              type="button"
              onClick={() =>
                invertPointSelection(
                  activeCloudEntry.totalPoints,
                  activeCloudEntry.hiddenMask
                )
              }
              className="flex items-center gap-1 border border-stark-border px-1.5 py-0.5 text-stark-muted hover:text-stark-text"
            >
              <Scissors className="h-3 w-3" />
              <span>Invert</span>
            </button>
          )}
          {previousPointIndices.length > 0 && (
            <button
              type="button"
              onClick={restorePreviousPointSelection}
              className="flex items-center gap-1 border border-stark-border px-1.5 py-0.5 text-stark-muted hover:text-stark-text"
            >
              <History className="h-3 w-3" />
              <span>Restore</span>
            </button>
          )}
          <button
            type="button"
            onClick={clearPointSelection}
            className="px-1.5 py-0.5 text-stark-dim hover:text-stark-text"
          >
            Clear
          </button>
        </div>
      )}

      {/* Bottom-left Legend & Live Viewport Telemetry (Advanced Mode) */}
      {interactionMode === "advanced" && viewportViewMode !== "2d" && (
        <div
          className={`pointer-events-none absolute bottom-3 flex flex-wrap items-center gap-3 border border-stark-border bg-stark-surface/85 px-2.5 py-1 font-mono text-[10px] ${
            viewportViewMode === "split" ? "left-[calc(50%+0.75rem)]" : "left-3"
          }`}
        >
          <span className="text-stark-fault">X RIGHT</span>
          <span className="text-stark-ok">Y UP</span>
          <span className="text-stark-accent">Z FORWARD</span>
          {showCameras && hasRenderableGeometry && (
            <span className="text-stark-warn">△ CAMERAS</span>
          )}
          {perfMetrics && (
            <span className="border-l border-stark-border pl-2.5 text-stark-muted">
              {perfMetrics.fps} FPS · {perfMetrics.drawCalls} DC ·{" "}
              {perfMetrics.triangles.toLocaleString()} Tris · {perfMetrics.geometries} Geo ·{" "}
              {perfMetrics.textures} Tex
            </span>
          )}
        </div>
      )}

      {/* Friendly Empty State + First-Time Onboarding */}
      {webglSupported && (
        <ViewportOnboardingOverlay
          projectName={projectName}
          hasRenderableGeometry={hasRenderableGeometry}
          hasSelection={Boolean(selectedNode)}
          assetCount={assetCount}
          onQuickAddShape={onQuickAddShape}
          onQuickAddWall={onQuickAddWall}
          onOpenElements={onOpenElements}
          onOpenTemplates={onOpenTemplates}
          onOpenAI={onOpenAI}
          onOpenAssets={onOpenAssets}
          onOpenReconstruct={onOpenReconstruct}
        />
      )}
    </div>
  );
}
