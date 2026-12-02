# STARK INTERFACE — Canva-Inspired 3D Workspace UX Audit & Architecture Plan

## 1. Executive Summary

An end-to-end UX and frontend code audit of `apps/web/src/app/projects/[id]/page.tsx`, `apps/web/src/stores/workspace-store.ts`, `apps/web/src/components/viewport/StarkViewport3D.tsx`, `apps/web/src/components/viewport/ViewportEditOverlays.tsx`, `apps/web/src/components/viewport/ResizeBoxHandles3D.tsx`, and `apps/web/src/components/viewport/NodeAndDisplayInspector.tsx` identified the concrete sources of visual clutter and interaction friction preventing non-technical users from creating 3D scenes effortlessly like in Canva.

---

## 2. Specific UX Problems Identified

### Problem 1: Top Header Toolbar Overcrowding, Wrapping & Competing Controls
- **Observed**: In `apps/web/src/app/projects/[id]/page.tsx` (`lines 564–1185`), a single `<header>` row attempts to house: back-to-dashboard link, STARK logo, project title, scale badge, save status dot, `Save Version` button, Undo/Redo, **12 tool buttons** (`Orbit`, `Pan`, `Select`, `Move`, `Rotate`, `Scale`, `Lasso`, `Box`, `Crop`, `Clip`, `Measure`, `Annotate`), `Snap`, `Aspect`, `DimLock`, `Hide`, `Delete`, `+ Add` popover, `Representation` selector, `Commands`, `Import 3D`, `Export` popover, `Fullscreen`, 3 panel toggles (`Left`, `Right`, `Bottom`), and `UserAccountMenu`.
- **Impact**: At 1024px–1440px widths, icons collapse/hide unpredictably or compete horizontally; text labels inside the editing toolbar waste space (`Snap`, `Aspect`, `DimLock`, `2xl:inline` labels); beginner tools (`Move`, `Rotate`, `Resize`) sit shoulder-to-shoulder with specialist photogrammetry tools (`Lasso`, `Box`, `Crop`, `Clip`, `Representation: Gaussian Splat`).

### Problem 2: Competing Toolbars & Excessive Viewport HUD Clutter
- **Observed**: Below the overloaded `<header>`, `page.tsx` renders another sub-header with 4 Center Tabs (`3D Viewport`, `Assets`, `Quality`, `Reconstruct 3D`) plus 14 camera/overlay buttons (`Persp`, `Ortho`, `Front/Back/Left/Right/Top/Iso`, `Focus`, `Reset`, `Grid`, `Axes`, `Boxes`, `Cameras`). Inside `StarkViewport3D.tsx`, top-left shows 4 status badges (`PERSPECTIVE · +Y UP`, `SCALE`, `sceneName`, point count), top-right shows 4 viewing-mode buttons (`Game Mode`, `Edit Mode`, `Point Cloud`, `Components`) AND 6 appearance buttons (`High`, `Low`, `3D Sketch`, `Wireframe`, `3D Dots`, `Splat`), and bottom-left renders a legend + performance telemetry bar. Additionally, `Bottom Tray` (`Processing`, `History`, `Selection`) opens by default (`bottomPanelOpen: true`).
- **Impact**: More than 45 UI chrome controls surround the 3D scene before a user adds a single object. The canvas shrinks below the target ≥70% visual dominance, and technical badges (`DC: 42`, `+Y UP`, `ARBITRARY`) intimidate casual designers.

### Problem 3: Default Left Tab & Library Terminology Mismatch
- **Observed**: `useWorkspaceStore` defaults `leftTab` to `"scene"` (`workspace-store.ts:346`). A new project opens to an empty Scene Hierarchy list instead of visual insertable elements. Meanwhile, user photo uploads and saved reusable 3D models are split/hidden behind confusing `Assets` tab naming (`Assets` in left tab vs `My Assets` inside Elements subtab vs center `Assets` capture gallery).
- **Impact**: Users opening an empty design project do not immediately see ready-to-use 3D shapes, furniture, or rooms to drag onto the canvas.

### Problem 4: Beginner-Unfriendly Engineering Gizmos (`TransformControls` + Separate `scale` Handles)
- **Observed**:
  - Clicking an object (`MeshObject.tsx`) selects it, **but does not let the user immediately drag it on the floor**. Instead, users must switch between separate tools (`V/Q` Select, `W` Move, `E` Rotate, `R` Resize), and `OrbitControls` owns `LEFT: THREE.MOUSE.ROTATE` by default (`CameraRig.tsx:99`).
  - `ViewportTransformGizmo` uses raw Drei `TransformControls` — thin overlapping red/green/blue lines with no axis letter labels (`X`, `Y`, `Z`), no prominent Canva-style rotation ring/knob by default, and no unified selection box + corner resize handles when simply clicking an object.
  - `ResizeBoxHandles3D.tsx` ONLY renders when `activeTool === "scale"`, relies on NDC approximations using camera right/up vectors, does not apply real-time Three.js scale/box visual scaling during drag (the mesh stays frozen until `onMouseUp` round-trips to the backend!), does not snap corners cleanly to ground Y, and lacks contextual axis locking/hiding.
  - Furthermore, dragging `Move` (`TransformControls`) sends free XYZ mutations to `onCommitTransform` which updates `transform` directly, with no live on-canvas ground snap guides, rotation badge, or `Escape`-to-cancel snapshot rollback.

### Problem 5: Empty Scene State Feels Empty & Uninviting
- **Observed**: `StarkViewport3D.tsx` (`lines 2011–2053`) displays `{projectName} · Empty 3D Scene` with small monospace text and four dense technical buttons (`Browse Elements`, `Starter Templates`, `Design with AI`, `Upload & Reconstruct`) and offers zero first-time onboarding guidance.
- **Impact**: No immediate clarity on "Click or drag from the left panel onto the canvas, click objects to drag/resize/rotate."

### Problem 6: Technical Inspector Overload in `NodeAndDisplayInspector.tsx`
- **Observed**: When selecting a simple cube, wall, or chair, `NodeAndDisplayInspector.tsx` (`1801` lines) immediately displays raw format strings (`GLB (TRIANGLE_MESH)`), polygon `ELEMENTS`, `EVIDENCE`, `CONFIDENCE`, 6 export download buttons, quaternion-converted `SCALE` inputs alongside `Parametric Geometry`, `MaterialInspectorSection`, `Representations & Semantics` (Spatial Graph / Gaussian Splat / Segment Objects / Add Parametric Component), `Geometry Operations` (`Extract`, `Voxelize`, `Remove Noise`, `Submesh`), `Scene Graph JSON`, `Measurements`, `Clip Plane`, and `Display Settings`.
- **Impact**: Users who simply want to rename `"Living Room Chair"`, change its `Width / Height / Depth`, nudge `X / Y / Z`, rotate it `90°`, change color/material, or duplicate/delete it must scroll past complex CAD/SfM engineering panels.

### Problem 7: Missing In-Canvas Selection Affordances (Floating Action Bar & Dimension Labels)
- **Observed**: There is no Canva-style floating action bar near the selected object (`Duplicate`, `Rotate +90°`, `Bring Forward` / layer align, `Lock`, `Delete`, `More`) and no subtle on-canvas dimension pill badges (`Length · Width · Height`) shown cleanly while selected or resizing/moving.

### Problem 8: No Clear Simple vs Advanced Mode Separation
- **Observed**: Point-cloud selection (`Lasso`, `Box`, `Crop`), `Gaussian Splat` / `Spatial Graph` generators, vertex/wireframe toggles, section clip planes, `Quality` inspection report, and `Reconstruct 3D` workflow are always mixed directly into the primary workspace chrome instead of cleanly living in an opt-in **Advanced Mode** toggle while preserving 100% access.

### Problem 9: Placement Ghost & Drop Workflow Can Feel Disconnected
- **Observed**: Dragging from Elements currently renders a simple ghost/spinner fallback (`PlacementGhost3D.tsx`) where furniture origins and bottom contact rely solely on half-height heuristic (`hitPoint.y += dims.height * 0.5`), whereas imported/custom GLBs might have arbitrary bottom bounds (`bounds.min.y !== -height/2`) and benefit from true bounding-box bottom flush placement (`y = surfaceY - localMinY`), smooth cursor-following ghost preview, alignment guides, and one-click ground/wall placement.

---

## 3. Target Architecture & Implementation Plan

### State Separation (Strict Decoupling)
1. **React UI State (`workspace-store.ts`)**: `interactionMode: "simple" | "advanced"` (default `"simple"`), `leftTab` (default `"elements"`), `rightTab`, panel open/width (`~280px` sidebars), `activeTool`, `onboardingDismissed`, `snapEnabled`, `translationSnap`, `rotationSnapDeg`, `resizeAspectLock`, `showDimensionsOverlay`.
2. **Active Drag / Transform State (Ref-based Three.js controller inside viewport)**: Temporary drag snapshot (`startTranslation`, `startQuaternion`, `startScale`, `startDims`, active handle, snap guide segments, `hasMutated`) lives in `useRef` and a lightweight HUD badge state — updated via Three.js object mutation inside pointer events / `useFrame` with zero heavy React tree re-renders during drag.
3. **Scene Graph & Server Sync**: Committed ONLY once on pointer release via a single atomic API mutation (`PATCH /scene/nodes/{id}` or `PATCH /scene/nodes/{id}/parameters`) so every drag is cleanly Undoable (`Ctrl/Cmd+Z`) in 1 step; pressing `Escape` mid-drag restores the exact pre-drag snapshot locally with zero API call.
4. **Pure Geometry / Manipulation Math Helper (`apps/web/src/components/viewport/manipulation-math.ts`)**: Shared pure functions (snapping, rotation increment snapping, corner resize math + anchor compensation so the opposite corner stays anchored on the floor!, parametric vs static resize payload mapping, ground-contact offset derivation, responsive toolbar overflow calculation) enabling deterministic unit testing.

### Component Breakdown
- **Workspace Shell**: `apps/web/src/app/projects/[id]/page.tsx` — calm 48px Studio Header (Back, STARK, editable Project Title, Save indicator, `Save`, `Simple | Advanced` segmented pill, `Templates`/`Import`, `Export`, Undo/Redo or History) + 42px **Icon-Only Editing Toolbar** (`Undo`, `Redo` | `Select`, `Add`, `Move`, `Rotate`, `Resize` | `Snap`, `Grid` | `View`, `More`) with responsive overflow into `More`. Left Panel tabs: `Elements` (default), `Scene`, `Templates`, `Materials`, `Uploads`, `My Assets`.
- **Direct Manipulation Subsystem**:
  - `manipulation-math.ts`: pure 3D manipulation, resize anchoring, snapping, parametric patch builder, ground-contact helpers.
  - `DirectTransformHandles.tsx`: unified Canva-style 3D selection box + X/Y/Z axis-colored labelled gizmo arrows (`X` red, `Y` green, `Z` blue) + corner & edge resize handles with opposite-corner floor anchoring & real-time live preview scaling + prominent Canva circular rotation knob/ring + subtle 3D dimension labels + direct horizontal XZ ground-plane drag when dragging selected object body.
  - `FloatingSelectionBar.tsx`: screen-projected floating action pill anchored smoothly above/beside the selected object (`Duplicate`, `Rotate +90°`, `Bring Forward`, `Lock`, `Delete`, `More`).
- **Contextual Inspector (`NodeAndDisplayInspector.tsx`)**:
  - **Simple Mode** (object selected): Editable Name, Quick Actions (`Duplicate`, `Center on Floor`, `Lock`, `Hide`, `Delete`), Dimensions (`Width`, `Height`, `Depth` calling parametric update or scale cleanly), Position (`X`, `Y`, `Z`), Rotation (`Y` / `XYZ` + quick `+90°`), Appearance/Material swatch shortcut, Parametric Wall Door/Window Openers (for walls), and a collapsed **Advanced Details** accordion.
  - **Simple Mode** (nothing selected): Calm Canvas Settings (`Floor Grid`, `Snap to Grid`, `Quick Add` shortcuts, `Simple / Advanced` explainer).
  - **Advanced Mode**: Exposes full Mesh Topology, Point Cloud tools, Gaussian Splat / Spatial Graph generation, Clip Plane, Measurements, Scene Reconstruction, Quality Reports, Bottom Processing/History tray, and Raw Node JSON.
- **Onboarding & First-Time Experience**:
  - `ViewportOnboardingOverlay.tsx`: friendly `"Start creating your 3D design"` empty state + dismissible 4-step interactive onboarding checklist/coachmark + `?` Keyboard Shortcuts popover.
