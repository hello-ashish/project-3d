# STARK INTERFACE — Phase A Diagnosis & Complete Button Audit

> Recorded prior to implementing Phases B–H of the UX, 3D Interaction & Asset Library repair plan.

---

## 1. Root-Cause Engineering Diagnosis

| Subsystem | Observed Defect | Verified Root Cause | Repair Phase |
|---|---|---|---|
| **Elements Library & My Assets Thumbnails** | Cards fail to show crisp real 3D previews; broken `<img alt>` or flat dark SVGs appear depending on geometry/session origin | `ElementsLibraryPanel.tsx` and `MyAssetsPanel.tsx` render server SVGs (`render_glb_isometric_svg` in `library_catalog.py`), which skip non-indexed primitives, ignore glTF node matrices, paint flat dark triangles, and rely on cookie-authenticated `<img>` tags rather than Three.js WebGL renders. | **Phase B** |
| **Camera Auto-Zoom on Selection** | Clicking objects (`Object A -> B -> C`) or resizing side panels teleports/zooms the camera unexpectedly | `CameraRig.tsx` triggers on `[cameraCommand, sceneBoundsBox, selectedBoundsBox, camera, size]` and never resets `cameraCommand` in `workspace-store.ts`. Once `cameraCommand` is set once (e.g., reset/focus), every subsequent selection change mutates `selectedBoundsBox` and re-fires `cameraCommand`. | **Phase C** |
| **Keyboard Shortcut Interference** | Workspace keys (`W`/`E`/`R`/`F`/`Delete`/`G`) listen globally on `window` without verifying workspace focus scoping | `page.tsx` attaches a global `window` listener rather than scoping to a focusable `.workspace-root[tabindex="0"]` container and guarding editable/dialog targets consistently. | **Phase D** |
| **Broken / Incomplete UI Controls** | Duplicate doesn't switch selection; Floor drop uses stale `bounds.min.y`; `SimpleObjectInspector` Rotate +90° uses Euler; `Browse Library` fails when left panel collapsed; `Save Asset` lacks confirmation jump; `quickCatalogQuery` truncates at 60 | Audit across `FloatingSelectionBar`, `SimpleObjectInspector`, `MaterialInspectorSection`, `SaveAsAssetModal`, `StudioTopToolbar`, `page.tsx`. | **Phase E** |
| **Offset Selection Box / Broken Rotation & Scale Handles / Floor Slab Clipping** | Selection wireframe drifts meters away from moved/scaled objects; parametric resize double-scales (`scale` compounds across GLB regeneration); parented objects break handles; wide flat Floor Slabs overlap top/bottom handles; screen-space drag feels inconsistent | 1) `scenes.py:update_scene_node` updates `transform` without updating `bounds`, and `_apply_parametric_regeneration` ignores rotation/scale; 2) `computeNodePivotProfile` in `manipulation-math.ts` relied on stale backend `bounds - translation`; 3) `StarkViewport3D` R3F `<group scale={[1,1,1]}>` fails to reset mutated Three.js `.scale` after GLB replacement; 4) `DirectTransformHandles` used local `position/quaternion` instead of `matrixWorld`, fixed world handle sizes instead of camera-distance scaling, and NDC heuristics instead of ray-plane intersections. | **Phase F** |
| **Parametric vs Transform Scale Desync** | Shapes like Floor Slab (`length`/`thickness`/`width`), Cuboid, Door, Window, Column, Beam, Roof, Railing, Wedge, Pyramid, Prism, Capsule don't update parametric dimensions smoothly when dragged | `buildNodeResizePayload` in `manipulation-math.ts` only mapped a small subset of shapes/architectural slugs; missing `arch.floor`, `arch.roof`, `arch.door`, `arch.window`, `arch.column`, `arch.beam`, `arch.railing`, `shape.cuboid`, `shape.rect_prism`, `shape.plane`, `shape.pyramid`, `shape.prism`, `shape.wedge`, `shape.capsule`. | **Phase G** |

---

## 2. Complete Workspace Button & Control Audit Table

| Button / Control | Screen / Panel | Expected Action | Actual Behavior (Pre-Fix) | Dependency | Audit Status |
|---|---|---|---|---|---|
| **Asset Card Thumbnail / Preview** | Elements Library, My Assets | Render crisp 3D isometric model preview; click opens 3D GLB inspection modal | Relied on dark backend SVG or failed `<img>`; non-indexed GLBs rendered empty text SVG | Offscreen Three.js WebGL `ModelThumbnail3D` + GLB API | **Broken -> Fix in Phase B** |
| **+ Add / Click to Place** | Elements Library | Instantiate object on scene ground with collision offset & select it | Works via `instantiateLibraryAsset`, `page.tsx` quickCatalog truncated at `pageSize: 60` | `libraryApi` + `instantiateLibraryAsset` | **Partial (`pageSize: 60`) -> Fix in Phase E** |
| **Place (Cursor Placement)** | Elements Library | Enter cursor ghost placement mode on floor/wall/surface | Works properly (`setPendingPlacementAsset`) | `PlacementGhostController` | **Working** |
| **Select / Move / Rotate / Resize** | StudioTopToolbar (`V`/`Q`, `W`, `E`, `R`) | Switch active manipulation tool without moving camera | Works, though gizmo/handles were inaccurate on moved/rotated/scaled/parented nodes | `workspace-store` + `DirectTransformHandles` | **Partial -> Fix in Phase D & F** |
| **Snap (`G`)** | StudioTopToolbar | Toggle grid & rotation snap (`0.25m`, `15°`) via click and `G` key | Button works; `G` keyboard shortcut missing & global listener un-scoped | `workspace-store.toggleSnap` | **Partial -> Fix in Phase D** |
| **World / Local Space Toggle** | Direct Manipulation Bar / Toolbar | Align Move & Rotate handles to World axes or Object Local axes | Store had `transformSpace`, `DirectTransformHandles` lacked consistent Local vs World UI + `matrixWorld` axis frames | `workspace-store.transformSpace` | **Broken -> Fix in Phase F** |
| **Focus (`F`) & Reset View** | View Menu / Scene Tree Crosshair / Key `F` | Smoothly frame selected object (or entire scene) ONLY on explicit user trigger | Triggered repeatedly on every click selection change & panel resize because `cameraCommand` was never cleared | `CameraRig.tsx` + `workspace-store` | **Broken -> Fix in Phase C** |
| **Undo (`Ctrl+Z`) / Redo (`Ctrl+Shift+Z`)** | StudioTopToolbar / Shortcuts | Step backward/forward across project scene & parametric command log | Works via `/scene/undo` and `/scene/redo`; double-scaling could still affect display on redo without R3F resync | `useUndoSceneMutation` + R3F resync | **Partial -> Fix in Phase F** |
| **Duplicate (`Ctrl+D`)** | FloatingBar, Inspector, Toolbar, Shortcut | Duplicate node with offset AND immediately select the new duplicate | Cloned on server without selecting new node (`sortOrder + 1` / ID diff) | `useDuplicateSceneNodeMutation` | **Defect -> Fix in Phase E** |
| **Floor (Drop to Ground)** | FloatingBar, SimpleObjectInspector | Move object so its live world `Box3.min.y === 0` | Used stale backend `selectedNode.bounds.min.y` (wrong after scale/rotation/edit!) | Live `THREE.Box3` from `nodeGroupsRef` | **Broken -> Fix in Phase E** |
| **Rotate +90°** | FloatingBar, SimpleObjectInspector | Rotate +90° cleanly around World Up (+Y) axis | `FloatingSelectionBar` used `Quaternion.premultiply`, `SimpleObjectInspector` used `yawPitchRollDegToQuat` Euler | World-Y quaternion helper | **Inconsistent -> Fix in Phase E** |
| **Lock / Unlock** | FloatingBar, SimpleObjectInspector, Tree | Toggle `locked` state, prevent drags/edits when locked | Works properly via `updateSceneNode` | `useUpdateSceneNodeMutation` | **Working** |
| **Hide / Show** | SimpleObjectInspector, Tree | Toggle `visible` state cleanly | Works properly via `updateSceneNode` | `useUpdateSceneNodeMutation` | **Working** |
| **Delete (`Del`/`Backspace`)** | FloatingBar, Inspector, Tree, Shortcut | Delete unlocked selected node(s) cleanly and clear selection | Works (multi & single), except global key listener could fire outside workspace | Workspace focus scope + `deleteSceneNode` | **Partial -> Fix in Phase D** |
| **Save as Asset** | SimpleObjectInspector | Open SaveAsAsset modal, save selection to My Assets, navigate/feedback | Saves via `useSaveAsAssetMutation` without toast/feedback or tab jump to `My Assets` | `SaveAsAssetModal` + `setLeftTab("my_assets")` | **Partial -> Fix in Phase E** |
| **Browse Library (Material)** | MaterialInspectorSection | Open Left Panel on `Materials` tab | Switched `leftTab = "materials"` without ensuring `leftPanelOpen = true` | `setLeftPanelOpen(true)` + `setLeftTab("materials")` | **Defect -> Fix in Phase E** |
| **Restore Original Material** | MaterialInspectorSection | Clear material overrides and restore default object PBR surface | Calls `useApplyMaterialMutation({ restoreOriginal: true })` cleanly | Backend `materials.py` | **Working** |
| **Save / Import / Export / AI / Help** | StudioTopToolbar Header | Trigger save toast, Import 3D modal, Export modal, toggle AI drawer, toggle Shortcuts modal | All wired cleanly | Modals & API hooks | **Working** |
| **AI Assistant Apply / Reject** | AIAssistantPanel | Execute/revert structured 3D scene edits | Wired cleanly (`ai_executor.py` needs bounds sync helper too) | `ai_executor.py` | **Partial -> Fix in Phase F** |
| **Dev Interaction Diagnostics** | Viewport View Menu (Dev Opt-In) | Optional compact overlay showing live Tool, Space, World Box3, Scale, Parent Matrix | Not yet exposed | `showInteractionDiagnostics` in `workspace-store` | **Missing -> Add in Phase G** |

---

## 3. Post-Repair Status

All items flagged above as Broken, Defect, Partial, Inconsistent, or Missing were implemented and verified via automated tests (`14` frontend tests in `apps/web`, `25` backend pytest tests in `apps/api`), TypeScript (`tsc --noEmit`), ESLint (`next lint`), Next.js production build (`next build`), and Docker rebuild (`api` and `web` healthy). Live interactive browser execution remains blocked on this host machine due to macOS `EPERM` reading Chrome's `DevToolsActivePort`.

