# STARK INTERFACE — Final Technical System Audit & Remediation Plan

**Audit Date:** 2026-12-01  
**Scope:** Full-stack source code, database schema & Alembic migrations, Docker/Redis/Celery/PostgreSQL/Storage infrastructure, 3D rendering pipeline, AI subsystem, reconstruction worker, security, testing, and deployment readiness.

---

## 1. Implemented Features (Verified in Codebase)

- **Authentication & Authorization (`apps/api/app/api/v1/endpoints/auth.py`, `app/core/security.py`)**: Argon2id password hashing, HTTP-only signed cookie sessions backed by PostgreSQL (`UserSessionModel`), CSRF double-submit token enforcement (`require_csrf`), Redis-backed auth rate limiting (`rate_limit.py`), per-project ownership & RBAC (`ProjectMemberModel`).
- **Project Management (`apps/api/app/api/v1/endpoints/projects.py`)**: Independent multi-user project CRUD, search/sort, soft-delete (`deleted_at`), category update (`PATCH`), project duplication (`POST /{project_id}/duplicate`), project creation from 3D templates.
- **Scene Graph & Non-Destructive Operations (`scenes.py`, `versions.py`)**: Persistent hierarchical `SceneNodeModel` tree, `EditOperationModel` append-only sequence log with full atomic Undo/Redo, point-cloud editing (`crop`, `delete`, `denoise`, `recolor`, `merge`, `split`), group/ungroup preserving world transforms, batch transform, alignment/distribution, annotation nodes, explicit named checkpoints & checkpoint restore.
- **Elements Library & Parametric Construction (`library.py`, `parametric_engine.py`, `library_generators.py`, `real_world_models.py`)**: 10-category catalog with thumbnails, search, favorites, recents, variants, LOD tiers (`low`/`medium`/`high`), real GLB/glTF geometry generation for 13 geometric primitives + parametric architectural components (`wall` with opening validation & overlap detection, `window`, `door`, `floor`, `roof`, `column`, `beam`, `stairs`, `railing`).
- **Materials & PBR System (`materials.py`, `material_library.py`, `mesh_texturing.py`)**: 7 categories, procedural textures (`albedo`, `normal`, `roughness`), per-node/per-slot non-destructive `materialOverrides`, custom palette storage, GLB material baking on export.
- **Templates & Design Kits (`templates.py`, `template_catalog.py`, `template_engine.py`)**: Editable multi-object templates (Architecture, Interior, Construction, Outdoor, Mechanical), preflight check, save current scene/group as personal template, duplicate/rename/delete personal templates.
- **Custom Model Import & Personal Asset Library (`personal_assets.py`, `custom_asset_io.py`)**: Verified `.glb`, `.gltf`, `.obj`, `.stl`, `.ply` parsing/validation, embedded URI enforcement, normalization/scale/orientation controls, geometry optimization, per-user personal library isolation, save scene object as personal asset, multi-format exports (`glb`, `gltf`, `obj`, `stl`, `ply`).
- **AI Design Assistant (`ai.py`, `ai_design_planner.py`, `ai_validator.py`, `ai_executor.py`, `ai_providers.py`, `ai_context.py`)**: Multi-provider LLM adapter + offline deterministic fallback planner, structured `StructuredAIOperation` schema, scene version concurrency check (`sceneVersionSequence`), pre-execution validation, transactional rollback, preview/approve/reapply/reject flow, undoable audit trail.
- **Photogrammetry & Spatial Reconstruction (`reconstruction.py`, `workers/reconstruction/`)**: Multi-image upload with EXIF/sharpness/blur/near-duplicate analysis (`image_analysis.py`, `image_validation.py`), capture sets & coverage metrics, Celery+Redis queue (`workers/tasks/`), COLMAP sparse SfM + Open3D point cloud / Poisson mesh / textured GLB / spatial graph generation, optional AI vision/depth/VGGT hooks, real-time SSE job telemetry & execution logs, point cloud/mesh/graph/splat viewport modes.
- **Frontend Studio UI (`apps/web/src/`)**: Unified token design system, `@/components/ui` kit, `CommandPalette` (`Ctrl/Cmd+K`), Three.js/R3F viewport (`StarkViewport3D.tsx`) with gizmos, orbit/pan, box/lasso/crop selection, measurement, clipping plane, FPS/draw-call/triangle telemetry, floating/docked AI panel, fullscreen viewport (`Shift+F`), responsive drawers.

---

## 2. Partially Implemented Features

1. **System Health & Background Queue Telemetry (`health.py`, `HealthTelemetryPanel.tsx`)**: Reports `postgres`, `redis`, `storage`, and `worker`, but omits `aiProvider`, `reconstructionEngine`, `gpuWorker`, queue job counts (`queued`, `running`, `failed`), and sanitized recent errors.
2. **Reconstruction Job Lifecycle (`reconstruction.py`, `ReconstructionPanel.tsx`)**: Supports queuing, live SSE tracking, logs, and cancellation, but lacks duplicate active-job submission prevention and an explicit `retry` endpoint/action for failed or canceled jobs.
3. **Scene Management (`scenes.py`, `SceneHierarchyTree.tsx`)**: Projects store `active_scene_id`, yet endpoints/UI only manage the single initial scene—missing endpoints and UI to create additional scenes, switch active scenes, or rename scenes.
4. **Save Status, Crash Recovery & Concurrency UI (`workspace-store.ts`, `projects/[id]/page.tsx`)**: Tracks `saveStatus` and `lastSavedAt` and records every backend operation durably, but lacks browser `beforeunload` unsaved warnings, periodic auto-checkpoint creation during sustained sessions, and client-side crash-recovery prompts (`localStorage` draft recovery banner).
5. **Project Versioning (`versions.py`, `projects/[id]/page.tsx`)**: Lists checkpoints and restores them undoably, but lacks version comparison (`diff`/summary between saved checkpoint and active scene).
6. **Parametric Structural Disclaimers**: Backend validates physical opening bounds and overlaps, but inspector/UI panels need explicit conceptual-design vs certified structural engineering notices.

---

## 3. Broken / Non-Compliant Items Found

- *None of the previously wired API endpoints returned 500s during the baseline 21-test suite*, except two operational production gaps found on inspection:
  1. **WebGL Unavailability Handling (`StarkViewport3D.tsx`)**: R3F `<Canvas>` is mounted unconditionally; browsers/headless environments without WebGL crash the canvas subtree into the error boundary rather than showing an inline graceful WebGL-unavailable fallback while keeping project/asset/AI panels usable.
  2. **Automated Frontend Test Suite (`apps/web/package.json`)**: No unit/component test script (`npm test`) exists.

---

## 4. Missing Features

1. **`.starkproj` Portable Project Package (Export & Import)**: No archive bundling `manifest.json`, `scene.json`, versions, attribution report, and geometry files with round-trip restore.
2. **Project Asset Attribution & License Summary Endpoint + Viewer**: Individual preview modals show license strings, but there is no unified project-level attribution & license compliance report export/dialog distinguishing built-in, user-uploaded, reconstructed, and AI-derived objects.
3. **Production Deployment, Reverse Proxy, CI/CD & Backup/Restore Tooling**:
   - Missing `.github/workflows/ci.yml`.
   - Missing `docker-compose.prod.yml` and Nginx HTTPS reverse-proxy configuration.
   - Missing automated database + object storage backup and verified restore scripts (`scripts/backup.sh`, `scripts/restore.sh`) and runbook.

---

## 5. Duplicate Functionality & Unused Components

- Export logic in `apps/api/app/api/v1/endpoints/scenes.py` (`export_scene_glb`) and `personal_assets.py` (`export_project_scene_multi_format`) serve `.glb` and multi-format `.glb/.gltf/.obj/.stl/.ply`; unified cleanly in frontend Export popover (`projects/[id]/page.tsx`) without backend duplication.
- No orphaned UI primitives remain under `apps/web/src/components/ui/` after Phase A–H redesign (`Button`, `IconButton`, `Badge`, `Panel`, `FormControls`, `NavigationUI`, `SurfacesUI`, `OverlayUI`, `Toast` are actively consumed).

---

## 6. Security Findings & Hardening Needs

1. **Missing HTTP Security Response Headers (`main.py`)**: FastAPI sets CORS and `X-Request-ID`, but lacks `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Permissions-Policy`.
2. **Structured Log Secret Redaction (`logging.py`)**: Exception traces or diagnostic messages could inadvertently log tokens/credentials unless sanitized (`Bearer ...`, `api_key=...`, `password=...`, `cookie=...`).
3. **`.starkproj` Archive Extraction Safety**: New archive importer must enforce strict ZIP bomb limits (entry count, compressed/uncompressed ratio/size caps) and reject path traversal (`..`, absolute paths).
4. **Auth & Upload Hardening Verified**: Passwords use Argon2id, mutating routes enforce CSRF, SVG/HTML/script injections are blocked in SVG/glTF parsers, `MAX_UPLOAD_FILE_BYTES` (25 MB images, 50 MB 3D models) enforced.

---

## 7. Performance Findings

- **Observed Baseline Metrics (`phase9_benchmark.py` target)**: Scene graph queries load `SceneNodeModel` rows indexed on `scene_id` and `asset_definition_id`; point cloud renderer already implements progressive sampling budgets (`pointSize`, `maxPoints`) and `OrbitControls` frame throttling.
- **Additional Optimizations Needed**:
  - Frontend scene node render memoization (`React.memo` on `SceneNodeRenderer`) and Three.js geometry/texture cache disposal checks on unmount.
  - Database indexes verified on foreign keys (`project_id`, `scene_id`, `parent_id`, `deleted_at`, `asset_definition_id`).
  - Documented live scene benchmark numbers across 10, 50, and 120 object scenes after all integration changes.

---

## 8. Database & Migration Assessment

- Ten sequential Alembic migrations (`20261129_0001` through `20261130_0010`) cleanly represent all tables (`users`, `user_sessions`, `projects`, `project_members`, `project_versions`, `scenes`, `scene_nodes`, `assets`, `capture_sets`, `representations`, `reconstruction_jobs`, `reconstruction_runs`, `edit_operations`, `ai_*`, `asset_definitions`, `scene_templates`).
- **Schema Preservation**: All remediation features reuse existing PostgreSQL tables (`scenes`, `project_versions`, `scene_nodes`, `assets`, `representations`, `reconstruction_jobs`) without destructive schema drops.

---

## 9. Integration Problems

- Multi-selection state exists in Zustand (`selectedNodeIds`) and backend (`batch-transform`, `align`), synced via `SceneHierarchyTree` and `StarkViewport3D`.
- Adding multi-scene switching, `.starkproj` round-trip packaging, reconstruction retry + duplicate prevention, expanded `/health` telemetry, and `beforeunload`/auto-checkpoint crash recovery completes end-to-end subsystem integration.

---

## 10. Prioritized Remediation Plan

| Priority | Stage | Deliverable |
| :--- | :--- | :--- |
| P0 | B | Expanded `/api/v1/health` telemetry (AI, Reconstruction Engine, GPU Worker, Queue stats, sanitized recent errors) + UI update |
| P0 | B | HTTP security headers (`main.py`) & log redaction (`logging.py`) |
| P0 | B | `.starkproj` export & secure ZIP import + `attribution-report` endpoint + UI modal/menu |
| P1 | C | Multi-scene create/list/rename/switch API + `SceneHierarchyTree` selector |
| P1 | C | Version comparison endpoint (`versions/{id}/compare`), `beforeunload` unsaved guard, auto-checkpointing & recovery banner |
| P1 | C | Reconstruction duplicate active-job prevention & `POST .../retry` endpoint + Retry button |
| P1 | C | WebGL unavailability fallback in `StarkViewport3D.tsx` + Parametric Concept-Design disclaimer |
| P1 | D | Frontend unit tests (`apps/web`), expanded E2E + security + round-trip backend tests |
| P2 | E–H | CI pipeline (`.github/workflows/ci.yml`), `docker-compose.prod.yml`, Nginx reverse proxy, verified backup/restore scripts (`scripts/backup.sh`, `scripts/restore.sh`), benchmark run, `docs/FINAL_RELEASE_REPORT.md` |
