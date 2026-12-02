# Scene Graph, Save/Recovery, Security & Display Modes

## 1. Hierarchical Scene Graph

- **Coordinate System**: Right-handed, `+Y` up, `-Z` forward, canonical meters (`1 unit = 1 m`), convertible visually via project unit display (`meter`, `centimeter`, `millimeter`, `foot`, `inch`).
- **Node Types**: `group`, `mesh`, `point_cloud`, `spatial_graph`, `gaussian_splat`, `camera`, `annotation`.
- **Transforms (`Transform3D`)**: Translation (`Vector3`), Rotation (`Quaternion` `xyzw`), Scale (`Vector3`), applied cleanly to each nested Three.js `<group>` with parent-to-child hierarchical inheritance and `visible`/`locked` cascading.

## 2. Visual Editing & Scene Organization

- Drag-and-drop placement with ghost mesh preview, raycast ground/surface/wall alignment, and numeric coordinate entry.
- Single-select & Shift/Cmd multi-select, Transform Gizmo (`Translate`, `Rotate`, `Scale`, `World`/`Local` space, increment snap), and direct 3D Resize Handles (`aspectLock`, `dimLock`).
- Grouping, ungrouping, duplicate/mirror (`X`/`Y`/`Z`), align & distribute (`min`/`center`/`max`/`distribute`), reordering (`sortOrder`), and node hide/lock controls.

## 3. Save, Undo/Redo, Project Versioning & Crash Recovery

- **Continuous Mutation Persistence (Auto-Save)**: Every confirmed transform, parameter update, material edit, group operation, import, or AI approval commits immediately to PostgreSQL and appends a reversible entry in `edit_operations`. Browser refreshes reload exact database state with zero data loss.
- **Deterministic Undo & Redo**: `POST /api/v1/projects/{id}/scene/undo` and `/redo` replay or revert single or composite operations (`multiNodePatch`, `createdNodeSnapshot`, `replaceSceneSnapshots`, `deleteNodeIds`). AI approvals also create composite reversible operation entries.
- **Explicit Checkpoints & Version Restore (`versions.py`)**:
  - Users can trigger **Save Version / Save Checkpoint** (`POST /api/v1/projects/{id}/versions`), serializing an immutable canonical scene snapshot (`scene_snapshot.json`) into Storage and recording `ProjectVersionModel`.
  - Users can **Restore** any prior checkpoint (`POST /api/v1/projects/{id}/versions/{version_id}/restore`), atomically replacing active scene nodes (in topological parent-child pass order) while recording a reversible `EditOperationModel` audit entry so even a restore can be undone.
- **Failed Operation Recovery**: Invalid parameters (`422`), malformed uploads (`422`), or rejected/failed multi-step AI proposals roll back cleanly via SQL transaction isolation without corrupting active geometry.

## 4. Viewport Viewing Modes & Visual Consistency

- **Game Mode (`game`)**: Solid PBR surfaces, procedural/albedo/normal/roughness/AO textures, studio IBL lighting, directional soft shadows, ACES Filmic tone mapping.
- **Edit Mode (`edit`)**: Surface rendering overlaid with crisp architectural topology edges (`EdgesGeometry`) and interactive gizmo/resize/clip controls.
- **Point Cloud Mode (`point_cloud`)**: Renders raw/processed `.ply` point clouds (`RGB`, `Confidence`, `Elevation`, or `Uniform` coloring) backed by client-side `SpatialOctreeIndex` selection.
- **Components Mode (`component`)**: Highlights individual architectural components, groups, and hierarchy selection boundaries cleanly while preserving interactive picking.
- **Additional Render Styles**: `high_graphics`, `low_graphics` (`dpr [1,1]`, shadow map optimization), `sketch_3d`, `wireframe`, `dots`, and `splat` (`GaussianSplatObject` custom GLSL shader).

## 5. Security Controls

- **Authentication**: HttpOnly `stark_session` cookie + per-session `X-CSRF-Token` verified on all state-mutating endpoints + Redis sliding-window rate limiter on auth endpoints.
- **Authorization**: Every project, scene, version, representation, and AI route verifies active membership (`owner`/`editor`/`viewer`) via `_get_authorized_project`; read-only `viewer`s are blocked (`403`) from mutating scenes.
- **Personal Library Isolation**: Custom assets (`source_kind='user', is_public=false`), folders (`UserAssetFolderModel`), and personal templates (`source_kind='user'`) return `404` to non-owners.
- **Upload Sanitization**: Enforces extension & binary magic checks, script/traversal rejection, size (`50 MB`), and geometry limits (`500,000` vertices / `1,000,000` triangles).

