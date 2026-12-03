"use client";

import { useEffect, useState, type FormEvent } from "react";
import type { SceneNode } from "@stark/scene-schema";
import type {
  ArchitecturalComponentType,
  ArchitecturalMaterialType,
  Project,
  Representation,
  ScaleStatus,
} from "@stark/shared-types";
import {
  BookmarkPlus,
  Copy,
  Crop,
  Download,
  Eye,
  EyeOff,
  GitCompare,
  Lock,
  Merge,
  Network,
  Ruler,
  Scissors,
  Sliders,
  Sparkles,
  Tag,
  Trash2,
  Unlock,
} from "lucide-react";
import * as THREE from "three";

import {
  formatCategoryLabel,
  formatTimestamp,
  formatUnitShort,
} from "@/components/projects/project-meta";
import { Badge, Button } from "@/components/ui";
import {
  downloadAuthenticatedFile,
  getNodeExportUrl,
  getRepresentationContentUrl,
  type ExportModelFormat,
} from "@/lib/api";
import {
  useAlignRepresentationMutation,
  useCorrectSegmentMutation,
  useCreateArchitecturalComponentMutation,
  useGenerateRepresentationMutation,
  useGeometryEditMutation,
  useMeshMeasurementsQuery,
  useSegmentSceneMutation,
  useTaxonomyQuery,
  useUpdateArchitecturalComponentMutation,
  useUpdateSceneNodeMutation,
} from "@/lib/queries";
import {
  useWorkspaceStore,
  type MeshRenderMode,
  type PointCloudColorMode,
} from "@/stores/workspace-store";
import { computeMeasureReadout } from "./ViewportEditOverlays";
import { MaterialInspectorSection } from "./MaterialInspectorSection";
import { ComponentInstanceCard } from "./ComponentInstanceCard";
import { ParametricObjectInspector } from "./ParametricObjectInspector";
import { SimpleObjectInspector } from "./SimpleObjectInspector";

function quatToDegEuler(q: {
  x: number;
  y: number;
  z: number;
  w: number;
}): [number, number, number] {
  const euler = new THREE.Euler().setFromQuaternion(
    new THREE.Quaternion(q.x, q.y, q.z, q.w),
    "XYZ"
  );
  return [
    Number(((euler.x * 180) / Math.PI).toFixed(2)),
    Number(((euler.y * 180) / Math.PI).toFixed(2)),
    Number(((euler.z * 180) / Math.PI).toFixed(2)),
  ];
}

function degEulerToQuat(rx: number, ry: number, rz: number) {
  const euler = new THREE.Euler(
    (rx * Math.PI) / 180,
    (ry * Math.PI) / 180,
    (rz * Math.PI) / 180,
    "XYZ"
  );
  const q = new THREE.Quaternion().setFromEuler(euler);
  return {
    x: Number(q.x.toFixed(6)),
    y: Number(q.y.toFixed(6)),
    z: Number(q.z.toFixed(6)),
    w: Number(q.w.toFixed(6)),
  };
}

export function NodeAndDisplayInspector({
  projectId,
  project,
  sceneName,
  sceneCount,
  nodes,
  selectedNode,
  representation,
  totalAssets,
  scaleStatus = "arbitrary",
}: {
  projectId: string;
  project: Project;
  sceneName: string;
  sceneCount: number;
  nodes: SceneNode[];
  selectedNode: SceneNode | null;
  representation: Representation | null;
  totalAssets: number;
  scaleStatus?: ScaleStatus;
}) {
  const {
    interactionMode,
    pointCloudColorMode,
    pointCloudUniformColor,
    pointSize,
    pointSizeAttenuation,
    meshRenderMode,
    meshShowEdges,
    meshSurfaceColor,
    showBoundingBoxes,
    transformSpace,
    snapEnabled,
    translationSnap,
    rotationSnapDeg,
    selectedPointIndices,
    previousPointIndices,
    selectionPointCloudNodeId,
    selectRegionRadius,
    clipPlane,
    measureMode,
    measurePoints,
    setPointCloudColorMode,
    setPointCloudUniformColor,
    setPointSize,
    setPointSizeAttenuation,
    setMeshRenderMode,
    setMeshShowEdges,
    setMeshSurfaceColor,
    toggleBoundingBoxes,
    setTransformSpace,
    setSnapEnabled,
    setTranslationSnap,
    setRotationSnapDeg,
    clearPointSelection,
    restorePreviousPointSelection,
    setSelectRegionRadius,
    setClipPlane,
    setSaveAsAssetModalOpen,
    setSaveStatus,
  } = useWorkspaceStore();

  const updateNodeMutation = useUpdateSceneNodeMutation(projectId);
  const geometryEditMutation = useGeometryEditMutation(projectId);
  const taxonomyQuery = useTaxonomyQuery(projectId);
  const generateRepMutation = useGenerateRepresentationMutation(projectId);
  const segmentMutation = useSegmentSceneMutation(projectId);
  const correctSegmentMutation = useCorrectSegmentMutation(projectId);
  const alignMutation = useAlignRepresentationMutation(projectId);
  const createComponentMutation = useCreateArchitecturalComponentMutation(projectId);
  const updateComponentMutation = useUpdateArchitecturalComponentMutation(projectId);

  const [segCategory, setSegCategory] = useState("");
  const [segNote, setSegNote] = useState("");
  const [alignTargetId, setAlignTargetId] = useState("");
  const [alignFeedback, setAlignFeedback] = useState<string | null>(null);

  const [compType, setCompType] = useState<ArchitecturalComponentType>("exterior_wall");
  const [compMaterial, setCompMaterial] = useState<ArchitecturalMaterialType>("painted_wall");
  const [compW, setCompW] = useState("2.4");
  const [compH, setCompH] = useState("2.6");
  const [compD, setCompD] = useState("0.25");
  const [newCompType, setNewCompType] = useState<ArchitecturalComponentType>("door");
  const [newCompMat, setNewCompMat] = useState<ArchitecturalMaterialType>("wood");
  const [newCompW, setNewCompW] = useState("1.05");
  const [newCompH, setNewCompH] = useState("2.15");
  const [newCompD, setNewCompD] = useState("0.18");

  const isMeshSelected =
    selectedNode?.nodeType === "mesh" && Boolean(representation?.id);
  const meshMeasureQuery = useMeshMeasurementsQuery(
    projectId,
    representation?.id ?? null,
    isMeshSelected && interactionMode === "advanced"
  );

  const [tx, setTx] = useState("0");
  const [ty, setTy] = useState("0");
  const [tz, setTz] = useState("0");
  const [rx, setRx] = useState("0");
  const [ry, setRy] = useState("0");
  const [rz, setRz] = useState("0");
  const [sx, setSx] = useState("1");
  const [sy, setSy] = useState("1");
  const [sz, setSz] = useState("1");

  // Geometry op parameters
  const [voxelSize, setVoxelSize] = useState("0.04");
  const [noiseNeighbors, setNoiseNeighbors] = useState("16");
  const [noiseStdRatio, setNoiseStdRatio] = useState("2.0");
  const [mergeTargetId, setMergeTargetId] = useState("");
  const [subDx, setSubDx] = useState("0");
  const [subDy, setSubDy] = useState("0");
  const [subDz, setSubDz] = useState("0");
  const [subScale, setSubScale] = useState("1");
  const [opError, setOpError] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedNode) return;
    const t = selectedNode.transform?.translation ?? { x: 0, y: 0, z: 0 };
    const r = selectedNode.transform?.rotation ?? { x: 0, y: 0, z: 0, w: 1 };
    const s = selectedNode.transform?.scale ?? { x: 1, y: 1, z: 1 };
    const [ex, ey, ez] = quatToDegEuler(r);

    setTx(String(t.x));
    setTy(String(t.y));
    setTz(String(t.z));
    setRx(String(ex));
    setRy(String(ey));
    setRz(String(ez));
    setSx(String(s.x));
    setSy(String(s.y));
    setSz(String(s.z));
  }, [selectedNode]);

  const handleApplyTransform = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedNode || selectedNode.locked) return;
    setSaveStatus("saving");
    try {
      await updateNodeMutation.mutateAsync({
        nodeId: selectedNode.id,
        input: {
          transform: {
            translation: {
              x: Number.parseFloat(tx) || 0,
              y: Number.parseFloat(ty) || 0,
              z: Number.parseFloat(tz) || 0,
            },
            rotation: degEulerToQuat(
              Number.parseFloat(rx) || 0,
              Number.parseFloat(ry) || 0,
              Number.parseFloat(rz) || 0
            ),
            scale: {
              x: Number.parseFloat(sx) || 1,
              y: Number.parseFloat(sy) || 1,
              z: Number.parseFloat(sz) || 1,
            },
          },
        },
      });
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus(
        "save_failed",
        err instanceof Error ? err.message : "Failed to save transform"
      );
    }
  };

  const runGeometryOp = async (
    payload: Parameters<typeof geometryEditMutation.mutateAsync>[0],
    clearSel = false
  ) => {
    setOpError(null);
    setSaveStatus("saving");
    try {
      await geometryEditMutation.mutateAsync(payload);
      if (clearSel) clearPointSelection();
      setSaveStatus("saved");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Geometry operation failed";
      setOpError(msg);
      setSaveStatus("save_failed", msg);
    }
  };

  const hiddenCount = Array.isArray(selectedNode?.metadata?.hiddenPointIndices)
    ? (selectedNode.metadata.hiddenPointIndices as number[]).length
    : 0;

  const hasActivePointSelection =
    Boolean(selectedNode) &&
    selectedNode?.nodeType === "point_cloud" &&
    selectionPointCloudNodeId === selectedNode?.id &&
    selectedPointIndices.length > 0;

  const otherPointClouds = nodes.filter(
    (n) => n.nodeType === "point_cloud" && n.id !== selectedNode?.id
  );

  const bboxDims = selectedNode?.bounds
    ? {
        w: Math.abs(selectedNode.bounds.max.x - selectedNode.bounds.min.x),
        h: Math.abs(selectedNode.bounds.max.y - selectedNode.bounds.min.y),
        d: Math.abs(selectedNode.bounds.max.z - selectedNode.bounds.min.z),
      }
    : null;

  const unitShort = formatUnitShort(project.unitSystem);
  const activeMeasure = computeMeasureReadout(measureMode, measurePoints);

  const paramSpec = (selectedNode?.metadata?.parametricComponent as Record<string, unknown> | undefined) ?? undefined;
  const selectedCompType =
    (paramSpec?.componentType as ArchitecturalComponentType | undefined) ??
    (selectedNode?.metadata?.componentType as ArchitecturalComponentType | undefined);
  const selectedCompMat =
    (paramSpec?.material as ArchitecturalMaterialType | undefined) ??
    (selectedNode?.metadata?.material as ArchitecturalMaterialType | undefined);

  const selectedNodeId = selectedNode?.id ?? null;
  const specW = typeof paramSpec?.width === "number" ? paramSpec.width : bboxDims?.w;
  const specH = typeof paramSpec?.height === "number" ? paramSpec.height : bboxDims?.h;
  const specD = typeof paramSpec?.thickness === "number" ? paramSpec.thickness : bboxDims?.d;

  useEffect(() => {
    if (!selectedNodeId) return;
    if (selectedCompType) setCompType(selectedCompType);
    if (selectedCompMat) setCompMaterial(selectedCompMat);
    if (specW) setCompW(specW.toFixed(2));
    if (specH) setCompH(specH.toFixed(2));
    if (specD) setCompD(specD.toFixed(2));
  }, [selectedNodeId, selectedCompType, selectedCompMat, specW, specH, specD]);

  const handleDownload = async (url: string, filename: string) => {
    setOpError(null);
    try {
      await downloadAuthenticatedFile(url, filename);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Download failed";
      setOpError(msg);
      setSaveStatus("save_failed", msg);
    }
  };

  const handleToggleIsolateSelected = async () => {
    if (!selectedNode) return;
    const siblings = nodes.filter(
      (n) =>
        n.id !== selectedNode.id &&
        (n.nodeType === "mesh" || n.nodeType === "point_cloud") &&
        Boolean(n.metadata?.isExtractedComponent || n.metadata?.parametricComponent)
    );
    const anyVisibleSibling = siblings.some((s) => s.visible);
    setSaveStatus("saving");
    try {
      await updateNodeMutation.mutateAsync({
        nodeId: selectedNode.id,
        input: { visible: true },
      });
      for (const sib of siblings) {
        await updateNodeMutation.mutateAsync({
          nodeId: sib.id,
          input: { visible: !anyVisibleSibling },
        });
      }
      setSaveStatus("saved");
    } catch (err) {
      setSaveStatus("save_failed", err instanceof Error ? err.message : "Failed");
    }
  };

  if (interactionMode === "simple") {
    return (
      <SimpleObjectInspector
        projectId={projectId}
        project={project}
        sceneName={sceneName}
        nodes={nodes}
        selectedNode={selectedNode}
        representation={representation}
        scaleStatus={scaleStatus}
      />
    );
  }

  return (
    <div className="space-y-4 font-mono text-[11px]">
      {selectedNode ? (
        <>
          {/* Selected Scene Node Info */}
          <div>
            <div className="mb-1.5 flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-dim">
              <span>Object Inspector</span>
              <Badge tone="accent">{selectedNode.nodeType}</Badge>
            </div>
            <div className="space-y-1.5 border border-stark-border bg-stark-panel p-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-semibold text-stark-text">
                  {selectedNode.name}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    void updateNodeMutation.mutateAsync({
                      nodeId: selectedNode.id,
                      input: { locked: !selectedNode.locked },
                    })
                  }
                  className="flex items-center gap-1 border border-stark-border px-1.5 py-0.5 text-[10px] text-stark-muted hover:text-stark-text"
                >
                  {selectedNode.locked ? (
                    <>
                      <Lock className="h-3 w-3 text-stark-warn" />
                      <span>Locked</span>
                    </>
                  ) : (
                    <>
                      <Unlock className="h-3 w-3" />
                      <span>Unlocked</span>
                    </>
                  )}
                </button>
              </div>
              {representation && (
                <div className="space-y-1 border-t border-stark-border pt-1.5 text-[10px] text-stark-muted">
                  <div className="flex justify-between">
                    <span>FORMAT</span>
                    <span className="uppercase text-stark-text">
                      {representation.format} ({representation.kind})
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span>ELEMENTS</span>
                    <span className="text-stark-text">
                      {representation.elementCount?.toLocaleString() ?? "—"}
                    </span>
                  </div>
                  {hiddenCount > 0 && (
                    <div className="flex justify-between text-stark-warn">
                      <span>HIDDEN POINTS</span>
                      <span>{hiddenCount.toLocaleString()}</span>
                    </div>
                  )}
                  <div className="flex justify-between">
                    <span>EVIDENCE</span>
                    <span className="uppercase text-stark-accent">
                      {String(
                        (selectedNode.metadata?.evidenceType as string | undefined) ??
                          ((representation.metadata?.provenance as { evidenceType?: string } | undefined)
                            ?.evidenceType) ??
                          "photogrammetric"
                      ).replace("_", " ")}
                    </span>
                  </div>
                  {typeof selectedNode.metadata?.confidence === "number" && (
                    <div className="flex justify-between">
                      <span>CONFIDENCE</span>
                      <span className="text-stark-ok">
                        {Math.round(selectedNode.metadata.confidence * 100)}%
                      </span>
                    </div>
                  )}
                  {representation.kind === "gaussian_splat" && (
                    <div className="border border-stark-warn/40 bg-stark-warn/10 p-1.5 text-[9px] text-stark-warn">
                      Visual radiance splat representation; cannot automatically convert to an editable CAD mesh.
                    </div>
                  )}
                  <div className="mt-1.5 space-y-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        void handleDownload(
                          getRepresentationContentUrl(projectId, representation.id),
                          `${(selectedNode.name || "representation").replace(/[^a-z0-9._-]+/gi, "_")}.${representation.format.toLowerCase()}`
                        )
                      }
                      className="inline-flex w-full items-center justify-center gap-1.5 border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[10px] text-stark-text hover:border-stark-accent hover:text-stark-accent"
                    >
                      <Download className="h-3 w-3" />
                      <span>Export Source {representation.format.toUpperCase()}</span>
                    </button>
                    {(selectedNode.nodeType === "mesh" ||
                      selectedNode.nodeType === "group" ||
                      representation.format.toLowerCase() === "glb") && (
                      <div className="space-y-1 border-t border-stark-border pt-1.5">
                        <div className="text-[9px] uppercase text-stark-dim">
                          Export Object Format
                        </div>
                        <div className="grid grid-cols-5 gap-1">
                          {(["glb", "gltf", "obj", "stl", "ply"] as ExportModelFormat[]).map(
                            (fmt) => (
                              <button
                                key={fmt}
                                type="button"
                                onClick={() =>
                                  void handleDownload(
                                    getNodeExportUrl(projectId, selectedNode.id, fmt),
                                    `${(selectedNode.name || "object").replace(/[^a-z0-9._-]+/gi, "_")}.${fmt}`
                                  )
                                }
                                className="border border-stark-borderStrong bg-stark-surface py-1 text-center text-[9px] uppercase text-stark-muted hover:border-stark-accent hover:text-stark-accent"
                              >
                                {fmt}
                              </button>
                            )
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}
              {(selectedNode.nodeType === "mesh" ||
                selectedNode.nodeType === "group" ||
                Boolean(selectedNode.representationId)) && (
                <button
                  type="button"
                  onClick={() => setSaveAsAssetModalOpen(true)}
                  className="mt-2 inline-flex w-full items-center justify-center gap-1.5 border border-cyan-500/50 bg-cyan-500/10 px-2 py-1.5 text-[10px] text-cyan-300 hover:bg-cyan-500/20"
                >
                  <BookmarkPlus className="h-3.5 w-3.5" />
                  <span>Save to My Assets Library</span>
                </button>
              )}
            </div>
          </div>

          {/* Phase 2: Parametric Primitive / Construction Inspector */}
          {(selectedNode.assetDefinitionId || selectedNode.parametricConfig) && (
            <ParametricObjectInspector
              projectId={projectId}
              node={selectedNode}
              projectUnitSystem={project.unitSystem}
            />
          )}

          {/* Phase 5: Materials, PBR Textures & Appearance Editor */}
          {(selectedNode.nodeType === "mesh" ||
            Boolean(selectedNode.representationId)) && (
            <MaterialInspectorSection projectId={projectId} node={selectedNode} />
          )}

          {selectedNode.assetDefinitionId && (
            <ComponentInstanceCard
              projectId={projectId}
              node={selectedNode}
              nodes={nodes}
            />
          )}

          {/* Phase 7 Multi-Representation, Segmentation & Alignment */}
          {(selectedNode.nodeType === "point_cloud" ||
            selectedNode.nodeType === "mesh" ||
            selectedNode.nodeType === "gaussian_splat") && (
            <div className="space-y-2 border-t border-stark-border pt-3">
              <div className="flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-dim">
                <span>Representations &amp; Semantics</span>
                <Network className="h-3 w-3 text-stark-accent" />
              </div>

              <div className="space-y-2 border border-stark-border bg-stark-panel p-2.5">
                {selectedNode.nodeType === "point_cloud" && (
                  <>
                    <div className="grid grid-cols-2 gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={generateRepMutation.isPending}
                        onClick={() =>
                          void generateRepMutation.mutateAsync({
                            sourceNodeId: selectedNode.id,
                            targetKind: "spatial_graph",
                          })
                        }
                      >
                        <Network className="h-3 w-3" />
                        <span>Spatial Graph</span>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={generateRepMutation.isPending}
                        onClick={() =>
                          void generateRepMutation.mutateAsync({
                            sourceNodeId: selectedNode.id,
                            targetKind: "gaussian_splat",
                          })
                        }
                      >
                        <Sparkles className="h-3 w-3" />
                        <span>Gaussian Splat</span>
                      </Button>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={generateRepMutation.isPending}
                        onClick={() =>
                          void generateRepMutation
                            .mutateAsync({
                              sourceNodeId: selectedNode.id,
                              targetKind: "triangle_mesh",
                            })
                            .catch((err) =>
                              setOpError(err instanceof Error ? err.message : "Mesh generation failed")
                            )
                        }
                      >
                        <span>Build Mesh (GLB)</span>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="primary"
                        disabled={segmentMutation.isPending}
                        onClick={() =>
                          void segmentMutation.mutateAsync({
                            nodeId: selectedNode.id,
                          })
                        }
                      >
                        <Tag className="h-3 w-3" />
                        <span>Segment Objects</span>
                      </Button>
                    </div>
                  </>
                )}

                {selectedNode.nodeType === "mesh" && !selectedNode.metadata?.isExtractedComponent && (
                  <Button
                    type="button"
                    size="sm"
                    variant="primary"
                    className="w-full"
                    disabled={segmentMutation.isPending}
                    onClick={() =>
                      void segmentMutation
                        .mutateAsync({
                          nodeId: selectedNode.id,
                          extractComponents: true,
                          textureResolution: 1024,
                        })
                        .catch((err) =>
                          setOpError(err instanceof Error ? err.message : "Component extraction failed")
                        )
                    }
                  >
                    <Tag className="h-3 w-3" />
                    <span>Extract Building Components</span>
                  </Button>
                )}

                {selectedNode.nodeType === "mesh" && (
                  <div className="space-y-2 border-t border-stark-border pt-2">
                    <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-stark-accent">
                      <span>Architectural Component &amp; Material</span>
                      <button
                        type="button"
                        onClick={() => void handleToggleIsolateSelected()}
                        className="border border-stark-borderStrong px-1.5 py-0.5 text-[9px] text-stark-text hover:border-stark-accent"
                      >
                        Isolate / Show All
                      </button>
                    </div>

                    <div className="grid grid-cols-2 gap-1.5">
                      <label className="space-y-0.5 text-[9px] text-stark-dim">
                        <span>COMPONENT TYPE</span>
                        <select
                          aria-label="Component type"
                          value={compType}
                          onChange={(e) => setCompType(e.target.value as ArchitecturalComponentType)}
                          className="w-full border border-stark-borderStrong bg-stark-surface px-1 py-1 text-[10px] text-stark-text"
                        >
                          <option value="exterior_wall">Exterior Wall</option>
                          <option value="interior_wall">Interior Wall</option>
                          <option value="floor">Floor</option>
                          <option value="ceiling">Ceiling</option>
                          <option value="roof">Roof</option>
                          <option value="window">Window</option>
                          <option value="door">Door</option>
                          <option value="garage_door">Garage Door</option>
                          <option value="balcony">Balcony</option>
                          <option value="railing">Railing</option>
                          <option value="column">Column</option>
                          <option value="stairs">Stairs</option>
                          <option value="terrain">Terrain</option>
                        </select>
                      </label>

                      <label className="space-y-0.5 text-[9px] text-stark-dim">
                        <span>PBR MATERIAL</span>
                        <select
                          aria-label="PBR material"
                          value={compMaterial}
                          onChange={(e) => setCompMaterial(e.target.value as ArchitecturalMaterialType)}
                          className="w-full border border-stark-borderStrong bg-stark-surface px-1 py-1 text-[10px] text-stark-text"
                        >
                          <option value="concrete">Concrete</option>
                          <option value="stone">Stone</option>
                          <option value="wood">Wood</option>
                          <option value="glass">Glass</option>
                          <option value="metal">Metal</option>
                          <option value="painted_wall">Painted Wall</option>
                          <option value="roofing">Roofing</option>
                          <option value="terrain_grass">Grass / Terrain</option>
                        </select>
                      </label>
                    </div>

                    <div className="grid grid-cols-3 gap-1">
                      <label className="space-y-0.5 text-[9px] text-stark-dim">
                        <span>WIDTH ({unitShort})</span>
                        <input
                          type="number"
                          step="0.05"
                          value={compW}
                          onChange={(e) => setCompW(e.target.value)}
                          className="w-full border border-stark-border bg-stark-surface px-1 py-0.5 text-[10px] text-stark-text"
                        />
                      </label>
                      <label className="space-y-0.5 text-[9px] text-stark-dim">
                        <span>HEIGHT ({unitShort})</span>
                        <input
                          type="number"
                          step="0.05"
                          value={compH}
                          onChange={(e) => setCompH(e.target.value)}
                          className="w-full border border-stark-border bg-stark-surface px-1 py-0.5 text-[10px] text-stark-text"
                        />
                      </label>
                      <label className="space-y-0.5 text-[9px] text-stark-dim">
                        <span>THICK ({unitShort})</span>
                        <input
                          type="number"
                          step="0.05"
                          value={compD}
                          onChange={(e) => setCompD(e.target.value)}
                          className="w-full border border-stark-border bg-stark-surface px-1 py-0.5 text-[10px] text-stark-text"
                        />
                      </label>
                    </div>

                    <div className="grid grid-cols-2 gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={updateComponentMutation.isPending || selectedNode.locked}
                        onClick={() =>
                          void updateComponentMutation
                            .mutateAsync({
                              nodeId: selectedNode.id,
                              input: {
                                material: compMaterial,
                              },
                            })
                            .catch((err) =>
                              setOpError(err instanceof Error ? err.message : "Material update failed")
                            )
                        }
                      >
                        Apply Material
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="primary"
                        disabled={updateComponentMutation.isPending || selectedNode.locked}
                        onClick={() =>
                          void updateComponentMutation
                            .mutateAsync({
                              nodeId: selectedNode.id,
                              input: {
                                componentType: compType,
                                material: compMaterial,
                                width: Number.parseFloat(compW) || undefined,
                                height: Number.parseFloat(compH) || undefined,
                                thickness: Number.parseFloat(compD) || undefined,
                              },
                            })
                            .catch((err) =>
                              setOpError(err instanceof Error ? err.message : "Component update failed")
                            )
                        }
                      >
                        Update / Replace
                      </Button>
                    </div>
                    <p className="rounded-starkSm border border-stark-border bg-stark-surface/70 px-2 py-1 text-[10px] leading-snug text-stark-dim">
                      Concept Design Aid: Dimensions and openings are geometrically validated for 3D layout; verify loads and code compliance independently before real-world construction.
                    </p>
                  </div>
                )}

                <div className="space-y-1.5 border-t border-stark-border pt-2">
                  <div className="text-[9px] uppercase tracking-wider text-stark-dim">
                    Add Parametric Component
                  </div>
                  <div className="grid grid-cols-2 gap-1">
                    <select
                      aria-label="New component type"
                      value={newCompType}
                      onChange={(e) => setNewCompType(e.target.value as ArchitecturalComponentType)}
                      className="border border-stark-border bg-stark-surface px-1 py-1 text-[10px] text-stark-text"
                    >
                      <option value="exterior_wall">Wall</option>
                      <option value="door">Door</option>
                      <option value="window">Window</option>
                      <option value="floor">Floor</option>
                      <option value="roof">Roof</option>
                      <option value="column">Column</option>
                      <option value="balcony">Balcony</option>
                      <option value="railing">Railing</option>
                      <option value="stairs">Stairs</option>
                      <option value="garage_door">Garage Door</option>
                    </select>
                    <select
                      aria-label="New component material"
                      value={newCompMat}
                      onChange={(e) => setNewCompMat(e.target.value as ArchitecturalMaterialType)}
                      className="border border-stark-border bg-stark-surface px-1 py-1 text-[10px] text-stark-text"
                    >
                      <option value="painted_wall">Painted Wall</option>
                      <option value="wood">Wood</option>
                      <option value="glass">Glass</option>
                      <option value="concrete">Concrete</option>
                      <option value="stone">Stone</option>
                      <option value="metal">Metal</option>
                      <option value="roofing">Roofing</option>
                      <option value="terrain_grass">Terrain Grass</option>
                    </select>
                  </div>
                  <div className="grid grid-cols-3 gap-1">
                    <input
                      type="number"
                      step="0.05"
                      value={newCompW}
                      onChange={(e) => setNewCompW(e.target.value)}
                      placeholder="W"
                      className="border border-stark-border bg-stark-surface px-1 py-0.5 text-[10px] text-stark-text"
                    />
                    <input
                      type="number"
                      step="0.05"
                      value={newCompH}
                      onChange={(e) => setNewCompH(e.target.value)}
                      placeholder="H"
                      className="border border-stark-border bg-stark-surface px-1 py-0.5 text-[10px] text-stark-text"
                    />
                    <input
                      type="number"
                      step="0.05"
                      value={newCompD}
                      onChange={(e) => setNewCompD(e.target.value)}
                      placeholder="D"
                      className="border border-stark-border bg-stark-surface px-1 py-0.5 text-[10px] text-stark-text"
                    />
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    className="w-full"
                    disabled={createComponentMutation.isPending}
                    onClick={() =>
                      void createComponentMutation
                        .mutateAsync({
                          componentType: newCompType,
                          material: newCompMat,
                          width: Number.parseFloat(newCompW) || 1.2,
                          height: Number.parseFloat(newCompH) || 2.1,
                          thickness: Number.parseFloat(newCompD) || 0.2,
                          position: {
                            x: 0,
                            y: (Number.parseFloat(newCompH) || 2.1) * 0.5,
                            z: 0,
                          },
                        })
                        .catch((err) =>
                          setOpError(err instanceof Error ? err.message : "Create component failed")
                        )
                    }
                  >
                    + Add Parametric Component
                  </Button>
                </div>

                {/* Manual Segmentation Category Correction */}
                {typeof selectedNode.metadata?.predictedCategory === "string" && (
                  <div className="space-y-1.5 border-t border-stark-border pt-2">
                    <div className="flex items-center justify-between text-[10px]">
                      <span className="text-stark-dim">PREDICTED LABEL</span>
                      <Badge
                        tone={selectedNode.metadata?.manuallyCorrected ? "ok" : "warn"}
                      >
                        {selectedNode.metadata.predictedCategory}
                      </Badge>
                    </div>
                    <select
                      aria-label="Correct segment category"
                      value={
                        segCategory ||
                        String(selectedNode.metadata.predictedCategory)
                      }
                      onChange={(e) => setSegCategory(e.target.value)}
                      className="w-full border border-stark-borderStrong bg-stark-surface px-1.5 py-1 text-[10px] text-stark-text"
                    >
                      {(taxonomyQuery.data?.categories ?? ["Unknown Object"]).map(
                        (cat) => (
                          <option key={cat} value={cat}>
                            {cat}
                          </option>
                        )
                      )}
                    </select>
                    <input
                      type="text"
                      placeholder="Optional verification note..."
                      value={segNote}
                      onChange={(e) => setSegNote(e.target.value)}
                      className="w-full border border-stark-border bg-stark-surface px-1.5 py-1 text-[10px] text-stark-text"
                    />
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      className="w-full"
                      disabled={correctSegmentMutation.isPending}
                      onClick={() =>
                        void correctSegmentMutation.mutateAsync({
                          nodeId: selectedNode.id,
                          input: {
                            predictedCategory:
                              segCategory ||
                              String(selectedNode.metadata.predictedCategory),
                            note: segNote || undefined,
                          },
                        })
                      }
                    >
                      Verify / Correct Segment
                    </Button>
                  </div>
                )}

                {/* ICP Coordinate Alignment */}
                {otherPointClouds.length > 0 &&
                  selectedNode.nodeType === "point_cloud" && (
                    <div className="space-y-1.5 border-t border-stark-border pt-2">
                      <div className="flex items-center gap-1 text-[10px] text-stark-dim">
                        <GitCompare className="h-3 w-3 text-stark-accent" />
                        <span>ALIGN COORDINATES (ICP)</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <select
                          aria-label="Alignment target reference"
                          value={alignTargetId}
                          onChange={(e) => setAlignTargetId(e.target.value)}
                          className="min-w-0 flex-1 border border-stark-border bg-stark-surface px-1 py-1 text-[10px] text-stark-text"
                        >
                          <option value="">Align to target...</option>
                          {otherPointClouds.map((n) => (
                            <option key={n.id} value={n.id}>
                              {n.name}
                            </option>
                          ))}
                        </select>
                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          disabled={
                            !alignTargetId || alignMutation.isPending || selectedNode.locked
                          }
                          onClick={() =>
                            void alignMutation
                              .mutateAsync({
                                sourceNodeId: selectedNode.id,
                                targetNodeId: alignTargetId,
                                mode: "icp",
                              })
                              .then((res) => {
                                const fit = res.alignment.fitness;
                                const rmse = res.alignment.inlierRmse;
                                setAlignFeedback(
                                  `ICP aligned (fitness=${fit}, rmse=${rmse})`
                                );
                              })
                          }
                        >
                          Align
                        </Button>
                      </div>
                      {alignFeedback && (
                        <div className="text-[9px] text-stark-ok">{alignFeedback}</div>
                      )}
                    </div>
                  )}
              </div>
            </div>
          )}

          {/* Transform Properties + Coordinate Space & Snapping */}
          <form
            onSubmit={(e) => void handleApplyTransform(e)}
            onChange={() => setSaveStatus("unsaved")}
            className="space-y-2"
          >
            <div className="flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-dim">
              <span>Transform</span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() =>
                    setTransformSpace(
                      transformSpace === "world" ? "local" : "world"
                    )
                  }
                  className="border border-stark-borderStrong bg-stark-panel px-1.5 py-0.5 text-[9px] text-stark-accent"
                >
                  {transformSpace.toUpperCase()}
                </button>
                <button
                  type="button"
                  onClick={() => setSnapEnabled(!snapEnabled)}
                  className={`border px-1.5 py-0.5 text-[9px] ${
                    snapEnabled
                      ? "border-stark-accent bg-stark-accentMuted text-stark-accent"
                      : "border-stark-border text-stark-muted"
                  }`}
                >
                  SNAP
                </button>
              </div>
            </div>

            {snapEnabled && (
              <div className="grid grid-cols-2 gap-1.5 border border-stark-border bg-stark-surface p-2 text-[10px]">
                <label className="flex items-center justify-between gap-1 text-stark-dim">
                  <span>Move</span>
                  <input
                    type="number"
                    step="0.05"
                    value={translationSnap}
                    onChange={(e) =>
                      setTranslationSnap(Number.parseFloat(e.target.value) || 0.1)
                    }
                    className="w-14 border border-stark-border bg-stark-panel px-1 text-right text-stark-text"
                  />
                </label>
                <label className="flex items-center justify-between gap-1 text-stark-dim">
                  <span>Rot°</span>
                  <input
                    type="number"
                    step="5"
                    value={rotationSnapDeg}
                    onChange={(e) =>
                      setRotationSnapDeg(Number.parseFloat(e.target.value) || 15)
                    }
                    className="w-14 border border-stark-border bg-stark-panel px-1 text-right text-stark-text"
                  />
                </label>
              </div>
            )}

            <div className="space-y-2 border border-stark-border bg-stark-panel p-2.5">
              <div>
                <div className="mb-1 text-[10px] text-stark-dim">
                  POSITION ({unitShort})
                </div>
                <div className="grid grid-cols-3 gap-1">
                  {[
                    ["X", tx, setTx],
                    ["Y", ty, setTy],
                    ["Z", tz, setTz],
                  ].map(([lbl, val, setter]) => (
                    <label
                      key={lbl as string}
                      className="flex items-center gap-1 border border-stark-border bg-stark-surface px-1.5 py-1"
                    >
                      <span className="text-[10px] text-stark-dim">
                        {lbl as string}
                      </span>
                      <input
                        type="number"
                        step="0.05"
                        disabled={selectedNode.locked}
                        value={val as string}
                        onChange={(e) =>
                          (setter as (v: string) => void)(e.target.value)
                        }
                        className="w-full bg-transparent text-right text-[11px] text-stark-text focus:outline-none disabled:opacity-50"
                      />
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1 text-[10px] text-stark-dim">
                  ROTATION (deg)
                </div>
                <div className="grid grid-cols-3 gap-1">
                  {[
                    ["X", rx, setRx],
                    ["Y", ry, setRy],
                    ["Z", rz, setRz],
                  ].map(([lbl, val, setter]) => (
                    <label
                      key={lbl as string}
                      className="flex items-center gap-1 border border-stark-border bg-stark-surface px-1.5 py-1"
                    >
                      <span className="text-[10px] text-stark-dim">
                        {lbl as string}
                      </span>
                      <input
                        type="number"
                        step="1"
                        disabled={selectedNode.locked}
                        value={val as string}
                        onChange={(e) =>
                          (setter as (v: string) => void)(e.target.value)
                        }
                        className="w-full bg-transparent text-right text-[11px] text-stark-text focus:outline-none disabled:opacity-50"
                      />
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1 text-[10px] text-stark-dim">SCALE</div>
                <div className="grid grid-cols-3 gap-1">
                  {[
                    ["X", sx, setSx],
                    ["Y", sy, setSy],
                    ["Z", sz, setSz],
                  ].map(([lbl, val, setter]) => (
                    <label
                      key={lbl as string}
                      className="flex items-center gap-1 border border-stark-border bg-stark-surface px-1.5 py-1"
                    >
                      <span className="text-[10px] text-stark-dim">
                        {lbl as string}
                      </span>
                      <input
                        type="number"
                        step="0.1"
                        disabled={selectedNode.locked}
                        value={val as string}
                        onChange={(e) =>
                          (setter as (v: string) => void)(e.target.value)
                        }
                        className="w-full bg-transparent text-right text-[11px] text-stark-text focus:outline-none disabled:opacity-50"
                      />
                    </label>
                  ))}
                </div>
              </div>

              <Button
                type="submit"
                size="sm"
                variant="primary"
                disabled={selectedNode.locked || updateNodeMutation.isPending}
                className="w-full"
              >
                APPLY TRANSFORM
              </Button>
            </div>
          </form>

          {/* Geometry Operations */}
          {!selectedNode.locked &&
            (selectedNode.nodeType === "point_cloud" ||
              selectedNode.nodeType === "mesh") && (
              <div className="space-y-2 border-t border-stark-border pt-3">
                <div className="flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-dim">
                  <span>Geometry Operations</span>
                  <Sparkles className="h-3 w-3 text-stark-accent" />
                </div>

                {opError && (
                  <div className="border border-stark-fault/60 bg-stark-fault/10 p-2 text-[10px] text-stark-fault">
                    {opError}
                  </div>
                )}

                <div className="space-y-2 border border-stark-border bg-stark-panel p-2.5">
                  <div className="grid grid-cols-2 gap-1.5">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      disabled={geometryEditMutation.isPending}
                      onClick={() =>
                        void runGeometryOp({
                          operation: "duplicate",
                          nodeId: selectedNode.id,
                        })
                      }
                    >
                      <Copy className="h-3 w-3" />
                      <span>Duplicate</span>
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      disabled={geometryEditMutation.isPending}
                      onClick={() =>
                        void runGeometryOp({
                          operation: "recalculate_normals",
                          nodeId: selectedNode.id,
                        })
                      }
                    >
                      <span>Recalc Normals</span>
                    </Button>
                  </div>

                  {selectedNode.nodeType === "point_cloud" && (
                    <>
                      {/* Region Selection Radius */}
                      <div className="flex items-center justify-between border-t border-stark-border pt-2 text-[10px]">
                        <span className="text-stark-dim">
                          SPHERE RADIUS ({unitShort})
                        </span>
                        <input
                          type="number"
                          step="0.05"
                          min="0.05"
                          value={selectRegionRadius}
                          onChange={(e) =>
                            setSelectRegionRadius(
                              Math.max(0.05, Number.parseFloat(e.target.value) || 0.25)
                            )
                          }
                          className="w-16 border border-stark-border bg-stark-surface px-1 py-0.5 text-right text-stark-text"
                        />
                      </div>

                      {/* Selection-dependent operations */}
                      <div className="space-y-1.5 border-t border-stark-border pt-2">
                        <div className="flex items-center justify-between text-[10px]">
                          <span className="text-stark-dim">POINT SELECTION</span>
                          <span className="text-stark-warn">
                            {hasActivePointSelection
                              ? `${selectedPointIndices.length} pts`
                              : "None"}
                          </span>
                        </div>
                        <div className="grid grid-cols-2 gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            disabled={
                              !hasActivePointSelection ||
                              geometryEditMutation.isPending
                            }
                            onClick={() =>
                              void runGeometryOp(
                                {
                                  operation: "crop",
                                  nodeId: selectedNode.id,
                                  indices: selectedPointIndices,
                                },
                                true
                              )
                            }
                          >
                            <Crop className="h-3 w-3" />
                            <span>Crop Region</span>
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            disabled={
                              !hasActivePointSelection ||
                              geometryEditMutation.isPending
                            }
                            onClick={() =>
                              void runGeometryOp(
                                {
                                  operation: "split",
                                  nodeId: selectedNode.id,
                                  indices: selectedPointIndices,
                                },
                                true
                              )
                            }
                          >
                            <Scissors className="h-3 w-3" />
                            <span>Split Segment</span>
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            disabled={
                              !hasActivePointSelection ||
                              geometryEditMutation.isPending
                            }
                            onClick={() =>
                              void runGeometryOp(
                                {
                                  operation: "hide_points",
                                  nodeId: selectedNode.id,
                                  indices: selectedPointIndices,
                                },
                                true
                              )
                            }
                          >
                            <EyeOff className="h-3 w-3" />
                            <span>Hide Pts</span>
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            disabled={
                              hiddenCount === 0 || geometryEditMutation.isPending
                            }
                            onClick={() =>
                              void runGeometryOp({
                                operation: "reveal_points",
                                nodeId: selectedNode.id,
                              })
                            }
                          >
                            <Eye className="h-3 w-3" />
                            <span>Reveal ({hiddenCount})</span>
                          </Button>
                        </div>
                        <div className="flex gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="danger"
                            className="flex-1"
                            disabled={
                              !hasActivePointSelection ||
                              geometryEditMutation.isPending
                            }
                            onClick={() =>
                              void runGeometryOp(
                                {
                                  operation: "delete_points",
                                  nodeId: selectedNode.id,
                                  indices: selectedPointIndices,
                                },
                                true
                              )
                            }
                          >
                            <Trash2 className="h-3 w-3" />
                            <span>Delete Selected</span>
                          </Button>
                          {previousPointIndices.length > 0 && (
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              onClick={restorePreviousPointSelection}
                            >
                              Restore Sel
                            </Button>
                          )}
                        </div>
                      </div>

                      {/* Subset Point Transform */}
                      {hasActivePointSelection && (
                        <div className="space-y-1.5 border-t border-stark-border pt-2">
                          <div className="text-[10px] text-stark-dim">
                            TRANSFORM SELECTED POINTS
                          </div>
                          <div className="grid grid-cols-4 gap-1 text-[10px]">
                            {[
                              ["dX", subDx, setSubDx],
                              ["dY", subDy, setSubDy],
                              ["dZ", subDz, setSubDz],
                              ["Scl", subScale, setSubScale],
                            ].map(([lbl, v, setter]) => (
                              <label
                                key={lbl as string}
                                className="flex flex-col border border-stark-border bg-stark-surface px-1 py-0.5"
                              >
                                <span className="text-[9px] text-stark-dim">
                                  {lbl as string}
                                </span>
                                <input
                                  type="number"
                                  step="0.1"
                                  value={v as string}
                                  onChange={(e) =>
                                    (setter as (s: string) => void)(
                                      e.target.value
                                    )
                                  }
                                  className="w-full bg-transparent text-right text-stark-text focus:outline-none"
                                />
                              </label>
                            ))}
                          </div>
                          <Button
                            type="button"
                            size="sm"
                            variant="primary"
                            className="w-full"
                            disabled={geometryEditMutation.isPending}
                            onClick={() =>
                              void runGeometryOp({
                                operation: "transform_points",
                                nodeId: selectedNode.id,
                                indices: selectedPointIndices,
                                transform: {
                                  translation: {
                                    x: Number.parseFloat(subDx) || 0,
                                    y: Number.parseFloat(subDy) || 0,
                                    z: Number.parseFloat(subDz) || 0,
                                  },
                                  rotation: { x: 0, y: 0, z: 0, w: 1 },
                                  scale: {
                                    x: Number.parseFloat(subScale) || 1,
                                    y: Number.parseFloat(subScale) || 1,
                                    z: Number.parseFloat(subScale) || 1,
                                  },
                                },
                              })
                            }
                          >
                            Apply to Selected Points
                          </Button>
                        </div>
                      )}

                      {/* Noise Removal & Voxel Downsampling */}
                      <div className="space-y-1.5 border-t border-stark-border pt-2">
                        <div className="flex items-center gap-1.5">
                          <input
                            type="number"
                            step="1"
                            min="4"
                            aria-label="Noise neighbor count"
                            value={noiseNeighbors}
                            onChange={(e) => setNoiseNeighbors(e.target.value)}
                            className="w-12 border border-stark-border bg-stark-surface px-1 py-0.5 text-right text-stark-text"
                          />
                          <input
                            type="number"
                            step="0.2"
                            min="0.5"
                            aria-label="Noise std ratio"
                            value={noiseStdRatio}
                            onChange={(e) => setNoiseStdRatio(e.target.value)}
                            className="w-12 border border-stark-border bg-stark-surface px-1 py-0.5 text-right text-stark-text"
                          />
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            className="flex-1"
                            disabled={geometryEditMutation.isPending}
                            onClick={() =>
                              void runGeometryOp({
                                operation: "remove_noise",
                                nodeId: selectedNode.id,
                                nbNeighbors:
                                  Number.parseInt(noiseNeighbors, 10) || 16,
                                stdRatio:
                                  Number.parseFloat(noiseStdRatio) || 2.0,
                              })
                            }
                          >
                            Remove Noise
                          </Button>
                        </div>

                        <div className="flex items-center gap-1.5">
                          <input
                            type="number"
                            step="0.01"
                            min="0.005"
                            aria-label="Voxel size"
                            value={voxelSize}
                            onChange={(e) => setVoxelSize(e.target.value)}
                            className="w-16 border border-stark-border bg-stark-surface px-1 py-0.5 text-right text-stark-text"
                          />
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            className="flex-1"
                            disabled={geometryEditMutation.isPending}
                            onClick={() =>
                              void runGeometryOp({
                                operation: "voxel_downsample",
                                nodeId: selectedNode.id,
                                voxelSize:
                                  Number.parseFloat(voxelSize) || 0.04,
                              })
                            }
                          >
                            Voxel Downsample
                          </Button>
                        </div>
                      </div>

                      {/* Merge Cloud */}
                      {otherPointClouds.length > 0 && (
                        <div className="flex items-center gap-1.5 border-t border-stark-border pt-2">
                          <select
                            aria-label="Merge target cloud"
                            value={mergeTargetId}
                            onChange={(e) => setMergeTargetId(e.target.value)}
                            className="min-w-0 flex-1 border border-stark-border bg-stark-surface px-1 py-1 text-[10px] text-stark-text"
                          >
                            <option value="">Select cloud to merge...</option>
                            {otherPointClouds.map((c) => (
                              <option key={c.id} value={c.id}>
                                {c.name}
                              </option>
                            ))}
                          </select>
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            disabled={
                              !mergeTargetId || geometryEditMutation.isPending
                            }
                            onClick={() =>
                              void runGeometryOp({
                                operation: "merge",
                                nodeId: selectedNode.id,
                                nodeIds: [selectedNode.id, mergeTargetId],
                              })
                            }
                          >
                            <Merge className="h-3 w-3" />
                            <span>Merge</span>
                          </Button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              </div>
            )}
        </>
      ) : (
        /* Project & Scene Summary when no node is selected */
        <div className="space-y-3">
          <div className="text-[10px] uppercase tracking-widest text-stark-dim">
            Project &amp; Scene
          </div>
          <dl className="space-y-1.5 border border-stark-border bg-stark-panel p-2.5">
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">PROJECT</dt>
              <dd className="truncate text-stark-text">{project.name}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">CATEGORY</dt>
              <dd className="text-stark-accent">
                {formatCategoryLabel(project.category)}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">SCENE</dt>
              <dd className="truncate text-stark-text">{sceneName}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">NODES / SCENES</dt>
              <dd className="text-stark-text">
                {nodes.length} / {sceneCount}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">ASSETS</dt>
              <dd className="text-stark-text">{totalAssets}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stark-dim">MODIFIED</dt>
              <dd className="text-stark-muted">
                {formatTimestamp(project.updatedAt)}
              </dd>
            </div>
          </dl>
        </div>
      )}

      {/* Measurements & Scale Confidence */}
      {(() => {
        const isCalibratedAsset =
          scaleStatus !== "arbitrary" ||
          Boolean(
            selectedNode?.assetDefinitionId ||
              selectedNode?.geometryType === "parametric" ||
              selectedNode?.metadata?.librarySlug ||
              selectedNode?.metadata?.parametricComponent
          );
        return (
          <div className="space-y-2 border-t border-stark-border pt-3">
            <div className="flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-dim">
              <span>Measurements</span>
              <Ruler className="h-3 w-3 text-stark-accent" />
            </div>
            <div className="space-y-1.5 border border-stark-border bg-stark-panel p-2.5 text-[10px]">
              <div className="flex justify-between">
                <span className="text-stark-dim">SCALE STATUS</span>
                <Badge tone={isCalibratedAsset ? "ok" : "warn"}>
                  {isCalibratedAsset ? "CALIBRATED" : scaleStatus.toUpperCase()} ({unitShort})
                </Badge>
              </div>
              {!isCalibratedAsset && (
                <div className="border border-stark-warn/40 bg-stark-warn/10 p-1.5 text-[9px] text-stark-warn">
                  Uncalibrated SfM scale: values reflect relative scene units, not
                  verified physical dimensions.
                </div>
              )}
              {bboxDims && (
                <div className="flex justify-between">
                  <span className="text-stark-dim">BBOX (W×H×D)</span>
                  <span className="text-stark-text">
                    {bboxDims.w.toFixed(2)} × {bboxDims.h.toFixed(2)} ×{" "}
                    {bboxDims.d.toFixed(2)} {unitShort}
                  </span>
                </div>
              )}
              {isMeshSelected && meshMeasureQuery.data && (
                <>
                  <div className="flex justify-between">
                    <span className="text-stark-dim">SURFACE AREA</span>
                    <span className="text-stark-accent">
                      {meshMeasureQuery.data.surfaceArea.toFixed(4)} {unitShort}²
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-stark-dim">TRIANGLES</span>
                    <span className="text-stark-text">
                      {meshMeasureQuery.data.triangleCount.toLocaleString()}
                    </span>
                  </div>
                </>
              )}
              {activeMeasure && (
                <div className="flex justify-between border-t border-stark-border pt-1">
                  <span className="text-stark-dim">
                    {measureMode === "distance" ? "PICKED DISTANCE" : "PICKED ANGLE"}
                  </span>
                  <span className="font-semibold text-stark-accent">
                    {activeMeasure.label}
                    {measureMode === "distance" ? ` ${unitShort}` : ""}
                  </span>
                </div>
              )}
            </div>
          </div>
        );
      })()}

      {/* Section Clip Plane */}
      <div className="space-y-2 border-t border-stark-border pt-3">
        <div className="flex items-center justify-between text-[10px] uppercase tracking-widest text-stark-dim">
          <span>Clip Plane</span>
          <label className="flex cursor-pointer items-center gap-1 text-[10px] text-stark-text">
            <input
              type="checkbox"
              checked={clipPlane.enabled}
              onChange={(e) => setClipPlane({ enabled: e.target.checked })}
              className="accent-stark-accent"
            />
            <span>Active</span>
          </label>
        </div>
        <div className="space-y-1.5 border border-stark-border bg-stark-panel p-2.5 text-[10px]">
          <div className="flex items-center justify-between">
            <span className="text-stark-dim">AXIS</span>
            <div className="flex gap-1">
              {(["x", "y", "z"] as const).map((axis) => (
                <button
                  key={axis}
                  type="button"
                  onClick={() => setClipPlane({ axis })}
                  className={`border px-2 py-0.5 uppercase ${
                    clipPlane.axis === axis
                      ? "border-stark-accent text-stark-accent"
                      : "border-stark-border text-stark-muted"
                  }`}
                >
                  {axis}
                </button>
              ))}
            </div>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-stark-dim">OFFSET ({unitShort})</span>
            <span className="text-stark-text">{clipPlane.offset.toFixed(2)}</span>
          </div>
          <input
            type="range"
            min={-5}
            max={5}
            step={0.05}
            value={clipPlane.offset}
            onChange={(e) =>
              setClipPlane({ offset: Number.parseFloat(e.target.value) })
            }
            className="w-full accent-stark-accent"
          />
        </div>
      </div>

      {/* Viewport Display Settings */}
      <div className="border-t border-stark-border pt-3">
        <div className="mb-2 flex items-center gap-1.5 text-[10px] uppercase tracking-widest text-stark-dim">
          <Sliders className="h-3 w-3 text-stark-accent" />
          <span>Display Settings</span>
        </div>

        <div className="space-y-3 border border-stark-border bg-stark-panel p-2.5">
          {/* Point Cloud Display */}
          <div className="space-y-2">
            <div className="text-[10px] uppercase text-stark-accent">
              Point Cloud
            </div>

            <div className="space-y-1">
              <label className="block text-[10px] text-stark-dim">
                COLOR MODE
              </label>
              <select
                aria-label="Point cloud color mode"
                value={pointCloudColorMode}
                onChange={(e) =>
                  setPointCloudColorMode(e.target.value as PointCloudColorMode)
                }
                className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
              >
                <option value="rgb">RGB Color</option>
                <option value="uniform">Uniform Color</option>
                <option value="confidence">Confidence / Elevation</option>
              </select>
            </div>

            {pointCloudColorMode === "uniform" && (
              <div className="flex items-center justify-between">
                <span className="text-[10px] text-stark-dim">
                  UNIFORM COLOR
                </span>
                <input
                  type="color"
                  aria-label="Uniform point color"
                  value={pointCloudUniformColor}
                  onChange={(e) => setPointCloudUniformColor(e.target.value)}
                  className="h-6 w-12 cursor-pointer border border-stark-border bg-stark-surface"
                />
              </div>
            )}

            <div className="space-y-1">
              <div className="flex justify-between text-[10px]">
                <span className="text-stark-dim">POINT SIZE</span>
                <span className="text-stark-text">{pointSize.toFixed(1)}</span>
              </div>
              <input
                type="range"
                aria-label="Point size"
                min="0.5"
                max="12"
                step="0.5"
                value={pointSize}
                onChange={(e) => setPointSize(Number.parseFloat(e.target.value))}
                className="w-full accent-stark-accent"
              />
            </div>

            <label className="flex cursor-pointer items-center justify-between text-[10px] text-stark-muted">
              <span>Distance-based size</span>
              <input
                type="checkbox"
                checked={pointSizeAttenuation}
                onChange={(e) => setPointSizeAttenuation(e.target.checked)}
                className="accent-stark-accent"
              />
            </label>

            <label className="flex cursor-pointer items-center justify-between text-[10px] text-stark-muted">
              <span>Bounding boxes</span>
              <input
                type="checkbox"
                checked={showBoundingBoxes}
                onChange={toggleBoundingBoxes}
                className="accent-stark-accent"
              />
            </label>
          </div>

          {/* Mesh Display */}
          <div className="space-y-2 border-t border-stark-border pt-2.5">
            <div className="text-[10px] uppercase text-stark-accent">
              Mesh Surface
            </div>

            <div className="space-y-1">
              <label className="block text-[10px] text-stark-dim">
                RENDER MODE
              </label>
              <select
                aria-label="Mesh render mode"
                value={meshRenderMode}
                onChange={(e) =>
                  setMeshRenderMode(e.target.value as MeshRenderMode)
                }
                className="w-full border border-stark-borderStrong bg-stark-surface px-2 py-1 text-[11px] text-stark-text"
              >
                <option value="surface">Surface</option>
                <option value="wireframe">Wireframe</option>
                <option value="vertices">Vertices</option>
              </select>
            </div>

            <div className="flex items-center justify-between">
              <span className="text-[10px] text-stark-dim">
                SURFACE COLOR
              </span>
              <input
                type="color"
                aria-label="Mesh surface color"
                value={meshSurfaceColor}
                onChange={(e) => setMeshSurfaceColor(e.target.value)}
                className="h-6 w-12 cursor-pointer border border-stark-border bg-stark-surface"
              />
            </div>

            <label className="flex cursor-pointer items-center justify-between text-[10px] text-stark-muted">
              <span>Edge overlay</span>
              <input
                type="checkbox"
                checked={meshShowEdges}
                onChange={(e) => setMeshShowEdges(e.target.checked)}
                className="accent-stark-accent"
              />
            </label>
          </div>
        </div>
      </div>
    </div>
  );
}
