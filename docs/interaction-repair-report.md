# STARK INTERFACE — Interaction Repair & Stabilization Report

## Overview

This report documents the repairs completed across the existing STARK Interface frontend (`apps/web/`) and backend (`apps/api/`) codebase to stabilize 3D object thumbnails, viewport camera invariance, workspace-scoped keyboard shortcuts, bounds-aligned manipulation handles, inspector/backend transform parity, UI control wiring, and automated/browser test coverage.

Companion audit records created during investigation:
- [docs/interaction-repair-audit.md](file:///Users/helloashish/Desktop/Project-3D/docs/interaction-repair-audit.md)
- [docs/control-functionality-audit.md](file:///Users/helloashish/Desktop/Project-3D/docs/control-functionality-audit.md)

---

## Summary of Root Causes & Repairs

### 1. Elements Library & Dashboard 3D Thumbnails
- **Root causes fixed**:
  - `ElementsLibraryPanel.tsx` contained a dead `elementsSubTab` branch and coupled scroll overflow with the card grid, collapsing thumbnail containers (`0px`–`10px`).
  - `ModelThumbnail3D.tsx` observed viewport visibility with `root: null`, ignoring `rootMargin` inside `overflow-y-auto` panels, lacked WebGL `webglcontextlost` recovery, lacked directional shadows on a floor catcher, and masked unrenderable assets behind generic fallback state instead of surfacing explicit error diagnostics (`data-thumb-status="error"`).
  - Desktop viewport also mounted hidden `lg:hidden` `<Drawer>` elements containing 12 duplicate idle thumbnail cards.
  - `apps/web/src/app/projects/page.tsx` used flat SVG wireframes instead of real `ModelThumbnail3D` previews in Dashboard `My Assets` and `Asset Library`.
- **Repairs implemented**:
  - Updated `apps/web/src/components/library/ModelThumbnail3D.tsx`: exported `buildThumbnailCacheKey`, upgraded session cache prefix to `stark_3d_thumb_v3_`, added `webglcontextlost` recovery (`resetOffscreenRig`), enabled `PCFShadowMap` directional key lighting + `ShadowMaterial` studio ground plane, resolved the nearest scrollable ancestor for `IntersectionObserver` (`rootMargin: "600px"`), and added explicit `"Preview unavailable"` diagnostic UI (`data-thumb-status="error"` and `data-thumb-error`).
  - Updated `apps/web/src/components/library/ElementsLibraryPanel.tsx` and `apps/web/src/components/library/MyAssetsPanel.tsx`: separated scroll container from the 2-column grid, enforced `aspect-[4/3] min-h-[100px] w-full shrink-0` thumbnail slots, compacted category/quick filter strips, and added hover `"Preview 3D"`, skeleton loading states, and error retry controls.
  - Updated `apps/web/src/stores/workspace-store.ts`: set default `leftPanelWidth` to `336` (keeping `260` minimum clamp).
  - Updated `apps/web/src/app/projects/page.tsx`: switched Dashboard `My Assets` and `Asset Library` panels to `<ModelThumbnail3D>`.

### 2. Camera Selection Invariance & Persp/Ortho Parity
- **Root causes fixed**:
  - Toggling between `Perspective` and `Orthographic` camera modes reset camera distance/framing rather than preserving viewport pose.
- **Repairs implemented**:
  - Updated `apps/web/src/components/viewport/CameraRig.tsx` (`savedPoseRef` + `useEffect` on `[cameraMode, camera]`) so toggling `Perspective <-> Orthographic` preserves exact camera position, OrbitControls target, look direction, and matched zoom scale, while node selection remains strictly decoupled from camera movement.

### 3. Workspace-Scoped Keyboard Shortcuts & Modal Handling
- **Root causes fixed**:
  - Hidden mobile Drawers rendered invisible `[role="dialog"]` elements on desktop, interfering with shortcut gating and duplicating panels.
  - `Ctrl+K` Command Palette shortcuts fired inside editable textareas (`AI Assistant`), and several palette actions did not open closed left/right workspace rails (`nav-my-assets`, `nav-templates`, `nav-library`, `ws-open-ai`).
  - Workspace keydown handler dependencies omitted initial project load state (`hasWorkspaceData`), failing until panels re-rendered.
- **Repairs implemented**:
  - Updated `apps/web/src/app/projects/[id]/page.tsx`: gated mobile `<Drawer>`s behind `isMobileViewport` (`matchMedia("(max-width: 1023px)")`), removed duplicate `beforeunload` listener, fixed `workspaceRootRef` `keydown` effect dependencies (`hasWorkspaceData = Boolean(detailQuery.data)`), added visible dialog/menu gating and `toggle_command_palette` handling, and passed `disableGlobalShortcut` to `<CommandPalette />`.
  - Updated `apps/web/src/components/workspace/workspace-shortcuts.ts`: ignored `event.repeat` events and open `[role='menu']` overlays in `shouldHandleWorkspaceShortcut`.
  - Updated `apps/web/src/components/layout/CommandPalette.tsx` and `apps/web/src/components/library/LibraryAssetPreviewModal.tsx`: added `disableGlobalShortcut`, editable/dialog hotkey guards, panel-opening navigation actions (`nav-my-assets`, `nav-templates`, `nav-library`, `ws-open-ai`), `Escape` modal close, and `previewError` diagnostic overlay.

### 4. Object Bounds, Thin-Slab Resize Handles, Manipulation & Euler Parity
- **Root causes fixed**:
  - Thin-slab resize handles were visually displaced by `handleHalfH` above/below true geometry corners.
  - Corner resize passed world center against default bottom-origin assumptions in `manipulation-math.ts`, causing centered/thin geometry vertical drift, and lacked complete pointer capture cleanup/`pointercancel`/`Escape` revert.
  - Calibrated/parametric nodes displayed `"u"` instead of metric `"m"`.
  - `SimpleObjectInspector.tsx` converted quaternions with `"YXZ"` Euler order while `NodeAndDisplayInspector.tsx` and backend `scenes.py` used `"XYZ"`.
- **Repairs implemented**:
  - Updated `apps/web/src/components/viewport/manipulation-math.ts`: exported `computeResizeHandlePlacement` placing visual handles strictly at `[dir[0]*halfW, dir[1]*halfH, dir[2]*halfD]` with separated invisible collider offsets for thin slabs.
  - Updated `apps/web/src/components/viewport/DirectTransformHandles.tsx`: rendered visible corner/edge handles strictly at `placement.visualPosition` with invisible colliders (`<meshBasicMaterial transparent opacity={0} depthWrite={false} colorWrite={false} />`), computed `restWorldDims` from `pose.worldScale`, passed centered `pivotRatioFromMin: { x: 0.5, y: 0.5, z: 0.5 }`, rotated `startWorldPos` around `drag.pivotWorld` in `rotate_ring`, implemented `activePointerIdRef`, `releasePointerCapture`, `pointercancel`, and capture-phase `Escape` cancel/revert, and fixed calibrated unit pills (`m`).
  - Updated `apps/web/src/components/viewport/SimpleObjectInspector.tsx` & `apps/web/src/components/viewport/StarkViewport3D.tsx`: unified Euler order to `"XYZ"` and synced calibrated metric badges.

### 5. UI Controls & Backend API Repairs
- **Backend (`apps/api/`)**:
  - `apps/api/app/services/geometry_ops.py`: updated `compute_mesh_measurements` to detect `b"glTF"` and read `.glb` payloads directly via Open3D.
  - `apps/api/app/api/v1/endpoints/scenes.py`: updated `execute_geometry_edit` `"duplicate"` to preserve `asset_definition_id`, `asset_version`, `geometry_type`, `parametric_config`, `material_overrides`, and `instance_properties`; added `"scaleStatus": "calibrated"` to `_persist_new_glb_representation`; removed duplicate route/helper block.
- **Frontend (`apps/web/`)**:
  - `apps/web/src/components/viewport/NodeAndDisplayInspector.tsx`: gated `useMeshMeasurementsQuery` to `isMeshSelected && interactionMode === "advanced"`, eliminating spurious HTTP 400 calls during normal GLB selection.
  - `apps/web/src/components/viewport/SceneHierarchyTree.tsx`: compacted row controls (`Focus`, `MoreHorizontal`, `Lock`, `Eye`) so labels remain readable (`>= 68px` on `Floor Slab`) and moved row reordering into the context menu.
  - `apps/web/src/lib/api.ts`, `apps/web/src/components/workspace/StudioTopToolbar.tsx`, `apps/web/src/components/viewport/FloatingSelectionBar.tsx`, and `apps/web/src/app/projects/[id]/page.tsx`: added `downloadAuthenticatedFile` for authenticated `.starkproj`/GLB/GLTF/OBJ/STL/PLY/Scan downloads, wired `fetchLibraryAssets` fallback in `handleQuickConstruct`, synced `setSaveStatus` across duplicate actions, and aligned the `Interaction Diagnostics` HUD to the upper-left corner away from bottom onboarding controls.

---

## Automated & Browser Verification Results

### 1. Frontend Static Checks & Unit Tests
Executed via `npm --workspace=@stark/web run typecheck && npm --workspace=@stark/web test && npm --workspace=@stark/web run lint && NEXT_PUBLIC_API_URL="http://localhost:8015" npm --workspace=@stark/web run build`:
- **TypeScript (`tsc --noEmit`)**: Passed (exit 0).
- **Frontend Test Suite (`node --test tests/*.test.ts`)**: **17/17 passed** (`0` failed, `0` skipped) across:
  - `apps/web/tests/canva-manipulation.test.ts` (5 tests)
  - `apps/web/tests/interaction-repairs.test.ts` (3 tests)
  - `apps/web/tests/ux-repair.test.ts` (6 tests)
  - `apps/web/tests/workspace.test.ts` (3 tests)
- **ESLint (`next lint`)**: Passed (exit 0; 1 pre-existing `react-hooks/exhaustive-deps` warning at `apps/web/src/components/viewport/NodeAndDisplayInspector.tsx:331`).
- **Production Build (`next build`)**: Passed (exit 0; compiled and generated all 7 routes).

### 2. Backend Pytest Suite
Executed against isolated PostgreSQL@18 and Redis with `AUTH_RATE_LIMIT_MAX_ATTEMPTS=200`:
- `python -m pytest -v` in `apps/api/`: **25/25 passed** in `29.37s`, including extended GLB `/measurements` and `geometry/edit` duplication coverage in `apps/api/tests/test_bounds_and_transform_sync.py`.
- *Note*: Sequential execution of all 25 backend integration tests hits the default auth rate limiter (`AUTH_RATE_LIMIT_MAX_ATTEMPTS=20`) unless raised in the test environment.

### 3. Live Headless Chrome E2E & Cross-Resolution Verification
Executed via `node .../scratch/verify_repairs_e2e.mjs` against isolated web (`localhost:3015`) + API (`127.0.0.1:8015`):
- **Dashboard 3D Thumbnails**: Mounted 24 thumbnails with 21 initial above-the-fold ready (`w >= 80`, `h >= 80`).
- **Workspace Elements Library**: Mounted 12/12 visible cards (zero duplicate hidden-drawer mounts), all `data-thumb-status="ready"`, dimensions `120 × 99` CSS px with `240px` PNG captures; verified searches for `sofa`, `chair`, `wall`, `door`, `window`, `cube`, `tree`; verified 3D Preview modal open + `Escape` close; verified cache retention on tab switch.
- **Workspace Shortcuts & Editing**: Verified `R` / `W` / `E` / `F`, `Ctrl+D` (`38 -> 42` hierarchy items) + `Delete` (`42 -> 38`), `Ctrl+K` suppression inside `AI Assistant` textarea, `Ctrl+K` -> `My Assets (Personal Library)` navigation, `Floor Slab` hierarchy readability (`68px` width), `4.40 × 0.22 × 3.40 m` metric pill, selection camera invariance, and `Perspective <-> Orthographic` framing preservation.
- **Normal-Mode Errors**: `0` API 4xx/5xx errors and `0` non-favicon console errors prior to simulated error test (`http://localhost:3015/favicon.ico` returns browser 404 when no favicon asset is present).
- **Simulated Thumbnail Error Diagnostic**: Intercepted GLB (`500`) + fallback (`404`) and confirmed `"Preview unavailable"` + `"Failed to fetch GLB asset (500)"` UI rendered (`data-thumb-status="error"`).
- **Verified Responsive Viewports (zero horizontal overflow across all 5)**:
  - `1920x1080`: `/Users/helloashish/.gemini/antigravity/brain/0c93f360-acb6-46d7-bbfd-da6cbed9dbac/scratch/verified_res_1920x1080.png`
  - `1600x900`: `/Users/helloashish/.gemini/antigravity/brain/0c93f360-acb6-46d7-bbfd-da6cbed9dbac/scratch/verified_res_1600x900.png`
  - `1440x900`: `/Users/helloashish/.gemini/antigravity/brain/0c93f360-acb6-46d7-bbfd-da6cbed9dbac/scratch/verified_res_1440x900.png`
  - `1366x768`: `/Users/helloashish/.gemini/antigravity/brain/0c93f360-acb6-46d7-bbfd-da6cbed9dbac/scratch/verified_res_1366x768.png`
  - `1280x720`: `/Users/helloashish/.gemini/antigravity/brain/0c93f360-acb6-46d7-bbfd-da6cbed9dbac/scratch/verified_res_1280x720.png`
- **Additional Inspected Verification Captures**:
  - `verified_02_elements_all.png`, `verified_04_asset_preview_modal.png`, `verified_04b_persp_floor_slab_resize.png`, `verified_05_ortho_floor_slab_resize.png`, `verified_06_thumbnail_error_diagnostic.png` in `/Users/helloashish/.gemini/antigravity/brain/0c93f360-acb6-46d7-bbfd-da6cbed9dbac/scratch/`.

---

## Remaining Notes & Known Limitations
- **Pointer-Drag & `Escape` Cancel Live Coverage**: Resize handle geometry, thin-slab colliders, centered/bottom-origin corner math, `Escape` revert handlers, and `pointercancel` release are verified in unit tests (`interaction-repairs.test.ts` and `canva-manipulation.test.ts`) and inspected visually via live Persp/Ortho viewport screenshots; pointer drag + mid-drag `Escape` cancellation was verified at the unit/handler level rather than via synthetic screen-coordinate mouse dragging inside the live Chromium test script.
- **Minor Existing Warning**: `apps/web/src/components/viewport/NodeAndDisplayInspector.tsx:331` retains a pre-existing React `exhaustive-deps` lint warning, and `/favicon.ico` returns `404` when requested by browsers without a static icon file in `apps/web/src/app/`.
