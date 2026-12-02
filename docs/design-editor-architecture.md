# STARK INTERFACE — Phase 0 Audit & Design Editor Architecture

> **Audit Date:** 2026-11-30  
> **Target Evolution:** Upgrade STARK INTERFACE into a Canva-inspired 3D design & construction studio while preserving 100% of existing projects, scenes, reconstruction pipelines, and history.

---

## 1. Current Architecture Report

### Monorepo Layout
- **`apps/web`**: Next.js App Router (React 19, TypeScript, Tailwind CSS, Zustand, TanStack Query, `@react-three/fiber`, `@react-three/drei`, Three.js).
- **`apps/api`**: FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL 16 + Pydantic v2 + Open3D `0.20.0` + NumPy + Pillow.
- **`workers/tasks`, `workers/reconstruction`, `workers/ai`**: Celery + Redis workers executing COLMAP (`3.10`), Open3D post-processing/UV baking, and communicating with host Neural Depth sidecar (`workers/ai/ai_recon_server.py` on `:8009`, `Depth-Anything-V2-Small-hf`).
- **`packages/shared-types`, `packages/scene-schema`, `packages/operation-schema`**: Dual Python (Pydantic) + TypeScript contract packages shared across API, workers, and web.
- **`infrastructure/storage`**: Local filesystem / S3-compatible `StorageAdapter` abstraction.

### Existing Database Tables (`apps/api/alembic/versions/0001`–`0007`)
- Auth & Projects: `users`, `user_sessions`, `projects`, `project_members`, `project_versions`
- Capture Assets & Reconstruction: `assets`, `capture_sets`, `capture_set_items`, `reconstruction_jobs`, `reconstruction_runs`, `representations`
- Scene & History: `scenes`, `scene_nodes`, `edit_operations`
- AI Design Assistant: `ai_proposals`, `ai_messages`
- Asset Registry Foundation (`0007`): `asset_definitions` + non-destructive instance columns on `scene_nodes`

### Existing API Endpoint Modules (`apps/api/app/api/v1/endpoints/`)
- `health.py`: Dependency health probes (DB, Redis, Storage).
- `auth.py`: Cookie + CSRF session authentication (`/register`, `/login`, `/logout`, `/me`).
- `projects.py`: Project CRUD and version listing.
- `assets.py` & `capture_sets.py`: File ingestion, image validation, capture set grouping, quality reports.
- `reconstruction.py`: Reconstruction job queue, capabilities probe, SSE progress events, logs, artifact downloads.
- `representations.py`: `/taxonomy`, `/generate` (mesh GLB / spatial graph / Gaussian splat), `/import` (GLB/PLY), `/segment` (point cloud & architectural mesh extraction), `/align` (ICP).
- `scenes.py`: Scene graph GET, group/annotation CRUD, `POST/PATCH /scene/components`, transform/visibility/lock/rename/delete, Open3D point-cloud geometry ops, `undo`/`redo`, `GET /scene/export/glb`, content streaming, mesh measurements.
- `ai.py`: Multi-turn context-aware AI proposals (`groq`/`openai`/`anthropic`/`gemini`/`ollama`/deterministic), validation, preview, approval execution, history.

---

## 2. Reusable Component Inventory

| Layer | Existing Component / Module | Reuse Role in Canva-Like 3D Editor |
| --- | --- | --- |
| **Viewport Engine** | `StarkViewport3D.tsx`, `MeshObject.tsx`, `CameraRig.tsx`, `ViewportEditOverlays.tsx` | Reuse as primary 3D canvas: soft shadows, `RoomEnvironment` IBL, 4 modes (`Game`, `Edit`, `Point Cloud`, `Components`), `TransformControls` gizmos, snapping hooks, and raycast picking. |
| **Asset Loaders** | `spatial-data.ts` (`loadGlbModel`, `loadPlyGeometryWithBudget`, `disposeObject3DResources`) | Reuse directly for browser GLB/PLY streaming, GPU disposal, and memory budgeting. |
| **Scene Hierarchy** | `SceneHierarchyTree.tsx` | Reuse for nested Groups/Layers, expand/collapse, visibility/lock toggles, rename, and drag/reparent. |
| **Inspector & Editing** | `NodeAndDisplayInspector.tsx` | Extend numeric Transform + Architectural Component & Material panels into schema-driven Parametric Controls (`assetDefinitionId` + `parametricConfig` + `materialOverrides`). |
| **State & Sync** | `workspace-store.ts` (Zustand) + `queries.ts` (TanStack Query) | Reuse for tools, viewing modes, selection, snap settings, save status, and optimistic cache updates. |
| **Geometry & PBR** | `architectural_components.py`, `procedural_3d.py`, `mesh_texturing.py` | Consolidate into centralized `ParametricGenerator` registry with 8 PBR material presets and `.glb` export. |
| **Non-Destructive History** | `EditOperationModel` + `scenes.py` (`_record_operation`, `_apply_operation_direction`) | Reuse directly for asset insertion, duplication, deletion, parameter updates, material overrides, grouping, and transforms. |
| **AI Design Agent** | `ai.py`, `ai_providers.py`, `ai_validator.py` | Extend to query `asset_definitions` slugs and instantiate library objects + parameters in multi-object layouts. |

---

## 3. Database Modification Plan

Executed cleanly in Alembic revision `20261130_0007_design_asset_registry_foundation.py`:
1. Created **`asset_definitions`** table separating master reusable assets (`built_in`, `procedural`, `parametric`, `imported`, `user_created`) from uploaded `assets` files.
2. Added **6 nullable instance columns** to **`scene_nodes`**:
   - `asset_definition_id` (FK -> `asset_definitions.id`, `ON DELETE SET NULL`)
   - `asset_version` (`Integer`)
   - `geometry_type` (`String(48)`)
   - `parametric_config` (`JSONB`)
   - `material_overrides` (`JSONB`)
   - `instance_properties` (`JSONB`)
3. Updated `SceneNode` Pydantic/TS contracts and `scenes.py` snapshot/patch helpers so existing scenes remain 100% intact.

---

## 4. Scene Graph Compatibility Report

- **Existing Projects (`home-01`, `Corner Facade`, `p1`, `Modern Residence`)**: All existing `scene_nodes` continue rendering via `representation_id` with zero backfill required (`assetDefinitionId = null`).
- **Hybrid Scenes**: A single scene can contain photogrammetric/AI-reconstructed `.glb` buildings, raw `.ply` point clouds, imported `.glb` assets, and parametric library objects side-by-side under unified `SceneHierarchyTree` groups and unified `GET /scene/export/glb`.

---

## 5. UI Extension Plan (Left Workbench + Inspector)

Currently in `apps/web/src/app/projects/[id]/page.tsx`, the left panel (`w-72`) has 2 tabs (`Scene` | `Assets`), the center pane has `3D Viewport` | `Assets` | `Quality` | `Reconstruct 3D`, and the right panel has `Inspector` | `AI Assistant`.

### Target Left Panel Extension (Future Phases)
Preserve **all** center tabs (`3D Viewport`, `Assets`, `Quality`, `Reconstruct 3D`) and extend the left sidebar tab strip into compact icon+label tabs:
1. **`Scene`**: Existing `SceneHierarchyTree` (layers, groups, visibility, lock, search/filter).
2. **`Assets`**: Uploaded project files, capture sets, and imported 3D `.glb`/`.ply` models (`AssetUploadPanel` + `CaptureSetManager` + reusable project asset instancing).
3. **`Elements`**: Canva-inspired searchable/filterable built-in 3D Asset Library organized across the 8 categories (`Primitives`, `Architectural`, `Furniture`, `Household`, `Vehicles`, `Nature`, `Mechanical`, `Scale Figures`) with click-to-insert & drag-to-drop onto the 3D viewport floor/surfaces.
4. **`Materials`**: Browse PBR material presets (`concrete`, `stone`, `wood`, `glass`, `metal`, `painted_wall`, `roofing`, `terrain_grass`) & custom color swatches — click or drag onto selected/hovered 3D meshes to apply `material_overrides`.
5. **`Templates`**: Starter room/building layouts (e.g., `3x4 Studio Room`, `Two-Story Shell`, `Furnished Living Space`) instantiated cleanly as grouped `scene_nodes`.

---

## 6. Risk Assessment & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| **Breaking existing reconstructed/AI scenes** | Existing user projects fail schema validation or lose visibility | All new `scene_nodes` DB & Pydantic/TS columns are optional (`None`/`null` defaults); `MeshObject` uses `representationId` uniformly. |
| **GPU memory leaks when dragging/inserting/regenerating many `.glb` objects** | Browser WebGL context loss | Enforce `disposeObject3DResources` on unmount/replacement; share geometries/textures cleanly across identical non-overridden instances in future phases. |
| **Edit History desync on parametric regeneration** | Undo leaves stale parameters paired with new GLB mesh | Store both `representationId` AND `parametricConfig` + `materialOverrides` + `bounds` inside every forward/inverse `EditOperationModel` patch. |
| **Placeholder geometry misrepresented as real 3D models** | Violates engineering honesty & asset licensing rules | Strictly separate `source_kind` (`parametric`/`procedural` vs `imported`) in `asset_definitions` and display explicit badges & `licenseInfo` in UI. |
| **Groq TPM limits with growing scene/library prompts** | AI assistant hits rate limits or emits invalid IDs | Use compact catalog summaries/slugs for AI selection, normalize unknown `targetNodeIds`, and keep deterministic/context continuation fallbacks operational. |
