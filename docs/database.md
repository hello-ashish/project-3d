# Database & Migrations

STARK INTERFACE uses **PostgreSQL 16** with **SQLAlchemy 2.0** ORM models and **Alembic** migrations.

## Identifier & Temporal Conventions

- All primary and foreign keys use PostgreSQL `UUID` (`uuid.UUID` in Python, `string` UUID in TypeScript).
- All timestamps are timezone-aware (`TIMESTAMPTZ`, UTC).
- Structured scene transforms, coordinate conventions, bounds, and operation payloads use `JSONB`.

## Foundational Tables (Revision `20261129_0001`)

| Table | Primary Contract | Purpose |
| --- | --- | --- |
| `projects` | `Project` | Top-level workspace container and canonical coordinate frame |
| `scenes` | `Scene` | 3D scene graph root metadata and bounds |
| `scene_nodes` | `SceneNode` | Hierarchical scene graph nodes (`T * R * S` transforms) |
| `assets` | `Asset` | Raw captures, meshes, point clouds, and binary artifacts |
| `reconstruction_jobs` | `ReconstructionJob` | Requested reconstruction job specifications and input assets |
| `reconstruction_runs` | `ReconstructionRun` | Individual worker execution attempts and telemetry |
| `representations` | `Representation` | Produced spatial representations linked to assets & scene nodes |
| `edit_operations` | `EditOperation` | Ordered deterministic scene mutation log |
| `project_versions` | `ProjectVersion` | Immutable version checkpoints referencing scene & operation IDs |

## Running Migrations

Inside Docker (runs automatically when `api` container starts) or manually:

```bash
cd apps/api
alembic upgrade head
```

Create a new migration after model updates:

```bash
cd apps/api
alembic revision --autogenerate -m "describe_change"
```

Verify current migration state:

```bash
cd apps/api
alembic current
```
