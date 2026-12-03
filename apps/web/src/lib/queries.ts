"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  ApiClientError,
  addAssetsToCaptureSet,
  addLibraryFavorite,
  addWallOpening,
  alignDistributeNodes,
  alignRepresentationNodes,
  analyzeCaptureSetWithAI,
  applyDesignKit,
  applyMaterialToNodes,
  approveAIProposal,
  batchDeleteAssets,
  batchTransformNodes,
  cancelReconstruction,
  correctSegmentNode,
  createAnnotationNode,
  createArchitecturalComponent,
  createCaptureSet,
  createDesignKit,
  createPersonalAssetFolder,
  createProject,
  createProjectFromTemplate,
  createProjectScene,
  createProjectVersion,
  createSceneGroup,
  deleteAsset,
  deleteCaptureSet,
  deleteDesignKit,
  deletePersonalAsset,
  deletePersonalAssetFolder,
  deletePersonalTemplate,
  deleteProject,
  deleteSceneNode,
  deleteWallOpening,
  duplicateProject,
  duplicateSceneNode,
  duplicateTemplateItem,
  executeGeometryEdit,
  fetchAIHistory,
  fetchAIStatus,
  fetchAssetFormats,
  fetchAssets,
  fetchCaptureSets,
  fetchCurrentSession,
  fetchDesignKits,
  fetchLibraryAssetDetail,
  fetchLibraryAssets,
  fetchLibraryCategories,
  fetchMasterComponentDetail,
  fetchMaterialDetail,
  fetchMaterials,
  fetchMyPersonalAssets,
  fetchProjectAttributionReport,
  fetchProjectDetail,
  fetchProjectPalettes,
  fetchProjectScenes,
  fetchProjectTaxonomy,
  fetchProjectVersions,
  fetchProjects,
  fetchReconstructionBenchmark,
  fetchReconstructionCapabilities,
  fetchReconstructionPreviewPoints,
  fetchReconstructions,
  fetchRepresentationMeasurements,
  fetchSceneGraph,
  fetchTemplateDetail,
  fetchTemplatePreflight,
  fetchTemplates,
  generateRepresentation,
  groupSceneNodes,
  importConfigured3DModel,
  importRepresentationFile,
  importStarkprojPackage,
  insertTemplateIntoScene,
  instantiateLibraryAsset,
  loginAccount,
  logoutAccount,
  proposeAIOperation,
  reapplyAIProposal,
  redoSceneOperation,
  registerAccount,
  rejectAIProposal,
  removeAssetsFromCaptureSet,
  removeLibraryFavorite,
  renamePersonalAssetFolder,
  resetAIConversation,
  resetInstanceToMaster,
  restoreProjectVersion,
  retryReconstruction,
  saveSceneAsTemplate,
  saveSceneSelectionAsAsset,
  segmentProjectScene,
  startReconstruction,
  streamProposeAIOperation,
  switchComponentVariant,
  undoSceneOperation,
  ungroupSceneNode,
  updateArchitecturalComponent,
  updateCaptureSet,
  updateMasterComponent,
  updateNodeParameters,
  updatePersonalAsset,
  updatePersonalTemplate,
  updateProject,
  updateProjectPalettes,
  updateProjectScene,
  updateSceneNode,
  uploadCustomTexture,
  type AddWallOpeningInput,
  type AlignDistributeMode,
  type ApplyMaterialOverrideInput,
  type CreateDesignKitInput,
  type CreateProjectInput,
  type GeometryEditInput,
  type Import3DModelConfigInput,
  type InstantiateLibraryAssetInput,
  type ProjectPalettesPayload,
  type SceneGraphPayload,
  type TemplateCategoryId,
  type UpdateMasterComponentInput,
  type UpdateProjectInput,
  type UpdateSceneNodeInput,
} from "./api";
import { findDuplicatedNodeId } from "@/components/viewport/manipulation-math";
import { useWorkspaceStore } from "@/stores/workspace-store";
import type { LengthUnit, ReconstructionSettings } from "@stark/shared-types";
import { queryKeys } from "./query-keys";

export function useSessionQuery() {
  return useQuery({
    queryKey: queryKeys.authSession,
    queryFn: fetchCurrentSession,
    retry: (failureCount, error) => {
      if (error instanceof ApiClientError && [401, 403].includes(error.status)) {
        return false;
      }
      return failureCount < 1;
    },
    staleTime: 60_000,
  });
}

export function useLoginMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: loginAccount,
    onSuccess: (session) => {
      queryClient.clear();
      queryClient.setQueryData(queryKeys.authSession, session);
    },
  });
}

export function useRegisterMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: registerAccount,
    onSuccess: (session) => {
      queryClient.clear();
      queryClient.setQueryData(queryKeys.authSession, session);
    },
  });
}

export function useLogoutMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: logoutAccount,
    onSettled: () => {
      queryClient.clear();
    },
  });
}

export function useProjectsQuery(filters: {
  search: string;
  sortBy: "name" | "updated_at" | "created_at";
  sortOrder: "asc" | "desc";
  status?: "active" | "archived" | "all";
}) {
  return useQuery({
    queryKey: queryKeys.projects(filters),
    queryFn: () => fetchProjects(filters),
    staleTime: 15_000,
  });
}

export function useProjectDetailQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.projectDetail(projectId),
    queryFn: () => fetchProjectDetail(projectId),
    enabled: Boolean(projectId),
    retry: (failureCount, error) => {
      if (
        error instanceof ApiClientError &&
        [401, 403, 404].includes(error.status)
      ) {
        return false;
      }
      return failureCount < 1;
    },
  });
}

export function useCreateProjectMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateProjectInput) => createProject(input),
    onSuccess: (created) => {
      queryClient.setQueryData(
        queryKeys.projectDetail(created.project.id),
        created
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot });
    },
  });
}

export function useUpdateProjectMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: UpdateProjectInput) => updateProject(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.projectDetail(projectId), updated);
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot });
    },
  });
}

export function useDeleteProjectMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (projectId: string) => deleteProject(projectId),
    onSuccess: (_, projectId) => {
      queryClient.removeQueries({
        queryKey: queryKeys.projectDetail(projectId),
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot });
    },
  });
}

export function useDuplicateProjectMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (projectId: string) => duplicateProject(projectId),
    onSuccess: (created) => {
      queryClient.setQueryData(
        queryKeys.projectDetail(created.project.id),
        created
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot });
    },
  });
}

export function useAssetsQuery(
  projectId: string,
  filters: {
    search?: string;
    captureSetId?: string | null;
    qualityFilter?: "all" | "good" | "issues";
    sortBy?: "created_at" | "filename" | "file_size" | "sharpness" | "quality_score";
    sortOrder?: "asc" | "desc";
  }
) {
  return useQuery({
    queryKey: queryKeys.assets(projectId, filters),
    queryFn: () => fetchAssets(projectId, filters),
    enabled: Boolean(projectId),
    staleTime: 15_000,
  });
}

export function useAssetFormatsQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.assetFormats(projectId),
    queryFn: () => fetchAssetFormats(projectId),
    enabled: Boolean(projectId),
    staleTime: 300_000,
  });
}

export function useDeleteAssetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (assetId: string) => deleteAsset(projectId, assetId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.assetsRoot(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.captureSets(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot });
    },
  });
}

export function useBatchDeleteAssetsMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (assetIds: string[]) => batchDeleteAssets(projectId, assetIds),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.assetsRoot(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.captureSets(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot });
    },
  });
}

export function useCaptureSetsQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.captureSets(projectId),
    queryFn: () => fetchCaptureSets(projectId),
    enabled: Boolean(projectId),
    staleTime: 15_000,
  });
}

export function useCreateCaptureSetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { name: string; description?: string | null; assetIds?: string[] }) =>
      createCaptureSet(projectId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.captureSets(projectId) });
    },
  });
}

export function useUpdateCaptureSetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { captureSetId: string; name?: string; description?: string | null }) =>
      updateCaptureSet(projectId, params.captureSetId, {
        name: params.name,
        description: params.description,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.captureSets(projectId) });
    },
  });
}

export function useAddAssetsToCaptureSetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { captureSetId: string; assetIds: string[] }) =>
      addAssetsToCaptureSet(projectId, params.captureSetId, params.assetIds),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.captureSets(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.assetsRoot(projectId) });
    },
  });
}

export function useRemoveAssetsFromCaptureSetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { captureSetId: string; assetIds: string[] }) =>
      removeAssetsFromCaptureSet(projectId, params.captureSetId, params.assetIds),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.captureSets(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.assetsRoot(projectId) });
    },
  });
}

export function useDeleteCaptureSetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (captureSetId: string) => deleteCaptureSet(projectId, captureSetId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.captureSets(projectId) });
    },
  });
}

export function useAnalyzeCaptureSetAIMutation(projectId: string) {
  return useMutation({
    mutationFn: (captureSetId: string) =>
      analyzeCaptureSetWithAI(projectId, captureSetId),
  });
}

export function useReconstructionCapabilitiesQuery() {
  return useQuery({
    queryKey: queryKeys.reconstructionCapabilities,
    queryFn: fetchReconstructionCapabilities,
    staleTime: 60_000,
  });
}

export function useReconstructionsQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.reconstructions(projectId),
    queryFn: () => fetchReconstructions(projectId),
    enabled: Boolean(projectId),
    staleTime: 10_000,
  });
}

export function useStartReconstructionMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      captureSetId?: string | null;
      assetIds?: string[];
      settings: Partial<ReconstructionSettings>;
    }) => startReconstruction(projectId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.reconstructions(projectId),
      });
    },
  });
}

export function useCancelReconstructionMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => cancelReconstruction(projectId, jobId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.reconstructions(projectId),
      });
    },
  });
}

export function useRetryReconstructionMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => retryReconstruction(projectId, jobId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.reconstructions(projectId),
      });
    },
  });
}

export function useReconstructionPreviewPointsQuery(
  projectId: string,
  jobId: string | null,
  enabled: boolean
) {
  return useQuery({
    queryKey: queryKeys.reconstructionPreview(projectId, jobId ?? ""),
    queryFn: () => fetchReconstructionPreviewPoints(projectId, jobId ?? ""),
    enabled: Boolean(projectId && jobId && enabled),
    staleTime: 300_000,
  });
}

export function useSceneGraphQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.sceneGraph(projectId),
    queryFn: () => fetchSceneGraph(projectId),
    enabled: Boolean(projectId),
    staleTime: 15_000,
  });
}

export function useUpdateSceneNodeMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { nodeId: string; input: UpdateSceneNodeInput }) =>
      updateSceneNode(projectId, params.nodeId, params.input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      void queryClient.invalidateQueries({
        queryKey: queryKeys.projectDetail(projectId),
      });
    },
  });
}

export function useUndoSceneMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => undoSceneOperation(projectId),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useRedoSceneMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => redoSceneOperation(projectId),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useCreateSceneGroupMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { name: string; parentId?: string | null }) =>
      createSceneGroup(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useCreateAnnotationMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      label: string;
      note?: string | null;
      position: { x: number; y: number; z: number };
      parentId?: string | null;
      scaleStatus?: string | null;
    }) => createAnnotationNode(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useDeleteSceneNodeMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (nodeId: string) => deleteSceneNode(projectId, nodeId),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useGeometryEditMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: GeometryEditInput) =>
      executeGeometryEdit(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      void queryClient.invalidateQueries({
        queryKey: queryKeys.projectDetail(projectId),
      });
    },
  });
}

export function useMeshMeasurementsQuery(
  projectId: string,
  repId: string | null,
  enabled: boolean
) {
  return useQuery({
    queryKey: ["projects", projectId, "representations", repId, "measurements"],
    queryFn: () => fetchRepresentationMeasurements(projectId, repId ?? ""),
    enabled: Boolean(projectId && repId && enabled),
    staleTime: 120_000,
  });
}

export function useAIStatusQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.aiStatus(projectId),
    queryFn: () => fetchAIStatus(projectId),
    enabled: Boolean(projectId),
    staleTime: 60_000,
  });
}

export function useAIHistoryQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.aiHistory(projectId),
    queryFn: () => fetchAIHistory(projectId),
    enabled: Boolean(projectId),
    staleTime: 15_000,
  });
}

export function useProposeAIMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      prompt: string;
      selectedNodeIds?: string[];
      selectedPointIndices?: number[];
      clarifyNodeIds?: string[];
      contextScope?: string;
      autoApprove?: boolean;
      onStage?: (stage: string, message: string) => void;
    }) => {
      const { onStage, ...payload } = input;
      return onStage
        ? streamProposeAIOperation(projectId, payload, onStage)
        : proposeAIOperation(projectId, payload);
    },
    onSuccess: (res) => {
      if (res.sceneGraph) {
        queryClient.setQueryData(queryKeys.sceneGraph(projectId), res.sceneGraph);
        void queryClient.invalidateQueries({
          queryKey: queryKeys.projectDetail(projectId),
        });
      }
      void queryClient.invalidateQueries({
        queryKey: queryKeys.aiHistory(projectId),
      });
    },
  });
}

export function useApproveAIMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      arg:
        | string
        | { proposalId: string; operationIndices?: number[]; variationIndex?: number }
    ) =>
      typeof arg === "string"
        ? approveAIProposal(projectId, arg)
        : approveAIProposal(projectId, arg.proposalId, arg.operationIndices, arg.variationIndex),
    onSuccess: (res) => {
      if (res.sceneGraph) {
        queryClient.setQueryData(queryKeys.sceneGraph(projectId), res.sceneGraph);
      } else {
        void queryClient.invalidateQueries({
          queryKey: queryKeys.sceneGraph(projectId),
        });
      }
      void queryClient.invalidateQueries({
        queryKey: queryKeys.aiHistory(projectId),
      });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.projectDetail(projectId),
      });
    },
  });
}

export function useResetAIConversationMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => resetAIConversation(projectId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.aiHistory(projectId),
      });
    },
  });
}

export function useReapplyAIMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (proposalId: string) =>
      reapplyAIProposal(projectId, proposalId),
    onSuccess: (res) => {
      if (res.sceneGraph) {
        queryClient.setQueryData(queryKeys.sceneGraph(projectId), res.sceneGraph);
      } else {
        void queryClient.invalidateQueries({
          queryKey: queryKeys.sceneGraph(projectId),
        });
      }
      void queryClient.invalidateQueries({
        queryKey: queryKeys.aiHistory(projectId),
      });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.projectDetail(projectId),
      });
    },
  });
}

export function useRejectAIMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (proposalId: string) => rejectAIProposal(projectId, proposalId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.aiHistory(projectId),
      });
    },
  });
}

export function useTaxonomyQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.taxonomy(projectId),
    queryFn: () => fetchProjectTaxonomy(projectId),
    enabled: Boolean(projectId),
    staleTime: 300_000,
  });
}

export function useBenchmarkQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.benchmark(projectId),
    queryFn: () => fetchReconstructionBenchmark(projectId),
    enabled: Boolean(projectId),
    staleTime: 15_000,
  });
}

export function useGenerateRepresentationMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof generateRepresentation>[1]) =>
      generateRepresentation(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useImportRepresentationMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      file: File;
      kind: "gaussian_splat" | "triangle_mesh" | "point_cloud";
      name?: string;
    }) =>
      importRepresentationFile(projectId, params.file, params.kind, params.name),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useSegmentSceneMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof segmentProjectScene>[1]) =>
      segmentProjectScene(projectId, input),
    onSuccess: (res) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), res.sceneGraph);
    },
  });
}

export function useCorrectSegmentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      nodeId: string;
      input: { predictedCategory: string; newName?: string; note?: string };
    }) => correctSegmentNode(projectId, params.nodeId, params.input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useAlignRepresentationMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof alignRepresentationNodes>[1]) =>
      alignRepresentationNodes(projectId, input),
    onSuccess: (res) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), res.sceneGraph);
    },
  });
}

export function useCreateArchitecturalComponentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof createArchitecturalComponent>[1]) =>
      createArchitecturalComponent(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useUpdateArchitecturalComponentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      nodeId: string;
      input: Parameters<typeof updateArchitecturalComponent>[2];
    }) => updateArchitecturalComponent(projectId, params.nodeId, params.input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

// ---------- Phase 1: 3D Elements Library Hooks ----------

export function useLibraryCategoriesQuery() {
  return useQuery({
    queryKey: queryKeys.libraryCategories,
    queryFn: fetchLibraryCategories,
    staleTime: 60_000,
  });
}

export function useLibraryAssetsQuery(filters: {
  q?: string;
  category?: string | null;
  subcategory?: string | null;
  assetType?: string | null;
  license?: string | null;
  format?: string | null;
  filter?: "all" | "favorites" | "recent" | "popular" | "new" | "user_uploads";
  projectId?: string | null;
  sort?:
    | "popular"
    | "recently_used"
    | "most_used"
    | "favorites"
    | "name_asc"
    | "name_desc"
    | "newest";
  page?: number;
  pageSize?: number;
}) {
  return useQuery({
    queryKey: queryKeys.libraryAssets(filters),
    queryFn: () => fetchLibraryAssets(filters),
    staleTime: 15_000,
  });
}

export function useLibraryAssetDetailQuery(
  assetId: string | null,
  projectId?: string | null
) {
  return useQuery({
    queryKey: queryKeys.libraryAssetDetail(assetId ?? "none"),
    queryFn: () => fetchLibraryAssetDetail(assetId!, projectId),
    enabled: Boolean(assetId),
    staleTime: 15_000,
  });
}

export function useToggleLibraryFavoriteMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      assetId,
      isFavorite,
    }: {
      assetId: string;
      isFavorite: boolean;
    }) => (isFavorite ? removeLibraryFavorite(assetId) : addLibraryFavorite(assetId)),
    onSuccess: (_res, vars) => {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.libraryAssetsRoot,
      });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.myAssetsRoot,
      });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.libraryAssetDetail(vars.assetId),
      });
    },
  });
}

export function useInstantiateLibraryAssetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: InstantiateLibraryAssetInput) =>
      instantiateLibraryAsset(projectId, input),
    onSuccess: (res) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), res.sceneGraph);
      void queryClient.invalidateQueries({
        queryKey: queryKeys.libraryAssetsRoot,
      });
    },
  });
}

export function useUpdateNodeParametersMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      nodeId: string;
      input: Parameters<typeof updateNodeParameters>[2];
    }) => updateNodeParameters(projectId, params.nodeId, params.input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useAddWallOpeningMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { nodeId: string; input: AddWallOpeningInput }) =>
      addWallOpening(projectId, params.nodeId, params.input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useDeleteWallOpeningMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { nodeId: string; openingId: string }) =>
      deleteWallOpening(projectId, params.nodeId, params.openingId),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useDuplicateSceneNodeMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      nodeId: string;
      input?: Parameters<typeof duplicateSceneNode>[2];
      selectNewNode?: boolean;
    }) => duplicateSceneNode(projectId, params.nodeId, params.input),
    onMutate: () => {
      const prevGraph = queryClient.getQueryData<SceneGraphPayload>(
        queryKeys.sceneGraph(projectId)
      );
      return { prevNodeIds: prevGraph?.nodes ?? [] };
    },
    onSuccess: (updated, params, context) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      if (params.selectNewNode !== false) {
        const createdId = findDuplicatedNodeId(
          context?.prevNodeIds ?? [],
          updated.nodes
        );
        if (createdId) {
          useWorkspaceStore.getState().setSelectedNodeId(createdId);
        }
      }
    },
  });
}

export function useGroupSceneNodesMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { nodeIds: string[]; name?: string }) =>
      groupSceneNodes(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useUngroupSceneNodeMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (groupNodeId: string) => ungroupSceneNode(projectId, groupNodeId),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useBatchTransformNodesMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      updates: Parameters<typeof batchTransformNodes>[1]
    ) => batchTransformNodes(projectId, updates),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useAlignDistributeNodesMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { nodeIds: string[]; mode: AlignDistributeMode }) =>
      alignDistributeNodes(projectId, params.nodeIds, params.mode),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function usePasteSceneNodesMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      items: Parameters<typeof import("./api").pasteSceneNodes>[1];
      offset?: { x: number; y: number; z: number };
    }) =>
      import("./api").then((m) =>
        m.pasteSceneNodes(projectId, params.items, params.offset)
      ),
    onMutate: () => {
      const prevGraph = queryClient.getQueryData<SceneGraphPayload>(
        queryKeys.sceneGraph(projectId)
      );
      return { prevNodeIds: prevGraph?.nodes ?? [] };
    },
    onSuccess: (updated, _params, context) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      const prevSet = new Set((context?.prevNodeIds ?? []).map((n) => n.id));
      const addedIds = updated.nodes
        .filter((n) => !prevSet.has(n.id))
        .map((n) => n.id);
      if (addedIds.length > 0) {
        useWorkspaceStore.getState().setSelectedNodeIds(addedIds);
      }
    },
  });
}

export function useReplaceNodeAssetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      nodeId: string;
      input: Parameters<typeof import("./api").replaceNodeAsset>[2];
    }) =>
      import("./api").then((m) =>
        m.replaceNodeAsset(projectId, params.nodeId, params.input)
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      useWorkspaceStore.getState().setReplaceTargetNodeId(null);
    },
  });
}

export function useMakeComponentUniqueMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (nodeId: string) =>
      import("./api").then((m) => m.makeComponentUnique(projectId, nodeId)),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      queryClient.invalidateQueries({ queryKey: ["my-assets"] });
    },
  });
}

export function useSyncComponentInstancesMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      params:
        | string
        | { nodeId: string; overridePolicy?: "preserve_instance_materials" | "sync_all" }
    ) => {
      const nodeId = typeof params === "string" ? params : params.nodeId;
      const overridePolicy =
        typeof params === "string"
          ? "preserve_instance_materials"
          : (params.overridePolicy ?? "preserve_instance_materials");
      return import("./api").then((m) =>
        m.syncComponentInstances(projectId, nodeId, overridePolicy)
      );
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useSwitchVariantMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      nodeId: string;
      variantId: string;
      preserveCustomMaterial?: boolean;
    }) =>
      switchComponentVariant(projectId, params.nodeId, {
        variantId: params.variantId,
        preserveCustomMaterial: params.preserveCustomMaterial ?? true,
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useResetInstanceToMasterMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (nodeId: string) => resetInstanceToMaster(projectId, nodeId),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useMasterComponentDetailQuery(
  projectId: string,
  assetDefId: string | null | undefined
) {
  return useQuery({
    queryKey: queryKeys.componentMaster(projectId, assetDefId ?? "none"),
    queryFn: () => fetchMasterComponentDetail(projectId, assetDefId!),
    enabled: Boolean(projectId && assetDefId),
    staleTime: 15_000,
  });
}

export function useUpdateMasterComponentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { assetDefId: string; input: UpdateMasterComponentInput }) =>
      updateMasterComponent(projectId, params.assetDefId, params.input),
    onSuccess: (updated, params) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      void queryClient.invalidateQueries({
        queryKey: queryKeys.componentMaster(projectId, params.assetDefId),
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.libraryAssetsRoot });
      void queryClient.invalidateQueries({ queryKey: queryKeys.myAssetsRoot });
    },
  });
}

export function useReplaceAllComponentInstancesMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      sourceAssetDefinitionId: string;
      targetLibraryAssetId: string;
      preserveMaterials?: boolean;
    }) =>
      import("./api").then((m) =>
        m.replaceAllComponentInstances(projectId, input)
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      useWorkspaceStore.getState().setReplaceTargetNodeId(null);
    },
  });
}

export function useCreateFloorplanWallMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      input: Parameters<typeof import("./api").createFloorplanWall>[1]
    ) => import("./api").then((m) => m.createFloorplanWall(projectId, input)),
    onMutate: () => {
      const prev = queryClient.getQueryData<SceneGraphPayload>(
        queryKeys.sceneGraph(projectId)
      );
      return { prevIds: prev?.nodes ?? [] };
    },
    onSuccess: (updated, _vars, ctx) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      const createdId = findDuplicatedNodeId(ctx?.prevIds ?? [], updated.nodes);
      if (createdId) {
        useWorkspaceStore.getState().setSelectedNodeId(createdId);
      }
    },
  });
}

export function useSplitFloorplanWallMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { nodeId: string; splitT: number }) =>
      import("./api").then((m) =>
        m.splitFloorplanWall(projectId, params.nodeId, { splitT: params.splitT })
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useCreateFloorplanRoomMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      input: Parameters<typeof import("./api").createFloorplanRoom>[1]
    ) => import("./api").then((m) => m.createFloorplanRoom(projectId, input)),
    onMutate: () => {
      const prev = queryClient.getQueryData<SceneGraphPayload>(
        queryKeys.sceneGraph(projectId)
      );
      return { prevIds: prev?.nodes ?? [] };
    },
    onSuccess: (updated, _vars, ctx) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      const prevSet = new Set((ctx?.prevIds ?? []).map((n) => n.id));
      const newIds = updated.nodes
        .filter((n) => !prevSet.has(n.id))
        .map((n) => n.id);
      if (newIds.length > 0) {
        useWorkspaceStore.getState().setSelectedNodeId(newIds[0]);
      }
    },
  });
}

export function useExecuteBooleanCsgMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      input: Parameters<typeof import("./api").executeBooleanCsg>[1]
    ) => import("./api").then((m) => m.executeBooleanCsg(projectId, input)),
    onMutate: () => {
      const prev = queryClient.getQueryData<SceneGraphPayload>(
        queryKeys.sceneGraph(projectId)
      );
      return { prevIds: prev?.nodes ?? [] };
    },
    onSuccess: (updated, _vars, ctx) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      const createdId = findDuplicatedNodeId(ctx?.prevIds ?? [], updated.nodes);
      if (createdId) {
        useWorkspaceStore.getState().setSelectedNodeId(createdId);
      }
    },
  });
}

export function useProjectMembersQuery(projectId: string, enabled = true) {
  return useQuery({
    queryKey: ["project-members", projectId],
    queryFn: () => import("./api").then((m) => m.fetchProjectMembers(projectId)),
    enabled: Boolean(projectId) && enabled,
  });
}

export function useInviteProjectMemberMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof import("./api").inviteProjectMember>[1]) =>
      import("./api").then((m) => m.inviteProjectMember(projectId, input)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-members", projectId] });
    },
  });
}

export function useUpdateProjectMemberRoleMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { memberId: string; role: import("@stark/shared-types").ProjectRole }) =>
      import("./api").then((m) =>
        m.updateProjectMemberRole(projectId, params.memberId, params.role)
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-members", projectId] });
    },
  });
}

export function useRemoveProjectMemberMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (memberId: string) =>
      import("./api").then((m) => m.removeProjectMember(projectId, memberId)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-members", projectId] });
    },
  });
}

export function useProjectCommentsQuery(projectId: string) {
  return useQuery({
    queryKey: ["project-comments", projectId],
    queryFn: () => import("./api").then((m) => m.fetchProjectComments(projectId)),
    enabled: Boolean(projectId),
  });
}

export function useCreateProjectCommentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof import("./api").createProjectComment>[1]) =>
      import("./api").then((m) => m.createProjectComment(projectId, input)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-comments", projectId] });
    },
  });
}

export function useUpdateProjectCommentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      commentId: string;
      input: { body?: string; resolved?: boolean };
    }) =>
      import("./api").then((m) =>
        m.updateProjectComment(projectId, params.commentId, params.input)
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-comments", projectId] });
    },
  });
}

export function useDeleteProjectCommentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (commentId: string) =>
      import("./api").then((m) => m.deleteProjectComment(projectId, commentId)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-comments", projectId] });
    },
  });
}

export function useCameraViewsQuery(projectId: string) {
  return useQuery({
    queryKey: ["camera-views", projectId],
    queryFn: () => import("./api").then((m) => m.fetchCameraViews(projectId)),
    enabled: Boolean(projectId),
  });
}

export function useCreateCameraViewMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof import("./api").createCameraView>[1]) =>
      import("./api").then((m) => m.createCameraView(projectId, input)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["camera-views", projectId] });
    },
  });
}

export function useDeleteCameraViewMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (viewId: string) =>
      import("./api").then((m) => m.deleteCameraView(projectId, viewId)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["camera-views", projectId] });
    },
  });
}

export function useProjectRendersQuery(projectId: string) {
  return useQuery({
    queryKey: ["project-renders", projectId],
    queryFn: () => import("./api").then((m) => m.fetchProjectRenders(projectId)),
    enabled: Boolean(projectId),
  });
}

export function useCreateProjectRenderMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof import("./api").createProjectRender>[1]) =>
      import("./api").then((m) => m.createProjectRender(projectId, input)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-renders", projectId] });
    },
  });
}

export function useDeleteProjectRenderMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (renderId: string) =>
      import("./api").then((m) => m.deleteProjectRender(projectId, renderId)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-renders", projectId] });
    },
  });
}

export function useProjectSharesQuery(projectId: string, enabled = true) {
  return useQuery({
    queryKey: ["project-shares", projectId],
    queryFn: () => import("./api").then((m) => m.fetchProjectShares(projectId)),
    enabled: Boolean(projectId) && enabled,
  });
}

export function useCreateProjectShareMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof import("./api").createProjectShare>[1]) =>
      import("./api").then((m) => m.createProjectShare(projectId, input)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-shares", projectId] });
    },
  });
}

export function useRevokeProjectShareMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (shareId: string) =>
      import("./api").then((m) => m.revokeProjectShare(projectId, shareId)),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-shares", projectId] });
    },
  });
}

// ---------- Phase 5: Materials & Color Palettes Hooks ----------

export function useMaterialsQuery(filters?: {
  category?: string | null;
  q?: string;
}) {
  return useQuery({
    queryKey: queryKeys.materials({
      category: filters?.category ?? "all",
      q: filters?.q ?? "",
    }),
    queryFn: () => fetchMaterials(filters),
    staleTime: 120_000,
  });
}

export function useMaterialDetailQuery(materialId: string | null) {
  return useQuery({
    queryKey: queryKeys.materialDetail(materialId ?? ""),
    queryFn: () => fetchMaterialDetail(materialId ?? ""),
    enabled: Boolean(materialId),
    staleTime: 120_000,
  });
}

export function useApplyMaterialMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: ApplyMaterialOverrideInput) =>
      applyMaterialToNodes(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
    },
  });
}

export function useProjectPalettesQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.projectPalettes(projectId),
    queryFn: () => fetchProjectPalettes(projectId),
    enabled: Boolean(projectId),
    staleTime: 30_000,
  });
}

export function useUpdateProjectPalettesMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Partial<ProjectPalettesPayload>) =>
      updateProjectPalettes(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.projectPalettes(projectId), updated);
    },
  });
}

export function useUploadCustomTextureMutation() {
  return useMutation({
    mutationFn: (file: File) => uploadCustomTexture(file),
  });
}

export function useDesignKitsQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.designKits(projectId),
    queryFn: () => fetchDesignKits(projectId),
    enabled: Boolean(projectId),
    staleTime: 30_000,
  });
}

export function useCreateDesignKitMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateDesignKitInput) => createDesignKit(projectId, input),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.designKits(projectId), updated);
    },
  });
}

export function useDeleteDesignKitMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (kitId: string) => deleteDesignKit(projectId, kitId),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.designKits(projectId), updated);
    },
  });
}

export function useApplyDesignKitMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { kitId: string; preserveCustomMaterials?: boolean }) =>
      applyDesignKit(projectId, params),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      void queryClient.invalidateQueries({ queryKey: queryKeys.designKits(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectPalettes(projectId) });
    },
  });
}

// ---------- Phase 6: 3D Templates & Design Kits Hooks ----------

export function useTemplatesQuery(filters?: {
  category?: string | null;
  scope?: "all" | "built_in" | "mine";
  q?: string;
}) {
  return useQuery({
    queryKey: queryKeys.templates({
      category: filters?.category ?? "all",
      scope: filters?.scope ?? "all",
      q: filters?.q ?? "",
    }),
    queryFn: () => fetchTemplates(filters),
    staleTime: 60_000,
  });
}

export function useTemplateDetailQuery(templateId: string | null) {
  return useQuery({
    queryKey: queryKeys.templateDetail(templateId ?? ""),
    queryFn: () => fetchTemplateDetail(templateId ?? ""),
    enabled: Boolean(templateId),
    staleTime: 60_000,
  });
}

export function useTemplatePreflightQuery(
  templateId: string | null,
  projectId: string | null,
  origin?: { x: number; y: number; z: number }
) {
  return useQuery({
    queryKey: [
      ...queryKeys.templatePreflight(templateId ?? "", projectId ?? ""),
      origin?.x ?? 0,
      origin?.y ?? 0,
      origin?.z ?? 0,
    ],
    queryFn: () =>
      fetchTemplatePreflight(templateId ?? "", projectId ?? "", origin),
    enabled: Boolean(templateId && projectId),
    staleTime: 5_000,
  });
}

export function useCreateProjectFromTemplateMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      templateId: string;
      name: string;
      description?: string | null;
      unitSystem?: LengthUnit;
    }) =>
      createProjectFromTemplate(params.templateId, {
        name: params.name,
        description: params.description,
        unitSystem: params.unitSystem,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot });
    },
  });
}

export function useInsertTemplateMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof insertTemplateIntoScene>[1]) =>
      insertTemplateIntoScene(projectId, input),
    onSuccess: (res) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), res.sceneGraph);
      void queryClient.invalidateQueries({ queryKey: queryKeys.templatesRoot });
    },
  });
}

export function useSaveAsTemplateMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof saveSceneAsTemplate>[1]) =>
      saveSceneAsTemplate(projectId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.templatesRoot });
    },
  });
}

export function useUpdatePersonalTemplateMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      templateId: string;
      name?: string;
      description?: string;
      category?: TemplateCategoryId;
      tags?: string[];
    }) => updatePersonalTemplate(params.templateId, params),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.templatesRoot });
    },
  });
}

export function useDuplicateTemplateMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (templateId: string) => duplicateTemplateItem(templateId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.templatesRoot });
    },
  });
}

export function useDeletePersonalTemplateMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (templateId: string) => deletePersonalTemplate(templateId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.templatesRoot });
    },
  });
}

// ---------- Phase 8: Custom 3D Import & Personal Assets Library Hooks ----------

export function useMyAssetsQuery(filters: {
  folderId?: string | null;
  category?: string | null;
  q?: string;
  favoritesOnly?: boolean;
}) {
  return useQuery({
    queryKey: queryKeys.myAssets(filters),
    queryFn: () => fetchMyPersonalAssets(filters),
    staleTime: 15_000,
  });
}

export function useImport3DModelMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Import3DModelConfigInput) =>
      importConfigured3DModel(projectId, input),
    onSuccess: (res) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), res.sceneGraph);
      void queryClient.invalidateQueries({ queryKey: queryKeys.myAssetsRoot });
    },
  });
}

export function useSaveAsAssetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof saveSceneSelectionAsAsset>[1]) =>
      saveSceneSelectionAsAsset(projectId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myAssetsRoot });
      void queryClient.invalidateQueries({ queryKey: queryKeys.sceneGraph(projectId) });
    },
  });
}

export function useUpdatePersonalAssetMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      assetId: string;
      name?: string;
      description?: string;
      category?: string;
      folderId?: string | null;
      clearFolder?: boolean;
      tags?: string[];
    }) => updatePersonalAsset(params.assetId, params),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myAssetsRoot });
      void queryClient.invalidateQueries({ queryKey: queryKeys.libraryAssetsRoot });
    },
  });
}

export function useDeletePersonalAssetMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (assetId: string) => deletePersonalAsset(assetId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myAssetsRoot });
      void queryClient.invalidateQueries({ queryKey: queryKeys.libraryAssetsRoot });
    },
  });
}

export function useCreatePersonalAssetFolderMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => createPersonalAssetFolder(name),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myAssetsRoot });
    },
  });
}

export function useRenamePersonalAssetFolderMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: { folderId: string; name: string }) =>
      renamePersonalAssetFolder(params.folderId, params.name),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myAssetsRoot });
    },
  });
}

export function useDeletePersonalAssetFolderMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (folderId: string) => deletePersonalAssetFolder(folderId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myAssetsRoot });
    },
  });
}

// ---------- Phase 9: Explicit Checkpoints & Project Versioning Hooks ----------

export function useProjectVersionsQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.projectVersions(projectId),
    queryFn: () => fetchProjectVersions(projectId),
    enabled: Boolean(projectId),
    staleTime: 15_000,
  });
}

export function useCreateProjectVersionMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input?: { label?: string; commitMessage?: string }) =>
      createProjectVersion(projectId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.projectVersions(projectId),
      });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.projectDetail(projectId),
      });
    },
  });
}

export function useRestoreProjectVersionMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (versionId: string) => restoreProjectVersion(projectId, versionId),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      void queryClient.invalidateQueries({
        queryKey: queryKeys.projectVersions(projectId),
      });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.projectDetail(projectId),
      });
    },
  });
}

export function useProjectScenesQuery(projectId: string) {
  return useQuery({
    queryKey: queryKeys.projectScenes(projectId),
    queryFn: () => fetchProjectScenes(projectId),
    enabled: Boolean(projectId),
    staleTime: 15_000,
  });
}

export function useCreateSceneMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { name: string; description?: string; setActive?: boolean }) =>
      createProjectScene(projectId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectScenes(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectDetail(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.sceneGraph(projectId) });
    },
  });
}

export function useUpdateSceneMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (params: {
      sceneId: string;
      input: { name?: string; description?: string; setActive?: boolean };
    }) => updateProjectScene(projectId, params.sceneId, params.input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectScenes(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectDetail(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.sceneGraph(projectId) });
    },
  });
}

export function useImportStarkprojMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => importStarkprojPackage(projectId, file),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.sceneGraph(projectId), updated);
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectDetail(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.attributionReport(projectId) });
    },
  });
}

export function useAttributionReportQuery(projectId: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.attributionReport(projectId),
    queryFn: () => fetchProjectAttributionReport(projectId),
    enabled: Boolean(projectId && enabled),
    staleTime: 20_000,
  });
}
