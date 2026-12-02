# STARK INTERFACE

AI-powered 3D design, architectural construction, and photogrammetry reconstruction studio running in a genuine 3D metric workspace (`+Y` up, `-Z` forward, `1 unit = 1 meter`).

STARK INTERFACE combines a Canva-inspired visual asset browser, parametric architectural builders, physically based PBR material editing, starter 3D templates, an AI design assistant, personal asset libraries, custom 3D model import/export, and the original multi-view photogrammetry reconstruction pipeline in a single unified studio.

## Core Capabilities

- **Project & Scene Management**: Multi-project workspaces with role-based access control, hierarchical groups/layers, multi-selection, visibility/lock toggles, undo/redo operation stacks, and explicit saved version checkpoints with one-click restore.
- **Built-In 3D Elements & Model Library**: 10 searchable categories spanning basic geometric primitives, parametric architecture, furniture, household appliances, machines, vehicles, nature, scale figures, construction elements, and starter lighting props with LOD (`high`/`medium`/`low`), variants, favorites, and recents.
- **Parametric Geometry & Architectural Engine**: Real regenerating `.glb` builders for 13 geometric primitives and 10+ architectural components (walls with door/window cutouts, floors, roofs, doors, windows, columns, beams, stairs, railings).
- **Canva-Inspired 3D Manipulation**: Click or drag-and-drop placement with live 3D raycast ghosts, ground/surface/wall alignment, translate/rotate/scale gizmos, 3D bounding-box resize handles, snap grids, duplicate/mirror/group/ungroup/align/distribute, and keyboard shortcuts.
- **PBR Materials & Appearance Editor**: 34+ procedural PBR materials with albedo, normal, roughness, and ambient occlusion PNG texture maps, per-slot assignment, custom hex/roughness/metallic/opacity/emissive overrides, UV scaling/rotation/tiling, and saved project palettes.
- **3D Templates & Design Kits**: 26 starter room, architectural blockout, outdoor, showcase, and product studio templates plus user-saved personal templates.
- **AI Design Assistant**: Natural-language spatial planning grounded in live scene bounds, object hierarchy, and the asset catalog with pending preview ghosts, selective approval/rejection, reapply, and single-step composite undo.
- **Custom 3D Import, Personal Library & Multi-Format Export**: Validated inspection & import for `.glb`, `.gltf`, `.obj`, `.stl`, and `.ply` (preserving original source files alongside optional Open3D/Pillow mesh optimization), user-private **My Assets** folders, Save Selection as Asset, and individual or full-scene export to `GLB`, `glTF`, `OBJ`, `STL`, and `PLY`.
- **Photogrammetry Reconstruction Pipeline**: Capture set ingestion, image quality analytics, Celery + Redis asynchronous COLMAP / Open3D / neural depth reconstruction, and multi-representation viewing (Game, Edit, Point Cloud, Components, and Gaussian Splat modes).

## Repository Layout

```text
stark-interface/
  apps/
    web/                 # Next.js 15 App Router (TypeScript, React Three Fiber, Three.js, Zustand, TanStack Query)
    api/                 # FastAPI backend, SQLAlchemy 2.0, Alembic (0001..0010), Open3D, Pillow, NumPy
  workers/
    tasks/               # Celery worker entrypoint & runtime config
    reconstruction/      # COLMAP & Open3D reconstruction pipeline tasks
    ai/                  # Host depth sidecar & AI worker helpers
  packages/
    shared-types/        # Shared TS + Python Pydantic entities, units, transforms, health/error contracts
    scene-schema/        # Scene, SceneNode, canonical right-handed coordinate conventions
    operation-schema/    # Deterministic EditOperation & AI operation schemas
  infrastructure/
    docker/              # Dockerfiles (api, worker, web)
    database/            # PostgreSQL init configuration
    storage/             # LocalStorageAdapter & S3-compatible StorageAdapter boundary
  docs/                  # Architecture, DB, Asset Catalog, Geometry, AI, API, Deployment, Performance Report
  docker-compose.yml     # Full stack: Postgres 16, Redis 7, API, Worker, Web
```

## Quick Start (Docker Compose)

1. Configure environment variables:

   ```bash
   cp .env.example .env
   ```

   Review `POSTGRES_PASSWORD`, `DATABASE_URL`, `AI_PROVIDER` (`rule_based` or `openai` / `gemini`), and `NEXT_PUBLIC_API_URL`.

2. Build and start all services:

   ```bash
   docker compose up -d --build
   ```

3. Verify service endpoints:
   - **Web Studio**: `http://localhost:3000`
   - **API Health**: `http://localhost:8000/api/v1/health`
   - **OpenAPI Docs**: `http://localhost:8000/api/v1/docs`

4. Run database migrations (also verified inside `stark_api`):

   ```bash
   docker exec stark_api alembic upgrade head
   ```

5. Run verification tests:

   ```bash
   docker exec stark_api pytest -v /app/apps/api/tests
   cd apps/web && npx tsc --noEmit && npm run lint
   ```

## Documentation Index

- [System Architecture](docs/architecture.md)
- [Database Schema & Migrations](docs/database.md)
- [Asset System, Personal Library & Materials](docs/asset-system.md)
- [Parametric Geometry & Construction Generators](docs/parametric-geometry.md)
- [Scene Graph, Versioning, Recovery & Display Modes](docs/scene-integration.md)
- [AI 3D Design Assistant](docs/ai-assistant.md)
- [API Reference, Deployment Guide & Format Support](docs/api-and-deployment.md)
- [Performance Report, Benchmarks & Known Limitations](docs/performance-report.md)
- [Development Setup](docs/development-setup.md)
- [Environment Variables](docs/environment-variables.md)
- [Scene Coordinate Conventions](packages/scene-schema/CONVENTIONS.md)
