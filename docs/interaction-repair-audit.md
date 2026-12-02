# STARK INTERFACE — Interaction & Visualization Repair Audit (Stage A)

**Date:** 2026-12-02  
**Repository:** `/Users/helloashish/Desktop/Project-3D` (`apps/web`, `apps/api`)  
**Scope:** End-to-end audit of existing implementation, live browser reproduction (`http://localhost:3015` + API `http://127.0.0.1:8015`), confirmed defects, root causes, component dependencies, proposed repairs, and regression risks.

---

## 1. Existing Architecture Overview

### Frontend (`apps/web/src/`)
- **Workspace Page (`app/projects/[id]/page.tsx`)**: Orchestrates React Query scene/library/asset state, keyboard shortcuts (`workspace-shortcuts.ts`), left/right panels, modals, onboarding, and `StarkViewport3D`.
- **3D Viewport (`components/viewport/StarkViewport3D.tsx`)**: Mounts React Three Fiber `<Canvas>`, scene node tree (`SceneNodeTreeRenderer`), GLB/PLY loaders (`MeshObject.tsx`, `spatial-data.ts`), camera controls (`CameraRig.tsx`, `camera-framing-math.ts`), selection/manipulation (`DirectTransformHandles.tsx`, `manipulation-math.ts`), context menus, floating selection bar (`FloatingSelectionBar.tsx`), and opt-in Interaction Diagnostics HUD.
- **Inspectors (`components/viewport/SimpleObjectInspector.tsx`, `NodeAndDisplayInspector.tsx`, `ParametricObjectInspector.tsx`, `MaterialInspectorSection.tsx`)**: Edit object name, dimensions, world/local transforms, parametric dimensions/openings, PBR materials, and reconstruction display settings.
- **Elements & Assets UI (`components/library/ModelThumbnail3D.tsx`, `ElementsLibraryPanel.tsx`, `MyAssetsPanel.tsx`, `LibraryAssetPreviewModal.tsx`, `app/projects/page.tsx`)**: Renders asset catalogs and personal assets using offscreen WebGL GLB rendering (`ModelThumbnail3D`) or backend SVG thumbnails.
- **State Store (`stores/workspace-store.ts`)**: Zustand store holding active tool (`select`, `move`, `rotate`, `scale`), `transformSpace` (`world` / `local`), snapping, selection (`selectedNodeId`, `selectedNodeIds`), camera mode/commands, panel widths, and save status.

### Backend (`apps/api/app/`)
- **Library (`api/v1/endpoints/library.py`, `services/library_catalog.py`, `services/library_generators.py`, `services/model_lod_builder.py`)**: Serves 90 built-in assets across 10 categories, procedural/real-world GLB generation, LOD serving (`?lod=low|medium|high`), fallback SVGs, and scene instantiation.
- **Scenes & Bounds (`api/v1/endpoints/scenes.py`, `services/scene_bounds.py`, `services/geometry_ops.py`)**: Persists scene nodes, transforms, parametric regenerations, batch operations, Open3D mesh measurements, and GLB/GLTF/STARKPROJ exports.

---

## 2. Confirmed Defects & Reproduced Root Causes

### Area 1: Elements Library Visual Thumbnails (Part 2)
1. **Flexbox/Grid Height Collapse in Elements Library (`ElementsLibraryPanel.tsx`) — Confirmed Live**
   - **Observed Behavior:** When browsing the default catalog (`90 elements`, 12 cards per page) or filtered multi-row results (`wall`, 7 cards), thumbnails collapse to **`0px` or `1px–10px` height** (`w=93px, h=0px..10px`). Cards display only text labels (`Cube`, `Exterior Wall`, `Modern Sofa`, `Floor Slab`, etc.), clipping even the `+ Add` buttons at default sidebar width. Only 1–2 item searches (e.g., `"sofa"`) show full square thumbnails.
   - **Root Cause:** In `ElementsLibraryPanel.tsx`, the scrolling grid `<div className="grid flex-1 grid-cols-2 content-start gap-2 overflow-y-auto pr-0.5">` contains `flex flex-col overflow-hidden` cards whose thumbnail slot (`<div className="relative aspect-square w-full overflow-hidden ...">`) omits `shrink-0` and `min-h` sizing. Under flex compression inside the constrained grid container, Chrome shrinks the `aspect-square` child down to `0–10px`.
2. **Cramped Card Layout & Action Overflow (`ElementsLibraryPanel.tsx`) — Confirmed Live**
   - **Observed Behavior:** At default `280px` left panel width (`199px` inner grid width -> `95px` card width), the card action row (`+ Add`, preview button, compare toggle) overflows off the right edge of the card, `"STATIC_MESH"` badge overlaps the lower portion of the 3D render, and header/category chips consume >50% of vertical space.
3. **Dashboard Asset Library Uses Low-Fidelity Wireframe SVGs (`app/projects/page.tsx`) — Confirmed Live**
   - **Observed Behavior:** The `/projects` `Asset Library` tab renders `<img src={getLibraryAssetThumbnailUrl(item.id)}>` (backend SVG) instead of `ModelThumbnail3D`. Shapes/walls (`Cube`, `Exterior Wall`, `Floor Slab`, `Refrigerator`) appear as flat white/gray boxes with diagonal triangle edge lines, while dark objects (`Stepped Roof Section`, `Flat-Screen TV`) appear as near-invisible dark silhouettes.
4. **Duplicate Hidden Mounts & Missing Diagnostic Error State (`page.tsx`, `ModelThumbnail3D.tsx`) — Confirmed Live**
   - **Observed Behavior:** Responsive desktop/mobile containers mount `ElementsLibraryPanel` twice (`12 ready` + `12 idle` `data-thumb-status` nodes). On `ModelThumbnail3D` error without a fallback image, no diagnostic error details are exposed, cache keys do not incorporate model version/LOD explicitly everywhere, and procedural/studio shadow presentation lacks subtle ground contact shadow. Furthermore, the `"My Assets"` pill in `ElementsLibraryPanel.tsx` calls `setLeftTab("my_assets")`, leaving `elementsSubTab` state dead/unreachable.

### Area 2: Selection vs Camera Focus & Projection Switching (Part 3)
1. **Projection Toggle Resets Camera Position/Target (`CameraRig.tsx`) — Confirmed in Source**
   - **Observed Behavior:** Clicking an object (`Modern Sofa` -> `Accent Chair` -> `Cube` -> `Floor Slab`) correctly leaves the camera untouched in current Perspective mode. However, toggling `Perspective` <-> `Orthographic` in `CameraRig.tsx` conditionally mounts a new `<PerspectiveCamera position={[4.5, 3.2, 5.5]}>` or `<OrthographicCamera position={[4.5, 3.2, 5.5]} zoom={70}>`, discarding the user's current orbit position, target, and framing.
2. **Focus Inaccessibility When Keyboard Listener Fails to Attach — Confirmed Live**
   - **Observed Behavior:** Pressing `F` after opening `/projects/[id]` fails to focus the selected object because the workspace shortcut listener fails to bind on initial page load (see Area 3). Additionally, orthographic focus updates `orthoZoom` without smooth interpolation parity or preserving camera orientation cleanly when switching projections.

### Area 3: Workspace-Scoped Keyboard Shortcuts (Part 4)
1. **Workspace Shortcut Listener Fails to Attach After Loading Screen (`app/projects/[id]/page.tsx`) — Confirmed Live**
   - **Observed Behavior:** Opening a project cold displays `<LoadingFrame label="LOADING PROJECT WORKSPACE..." />` while `detailQuery.isLoading` is `true`, so `workspaceRootRef.current` is `null` when `useEffect` (`lines 367–521`) runs on mount. Because the effect dependency array omits `detailQuery.isLoading` / `Boolean(detailQuery.data)`, `rootEl.addEventListener("keydown", onKeyDown)` **never attaches** unless an unrelated dependency updates later. Pressing `W`, `E`, `R`, `F` in the live browser left `Tool/Space: SELECT / WORLD` unchanged.
2. **Global Unscoped `Ctrl/Cmd + K` Listener in `CommandPalette.tsx` (`lines 76–87`) — Confirmed Live**
   - **Observed Behavior:** `CommandPalette.tsx` attaches its own `window.addEventListener("keydown")` that ignores `isEditableTarget` and open modals/inputs. Pressing `Ctrl+K` while typing inside the AI Assistant `<textarea>` opened the Command Palette anyway.
3. **Missing Key-Repeat Protection & Active Drag Cancel — Confirmed in Source**
   - `page.tsx` does not guard `if (e.repeat) return` for destructive/toggle actions (`Delete`, `Backspace`, `Ctrl+D`, `Ctrl+Z`, `Ctrl+Shift+Z`, `G`).
   - Clicking workspace buttons (`SceneHierarchyTree` rows, toolbar controls) can move focus onto a `<button>` outside the canvas without returning focus or handling workspace shortcuts uniformly when no editable control or modal is active.
   - Pressing `Escape` during an active 3D drag in `DirectTransformHandles.tsx` does not revert and cancel the active drag.

### Area 4: Control & Navigation Defects & Error Spam (Part 5)
1. **HTTP 400 Error Spam on Every Library Mesh Selection (`NodeAndDisplayInspector.tsx`, `scenes.py`) — Confirmed Live**
   - **Observed Behavior:** Selecting any inserted GLB asset (`Modern Sofa`, `Floor Slab`, etc.) triggers repeated **`400 Bad Request`** requests to `/api/v1/projects/{id}/representations/{rep_id}/measurements` (`RPly: Wrong magic number. Expected 'ply'` in backend logs).
   - **Root Cause:** `NodeAndDisplayInspector.tsx:189` calls `useMeshMeasurementsQuery` unconditionally at the top of the component (even in Simple mode!) for every `"mesh"` node, while `scenes.py:1489` passes GLB binary bytes into Open3D's PLY-only reader.
2. **Broken Command Palette Actions (`CommandPalette.tsx`) — Confirmed in Source**
   - `"nav-my-assets"` calls `setLeftTab("elements")` instead of `setLeftTab("my_assets")`.
   - `"nav-templates"`, `"nav-library"`, and `"ws-open-ai"` change tab state without ensuring `leftPanelOpen` / `rightPanelOpen` is `true`.
   - `"ws-export-glb"` calls `window.location.assign(getSceneExportGlbUrl(...))` without authenticated blob download / error handling.
3. **Broken Scene Hierarchy Selection Layout (`SceneHierarchyTree.tsx`) — Confirmed Live**
   - Selecting a node in the hierarchy renders 7 inline action buttons (`Up`, `Down`, `Rename`, `Duplicate`, `Lock`, `Delete`, `Visible`) on the same row, crushing labels like `"Modern Sofa"` and `"Floor Slab"` to `"M.."` and `"F.."`.
4. **Silent Errors, Geometry-Edit Duplicate Data Loss, & Overlapping Overlays**
   - `FloatingSelectionBar.tsx` and right-click context menus (`StarkViewport3D.tsx`) mutate without updating `saveStatus` or displaying errors.
   - `NodeAndDisplayInspector.tsx` `"Duplicate"` (`geometryEditMutation({ operation: "duplicate" })` -> `scenes.py:933`) drops `asset_definition_id`, `asset_version`, `geometry_type`, `parametric_config`, `material_overrides`, and `instance_properties`.
   - `handleQuickConstruct` (`page.tsx`) only searches `pageSize: 100`.
   - `ViewportOnboardingOverlay` (`bottom-3`) overlaps the `Interaction Diagnostics` HUD when diagnostics are enabled.
   - Duplicate `beforeunload` effects exist in `page.tsx` (`lines 305–313` and `356–365`).

### Area 5: Bounding Box Alignment, Unit Display, Transform Sync & Backend Duplication (Parts 6–10)
1. **Thin-Slab Corner Resize Handles Float Outside Object Bounds (`DirectTransformHandles.tsx`, `manipulation-math.ts`) — Confirmed Live**
   - **Observed Behavior:** Selecting `Floor Slab (4.40 x 0.22 x 3.40)` (`repro_06_floor_slab_resize.png`) places top corner white resize cubes floating above the top face (`y = +0.19m` instead of `+0.11m`) and bottom corner cubes sunk beneath the floor grid (`y = -0.19m` relative to center).
   - **Root Cause:** `DirectTransformHandles.tsx:398` sets `handleHalfH = computeSlabHandleVerticalExtent(effectiveDims.height, 0.38) * 0.5`, using it to position visible handle meshes (`line 1123`), the dimension pill (`line 1152`), screen anchors (`line 1005`), rotate stem (`line 1238`), AND drag origin (`line 557`: `actionHit.object.getWorldPosition(startHandlePos)`). Instead of displacing visible handles off the geometry box, visible handles must sit strictly on the true geometry boundary (`±halfW, ±halfH, ±halfD`), with enlarged **invisible pointer hit-target colliders** for thin objects.
2. **Inconsistent Metric Unit Pill (`"u"` instead of `"m"`) (`DirectTransformHandles.tsx:1156`, `library.py`) — Confirmed Live**
   - Metric parametric assets inserted via Library default `scaleStatus` to `"arbitrary"`, causing the viewport pill on `Modern Sofa` and `Floor Slab` to show `"4.40 × 0.22 × 3.40 u"` while Inspector shows `"SIZE (M)"`.
3. **Missing Pointer Cancel, Escape Drag Revert & Transform Consistency (`DirectTransformHandles.tsx`, `SimpleObjectInspector.tsx`) — Confirmed in Source**
   - `DirectTransformHandles.tsx` lacks `pointercancel` cleanup, `releasePointerCapture`, and `Escape` cancellation restoring initial drag transform.
   - `SimpleObjectInspector.tsx` converts rotation using `"YXZ"` Euler order whereas `NodeAndDisplayInspector.tsx` and backend `scenes.py` use `"XYZ"` Euler order.
   - `ResizeBoxHandles3D.tsx` and `ViewportCanvas.tsx` remain unused legacy components.
4. **Duplicate Route & Helper Block in `apps/api/app/api/v1/endpoints/scenes.py` — Confirmed in Source**
   - Lines `2790–3360` duplicate `_transform_dict_to_mat4`, `_mat4_to_transform_dict`, `_compute_world_matrix_map`, `_node_world_aabb`, `duplicate_scene_node`, `group_scene_nodes`, `ungroup_scene_node`, `batch_transform_nodes`, and `align_or_distribute_nodes` already defined at lines `2172–2742`.

---

## 3. Dependency Map & Repair Sequence

- `app/projects/[id]/page.tsx` ↔ `workspace-shortcuts.ts` ↔ `CommandPalette.tsx` (single workspace-scoped keyboard arbitration; fixes shortcuts & unlocks `F` focus / `R` resize).
- `ModelThumbnail3D.tsx` ↔ `spatial-data.ts` ↔ `camera-framing-math.ts` ↔ `ElementsLibraryPanel.tsx` ↔ `app/projects/page.tsx` (offscreen 3D thumbnails + studio lighting/shadow + layout grid + dashboard consistency).
- `CameraRig.tsx` ↔ `camera-framing-math.ts` ↔ `StarkViewport3D.tsx` (zero selection camera jump + Persp/Ortho state preservation + smooth explicit Focus).
- `DirectTransformHandles.tsx` ↔ `manipulation-math.ts` ↔ `StarkViewport3D.tsx` ↔ `SimpleObjectInspector.tsx` ↔ `NodeAndDisplayInspector.tsx` ↔ `scenes.py` (strict boundary handle anchors + invisible hit colliders + World/Local math + Euler parity + unit/measurement sync).

---

## 4. Regression Risks & Mitigations

| Risk | Mitigation |
| :--- | :--- |
| Breaking selection or orbit dragging when fixing handle hit colliders | Keep `userData.handleAction` raycast priority ahead of object picking and verify pointerdown/pointermove/pointerup/pointercancel/Escape tests. |
| Exhausting browser WebGL contexts when rendering many 3D thumbnails concurrently | Reuse singleton offscreen `WebGLRenderer`, limit queue concurrency, share geometry/material disposal, cache data URLs in memory + versioned `sessionStorage`. |
| Changing camera behavior breaks intentional presets/focus | Explicitly separate selection (`setSelectedNodeId`) from `triggerCameraCommand("focus")` and test A -> B -> C selection invariance in Persp & Ortho. |
| Blocking shortcuts inside valid workspace canvas/toolbar contexts vs blocking inside typing inputs | Centralize `shouldHandleWorkspaceShortcut` with strict editable/modal/workspace-root checks and attach listeners reliably once workspace root mounts. |
