export const queryKeys = {
  authSession: ["auth", "session"] as const,
  projects: (filters: {
    search?: string;
    sortBy?: string;
    sortOrder?: string;
    status?: string;
  }) => ["projects", "list", filters] as const,
  projectsRoot: ["projects"] as const,
  projectDetail: (projectId: string) =>
    ["projects", "detail", projectId] as const,
  assetsRoot: (projectId: string) => ["projects", projectId, "assets"] as const,
  assets: (
    projectId: string,
    filters: {
      search?: string;
      captureSetId?: string | null;
      qualityFilter?: string;
      sortBy?: string;
      sortOrder?: string;
    }
  ) => ["projects", projectId, "assets", filters] as const,
  assetFormats: (projectId: string) =>
    ["projects", projectId, "asset-formats"] as const,
  captureSets: (projectId: string) =>
    ["projects", projectId, "capture-sets"] as const,
  reconstructionCapabilities: ["reconstruction", "capabilities"] as const,
  reconstructions: (projectId: string) =>
    ["projects", projectId, "reconstructions"] as const,
  reconstructionPreview: (projectId: string, jobId: string) =>
    ["projects", projectId, "reconstructions", jobId, "preview"] as const,
  sceneGraph: (projectId: string) => ["projects", projectId, "scene"] as const,
  aiStatus: (projectId: string) => ["projects", projectId, "ai", "status"] as const,
  aiHistory: (projectId: string) => ["projects", projectId, "ai", "history"] as const,
  taxonomy: (projectId: string) => ["projects", projectId, "taxonomy"] as const,
  benchmark: (projectId: string) => ["projects", projectId, "benchmark"] as const,
  libraryCategories: ["library", "categories"] as const,
  libraryAssetsRoot: ["library", "assets"] as const,
  libraryAssets: (filters: Record<string, unknown>) =>
    ["library", "assets", filters] as const,
  libraryAssetDetail: (assetId: string) => ["library", "asset", assetId] as const,
  materials: (filters: Record<string, unknown>) => ["materials", "list", filters] as const,
  materialDetail: (materialId: string) => ["materials", "detail", materialId] as const,
  projectPalettes: (projectId: string) => ["projects", projectId, "palettes"] as const,
  componentMaster: (projectId: string, assetDefId: string) =>
    ["projects", projectId, "components", assetDefId] as const,
  designKits: (projectId: string) => ["projects", projectId, "design-kits"] as const,
  templatesRoot: ["templates"] as const,
  templates: (filters: Record<string, unknown>) => ["templates", "list", filters] as const,
  templateDetail: (templateId: string) => ["templates", "detail", templateId] as const,
  templatePreflight: (templateId: string, projectId: string) =>
    ["templates", "preflight", templateId, projectId] as const,
  myAssetsRoot: ["my-assets"] as const,
  myAssets: (filters: Record<string, unknown>) => ["my-assets", "list", filters] as const,
  projectVersions: (projectId: string) => ["projects", projectId, "versions"] as const,
  projectScenes: (projectId: string) => ["projects", projectId, "scenes"] as const,
  attributionReport: (projectId: string) =>
    ["projects", projectId, "attribution-report"] as const,
  health: ["system", "health"] as const,
};
