# Architecture Overview

STARK INTERFACE is organized as a strict separation-of-concerns monorepo across four layers:

```text
+-------------------+       HTTP/JSON        +--------------------+
|   apps/web        | ---------------------> |   apps/api         |
|   Next.js (TS)    |                        |   FastAPI (Py)     |
+-------------------+                        +--------------------+
        ^                                      |        |        |
        | shared TS                            | SQL    | Redis  | Storage
        v                                      v        v        v
+-------------------+                     +--------+ +-----+ +---------+
| packages/*        | <--- Pydantic ----> |Postgres| |Redis| |Storage  |
| TS & Python       |                     +--------+ +-----+ |Adapter  |
+-------------------+                                   ^    +---------+
                                                        | Celery
                                                        v
                                             +---------------------+
                                             | workers/*           |
                                             | tasks / recon / ai  |
                                             +---------------------+
```

## Service Boundaries

1. **Frontend (`apps/web`)**
   - Next.js App Router with TypeScript and a dark CAD/engineering design system.
   - Shares contract types directly from `@stark/shared-types`, `@stark/scene-schema`, and `@stark/operation-schema`.
   - Phase 0 provides the workstation chrome, navigation rail, error boundaries, loading states, and live health telemetry without premature editor/dashboard features.

2. **Backend (`apps/api`)**
   - FastAPI application configured via `pydantic-settings`.
   - Exposes `GET /api/v1/health`, verifying PostgreSQL, Redis, storage root, and Celery worker responsiveness.
   - Uses structured logging with request-ID correlation (`X-Request-ID`) and standardized `ErrorEnvelope` responses.

3. **Asynchronous Workers (`workers/`)**
   - Independent Celery processes communicating via Redis broker/result backend.
   - Isolated queues: `tasks` (active diagnostics), `reconstruction` (Phase 1+ boundary), and `ai` (Phase 2+ boundary).

4. **Shared Data Contracts (`packages/`)**
   - `shared-types`: `Project`, `Asset`, `ReconstructionJob`, `ReconstructionRun`, `Representation`, `ProjectVersion`, spatial primitives, and API response envelopes.
   - `scene-schema`: `Scene`, `SceneNode`, and canonical right-handed `+Y`-up metric coordinate definitions.
   - `operation-schema`: `EditOperation` and operation target payloads.

5. **Storage Abstraction (`infrastructure/storage`)**
   - `StorageAdapter` defines `put_bytes`, `get_bytes`, `exists`, `delete`, `get_uri`, and `health_check`.
   - Phase 0 uses `LocalStorageAdapter` with path-traversal protection and atomic writes; `S3StorageAdapter` is reserved for Phase 1+.
