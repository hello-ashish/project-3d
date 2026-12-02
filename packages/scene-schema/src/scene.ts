import type {
  BoundingBox3D,
  CoordinateConventionSpec,
  ISODateTime,
  Transform3D,
  UUID,
} from "@stark/shared-types";

export type SceneNodeType =
  | "group"
  | "mesh"
  | "point_cloud"
  | "spatial_graph"
  | "gaussian_splat"
  | "camera"
  | "light"
  | "annotation"
  | "reference_frame";

export interface SceneNode {
  id: UUID;
  sceneId: UUID;
  parentId: UUID | null;
  name: string;
  nodeType: SceneNodeType;
  transform: Transform3D;
  visible: boolean;
  locked: boolean;
  representationId: UUID | null;
  assetDefinitionId?: UUID | null;
  assetVersion?: number | null;
  geometryType?: string | null;
  parametricConfig?: Record<string, unknown> | null;
  materialOverrides?: Record<string, unknown> | null;
  instanceProperties?: Record<string, unknown> | null;
  bounds: BoundingBox3D | null;
  sortOrder: number;
  metadata: Record<string, unknown>;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
}

export interface Scene {
  id: UUID;
  projectId: UUID;
  name: string;
  description: string | null;
  rootNodeId: UUID | null;
  coordinateConvention: CoordinateConventionSpec;
  bounds: BoundingBox3D | null;
  activeVersionId: UUID | null;
  metadata: Record<string, unknown>;
  createdAt: ISODateTime;
  updatedAt: ISODateTime;
}
