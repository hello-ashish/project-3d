# STARK INTERFACE — Control & Button Functionality Audit (Part 5 / Stage E)

**Date:** 2026-12-02  
**Scope:** Systematic verification and repair of every interactive button, toggle, menu item, shortcut trigger, and dialog action across the Workspace and Dashboard.

---

## 1. Control Inventory & Repair Summary

| Area | Control | Observed Defect / Risk | Status & Fix Applied |
| :--- | :--- | :--- | :--- |
| **Top Toolbar (`StudioTopToolbar.tsx`)** | `Undo` / `Redo` | Worked when enabled | Verified connected to undo/redo API + shortcut sync |
| | `Select (V)` / `+ Add` / `Move (W)` / `Rotate (E)` / `Resize (R)` | Keyboard activation failed on cold workspace load | Fixed `workspaceRootRef` shortcut listener attachment & visible dialog detection (`page.tsx`) |
| | `Snap (G)` / `Grid` / `World/Local Axes` | Toggles work; local/world math audited in Stage G | Preserved & verified |
| | `View` popover (`Persp`/`Ortho`, `Camera Presets`, `Focus`, `Reset`, `Dims`, `Bounds`, `Diagnostics`) | `Persp`/`Ortho` reset camera position to `[4.5, 3.2, 5.5]`; Diagnostics HUD overlapped Onboarding pill | Preserved pose/target/zoom across projection switch (`CameraRig.tsx`); relocated Diagnostics HUD (`StarkViewport3D.tsx`) |
| | `More` popover & Selection Actions (`Duplicate`, `Hide/Show`, `Delete`) | `onDuplicateSelected` lacked save status & error handling; `Export` used `<a download>` across origins | Added `setSaveStatus`/toast handling (`page.tsx`); added `downloadAuthenticatedFile` (`api.ts`) |
| | `Export` popover (`.starkproj`, `GLB`, `GLTF`, `OBJ`, `STL`, `PLY`, Scan PLY) | Cross-origin `<a download>` ignores `download` attribute and fails silently or navigates on 4xx | Replaced with authenticated `fetch(..., { credentials: "include" })` Blob download + toast errors |
| | `Simple`/`Advanced` mode switch, `Save` checkpoint, `Import`, `AI`, `?` Help, Left/Right panel toggles, `Fullscreen` | Working; `handleQuickConstruct` only checked page 1 (`100` items) | Added `searchLibraryAssets` fallback (`page.tsx`) |
| **Command Palette (`CommandPalette.tsx`)** | `Open My Assets` (`nav-my-assets`) | Opened `"elements"` tab instead of `"my_assets"` | Fixed to `setLeftTab("my_assets")` + `setLeftPanelOpen(true)` |
| | `Templates`, `Elements Library`, `Open AI Assistant` | Switched tab without expanding collapsed left/right panels | Ensured `setLeftPanelOpen(true)` / `!rightPanelOpen && toggleRightPanel()` |
| | `Export Scene as GLB` | Used `window.location.assign(...)` | Wired to `downloadAuthenticatedFile` + error toast |
| | Global `Ctrl/Cmd + K` hotkey | Fired while typing inside AI textarea or inputs | Scoped strictly via `isEditableTarget` & workspace `disableGlobalShortcut` |
| **Elements Library (`ElementsLibraryPanel.tsx`)** | Card Thumbnail & Quick Preview | Thumbnails collapsed to `0px–10px` height when browsing multi-row lists; `+ Add` / Preview clipped horizontally | Fixed flex/grid scroll wrapper + `shrink-0 aspect-[4/3]` + default `336px` left width; added explicit error state & studio shadows (`ModelThumbnail3D.tsx`) |
| | `"My Assets"` button vs dead `elementsSubTab` state | Dead conditional state alongside `setLeftTab("my_assets")` | Cleaned dead state; switches directly to `"my_assets"` |
| | `+ Add`, `Click-to-Place`, `Favorite`, `Pagination`, `Filters`, `Reset` | Working | Preserved & styled cleanly |
| **Scene Hierarchy (`SceneHierarchyTree.tsx`)** | Row action icons (`Up`, `Down`, `Rename`, `Delete`, `Focus`, `Lock`, `Eye`) | 6+ inline buttons crushed item titles to `"M.."` / `"F.."` | Kept compact `Focus`, `More (...)`, `Lock`, `Eye` inline; full reorder/rename/delete/duplicate actions accessible via context menu & `...` trigger |
| **Floating Selection Bar & Context Menus** | `Duplicate`, `Copy`, `Paste`, `Group`, `Ungroup`, `+90°`, `Floor`, `Lock`, `Hide`, `Focus`, `Delete` | Missing `setSaveStatus` / error recovery on Duplicate, Copy/Paste, Group/Ungroup, Hide/Lock, Delete | Wrapped mutations in `setSaveStatus("saving")` -> `"saved"` / `"save_failed"` (`FloatingSelectionBar.tsx`, `StarkViewport3D.tsx`) |
| **Inspectors (`SimpleObjectInspector.tsx`, `NodeAndDisplayInspector.tsx`)** | `useMeshMeasurementsQuery` (`/measurements`) | Fired unconditionally even in Simple Mode and failed HTTP `400` on every GLB mesh (`RPly: Wrong magic number`) | Gated query to `Advanced` mode in UI (`NodeAndDisplayInspector.tsx`) AND added `.glb` support in `compute_mesh_measurements` (`geometry_ops.py`) |
| | Advanced `Duplicate` (`geometryEditMutation`) | Dropped `asset_definition_id`, `parametric_config`, `material_overrides`, `instance_properties` | Fixed backend `execute_geometry_edit("duplicate")` (`scenes.py`) |
| **Dashboard (`app/projects/page.tsx`)** | `Asset Library` & `My Assets` card thumbnails | Used low-detail wireframe SVGs (`getLibraryAssetThumbnailUrl`) | Unified to `<ModelThumbnail3D>` matching workspace previews |
| **Modals (`LibraryAssetPreviewModal.tsx`)** | `Escape` close & GLB load error state | Pressing `Escape` did not close preview; failed GLB only logged to console | Added `Escape` handler and explicit `"3D preview unavailable"` error overlay |
