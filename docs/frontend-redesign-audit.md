# STARK INTERFACE — Frontend Redesign Audit & Implementation Blueprint

> **Date:** 2026-12-01  
> **Scope:** Complete production UI/UX overhaul of `apps/web` across Parts 1–19 (UI Phases A–H), preserving 100% of existing API integration, PostgreSQL persistence, 3D geometry/rendering capabilities, reconstruction pipelines, and test contracts.

---

## 1. Existing Frontend Inventory

### Routes (`apps/web/src/app/`)
- `/` (`page.tsx`) — root redirect/entry.
- `/login`, `/register` — cookie session authentication screens.
- `/projects` (`projects/page.tsx`) — project workbench list/grid, search, sort, Create/Rename/Delete modals.
- `/projects/[id]` (`projects/[id]/page.tsx`, ~1,420 lines) — 3D workspace combining left panel (`Scene`, `Elements`, `Assets`, `Materials`, `Templates`), central `StarkViewport3D`, right panel (`Inspector`, `AI Assistant`), and bottom tray (`Processing`, `History`, `Selection`).
- `/system` (`system/page.tsx`) — dependency health & telemetry view.

### State & API Integration
- **State (`apps/web/src/stores/workspace-store.ts`)**: Zustand store governing tool selection (`select`, `move`, `rotate`, `scale`, `lasso`, `box`, `brush`, `measure`, `annotate`), display modes (`game`, `edit`, `point_cloud`, `component`), render styles (`high_graphics`, `low_graphics`, `sketch_3d`, `wireframe`, `dots`, `splat`), panel open/width states, placement state, clip planes, selection, and auto-save indicators.
  - *Gap*: Panel width, open/collapsed states, favorites, recent projects, theme preference, and fullscreen mode are ephemeral in memory instead of persisted to `localStorage`.
- **API Client (`apps/web/src/lib/api.ts`, `queries.ts`, `query-keys.ts`)**: Full TanStack Query v5 + typed `apiFetch` client with automatic cookie/CSRF handling across auth, projects, assets, capture sets, reconstructions, SSE events, scene graph, library catalog, materials, templates, AI assistant, personal library, custom import/export, and version checkpoints.
  - *Observation*: Backend endpoints support `PATCH /projects/{id}` (name, description, category, status), `POST /projects` + template duplication; project duplication & category change can execute directly against existing APIs!

### 3D Viewport (`apps/web/src/components/viewport/`)
- `StarkViewport3D.tsx`: R3F `<Canvas>`, `RoomEnvironment` IBL, directional soft shadows, ACES Filmic tone mapping, `CameraRig`, `SceneNodeTreeRenderer`, gizmo & resize handles, `PlacementGhost3D`, `ViewportEditOverlays`, `ViewportTelemetryCollector`, and context menu.
- `MeshObject.tsx`, `PointCloudObject.tsx`, `GaussianSplatObject.tsx`: Memoized node renderers with granular Zustand selectors and LRU shared GLB geometry/texture caching.

---

## 2. Visual, Structural & UX Gaps Identified

| Area | Current State | Production Redesign Target |
| --- | --- | --- |
| **Color & Theme Tokens** | Hardcoded dark hex values in `tailwind.config.ts` & `:root` with limited hover/surface hierarchy. | Centralized CSS variables (`--stark-bg-*`, `--stark-surface-*`, `--stark-accent-*`, `--stark-text-*`, `--stark-status-*`) mapped into Tailwind, ready for `[data-theme="light"]` without touching component files. |
| **Typography Hierarchy** | `font-mono` used across UI chrome, navigation, card titles, buttons, and paragraphs (`10px–11px` tight uppercase). | Clean geometric UI sans (`Inter` / system UI) with readable sizing (`12px–14px` body, clear headings/subtitles); `font-mono tabular-nums` reserved strictly for coordinates, dimensions, IDs, shortcuts, and telemetry. |
| **UI Component Kit** | 5 primitives only (`Badge`, `Button`, `Panel`, `StatusDot`, `LoadingFrame`). Repeated inline `<input>`, `<select>`, `<dialog>` styling across 30+ files. | Full `@/components/ui` library: `Button`, `IconButton`, `Tooltip`, `Input`, `SearchInput`, `Select`, `Dropdown`, `Checkbox`, `RadioGroup`, `Slider`, `Tabs`, `SegmentedControl`, `Card`, `Modal`, `Drawer`, `Popover`, `ContextMenu`, `Toast`, `Breadcrumb`, `Divider`, `Badge`, `EmptyState`, `LoadingIndicator`, `ProgressBar`, `Skeleton`, `ConfirmationDialog`. |
| **Global Shell & Palette** | Static `PHASE 1` / `PHASE 2` labels in `DashboardShell.tsx`; only 2 nav links; no quick launcher. | Clean studio header + left rail (`Projects`, `Recent Work`, `Templates`, `My Assets`, `Asset Library`, `System Health`, `Account Settings`), Breadcrumb context, plus global `Ctrl/Cmd + K` **Command Palette** triggering real routes, catalog insertions, and studio commands. |
| **Project Dashboard** | Basic table/grid of cards showing `EMPTY SCENE` placeholder text; missing category filter, template quick-start row, recent projects strip, duplicate/favorite actions, and onboarding state. | Creative studio hub with Welcome Banner, Quick-Start Templates strip, Recent Work row, category/search filters, architectural grid preview cards with favorite/duplicate/rename/category/delete menus, and unified `Toast` feedback. |
| **3D Workspace & Fullscreen** | Inline toolbar wraps/hides tools at medium widths; bottom tray uses fixed `h-32`; no Fullscreen mode; no persisted panel geometry; camera presets scattered. | Maximized viewport-first 3-region studio + resizable/collapsible side & bottom panels persisted via `localStorage`, grouped toolbar (Select, Transform, Geo Select, Add/Construct, Edit, View, Undo/Redo, Save/Export, Fullscreen), floating Mode/Display bar, and compact View Orientation widget. |
| **Browsers, Inspector, AI & Recon** | Functional logic already solid (`ElementsLibraryPanel`, `MyAssetsPanel`, `MaterialsLibraryPanel`, `TemplatesLibraryPanel`, `NodeAndDisplayInspector`, `AIAssistantPanel`, `ReconstructionPanel`), but dense `font-mono` `9px–10px` labels reduce readability and consistency. | Upgrade styling, spacing, empty states, form controls, warning severity hierarchy (Info / Concern / Blocker / Failure), AI floating/collapsible support, and responsive tablet/mobile drawers cleanly onto the unified UI kit. |
| **Accessibility & Motion** | Basic `aria-label`s; no unified `focus-visible` ring token or `prefers-reduced-motion` global rules. | Consistent `focus-visible` cyan ring, accessible roles/labels on modals/menus/tabs, and `@media (prefers-reduced-motion: reduce)` handling. |

---

## 3. Phased Execution Plan

- **UI Phase A**: Centralized design tokens (`globals.css`, `tailwind.config.ts`) + complete reusable `@/components/ui` library + `ToastProvider`.
- **UI Phase B**: Global Application Shell (`AppShell` replacing/upgrading `DashboardShell`), global `CommandPalette` (`Ctrl/Cmd + K`), `Projects`, `Templates`, `My Assets`, and `Asset Library` views cleanly wired to real backend APIs, plus redesigned `ProjectCard` & `ProjectsDashboardPage`.
- **UI Phase C**: Redesigned 3D Studio Workspace (`apps/web/src/app/projects/[id]/page.tsx`) with grouped toolbar, floating viewport Display & Camera Orientation bars, Fullscreen focus mode, and `localStorage` panel layout persistence + tablet/mobile responsive drawers.
- **UI Phase D**: Upgraded Canva-style `ElementsLibraryPanel`, `MyAssetsPanel`, `MaterialsLibraryPanel`, `TemplatesLibraryPanel`, and 3D `LibraryAssetPreviewModal` / `Import3DModelModal` / `SaveAsAssetModal`.
- **UI Phase E & F**: Typography, spacing, and severity polish across `NodeAndDisplayInspector`, `ParametricObjectInspector`, `MaterialInspectorSection`, `AIAssistantPanel` (with floating/docked toggle + shortcut `Cmd/Ctrl+J`), and `AssetUploadPanel` / `CaptureQualityReportView` / `ReconstructionPanel`.
- **UI Phase G & H**: Accessibility/reduced-motion pass, `npx tsc --noEmit`, `npm run lint`, Docker production `web` + `api` build, and end-to-end backend + HTTP/SSR verification.
