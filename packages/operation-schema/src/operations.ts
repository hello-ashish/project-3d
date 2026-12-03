import type { ISODateTime, UUID } from "@stark/shared-types";

export type OperationType =
  | "node.create"
  | "node.delete"
  | "node.reparent"
  | "node.transform"
  | "node.visibility"
  | "node.rename"
  | "node.lock"
  | "node.group.create"
  | "representation.attach"
  | "representation.detach"
  | "geometry.delete_points"
  | "geometry.hide_points"
  | "geometry.reveal_points"
  | "geometry.crop"
  | "geometry.duplicate"
  | "geometry.merge"
  | "geometry.split"
  | "geometry.recalculate_normals"
  | "geometry.remove_noise"
  | "geometry.voxel_downsample"
  | "geometry.transform_points"
  | "geometry.recolor"
  | "annotation.create"
  | "annotation.delete"
  | "scene.metadata";

export type OperationStatus = "pending" | "applied" | "reverted" | "failed";

export interface OperationTarget {
  sceneId: UUID;
  nodeId: UUID | null;
  nodeIds?: UUID[];
  representationId: UUID | null;
}

export interface GeometryReference {
  representationId: UUID | null;
  assetId: UUID | null;
  storageKey: string | null;
  elementCount?: number | null;
}

export interface EditOperation {
  id: UUID;
  projectId: UUID;
  sceneId: UUID;
  versionId: UUID | null;
  sequenceNumber: number;
  operationType: OperationType;
  status: OperationStatus;
  target: OperationTarget;
  payload: Record<string, unknown>;
  inversePayload: Record<string, unknown> | null;
  originalGeometryRef?: GeometryReference | null;
  resultGeometryRef?: GeometryReference | null;
  actorId: string | null;
  createdAt: ISODateTime;
  appliedAt: ISODateTime | null;
}

export type AIOperationType =
  | "select_object"
  | "delete_segment"
  | "transform_node"
  | "crop_region"
  | "hide_node"
  | "show_node"
  | "merge_segments"
  | "split_segment"
  | "recolor_region"
  | "measure_distance"
  | "create_annotation"
  | "denoise_region"
  | "add_object"
  | "duplicate_node"
  | "rename_node"
  | "create_object"
  | "instantiate_asset"
  | "create_group"
  | "transform_object"
  | "update_parameters"
  | "apply_material"
  | "delete_object"
  | "duplicate_object"
  | "replace_object"
  | "group_objects"
  | "ungroup_objects"
  | "align_objects"
  | "create_parametric_wall"
  | "create_room"
  | "add_wall_opening"
  | "create_layout"
  | "update_scene_properties";

export type AIProposalStatus =
  | "pending_review"
  | "needs_clarification"
  | "approved"
  | "rejected"
  | "failed"
  | "invalid";

export interface StructuredAIOperation {
  operationId?: string | null;
  operationType: AIOperationType;
  targetNodeIds: UUID[];
  targetNames?: string[];
  parameters: Record<string, unknown>;
  dependencies?: string[];
  validationResult?: Record<string, unknown> | null;
  validationRequirements: string[];
  previewRequirement: {
    required: boolean;
    previewKind: string;
    summary: string;
  };
}

export interface AIProposalCandidate {
  nodeId: UUID;
  name: string;
  nodeType: string;
  score: number;
  reason: string;
}

export interface AIValidationCheck {
  name: string;
  passed: boolean;
  message: string;
}

export interface AIValidationReport {
  valid: boolean;
  checks: AIValidationCheck[];
  warnings: string[];
  errors: string[];
  sceneVersionSequence: number;
}

export interface AIPreviewVariation {
  id: string;
  title: string;
  description: string;
  style?: string | null;
  assetChoices?: string[];
  materialChoices?: string[];
  dimensions?: Record<string, unknown>;
  assumptions?: string[];
  operations: StructuredAIOperation[];
  previewData?: AIPreviewData | null;
}

export interface AIPreviewData {
  summary: string;
  affectedObjects: Array<{
    nodeId: UUID;
    name: string;
    nodeType: string;
    visible: boolean;
    locked: boolean;
    elementCount?: number | null;
  }>;
  beforeState: Record<string, unknown>;
  afterState: Record<string, unknown>;
  estimatedChanges: Record<string, unknown>;
  warnings: string[];
  assumptions?: string[];
  conflicts?: string[];
  variations?: AIPreviewVariation[];
  usageMetrics?: Record<string, unknown> | null;
}

export interface AIProposal {
  id: UUID;
  projectId: UUID;
  sceneId: UUID;
  prompt: string;
  interpretation: string;
  providerName: string;
  modelName: string | null;
  status: AIProposalStatus;
  sceneVersionSequence: number;
  proposedOperations: StructuredAIOperation[];
  candidates: AIProposalCandidate[];
  validationReport: AIValidationReport | null;
  previewData: AIPreviewData | null;
  resultingOperationIds: UUID[];
  errorMessage: string | null;
  createdAt: ISODateTime;
  decidedAt: ISODateTime | null;
}

export interface AIConversationMessage {
  id: UUID;
  projectId: UUID;
  sceneId: UUID;
  role: "user" | "assistant";
  content: string;
  proposalId: UUID | null;
  selectedNodeIds: UUID[];
  createdAt: ISODateTime;
}
