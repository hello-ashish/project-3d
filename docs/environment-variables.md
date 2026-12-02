# Environment Variables

All configuration is injected through environment variables or a local `.env` file (never commit `.env` to version control). See [`.env.example`](../.env.example) for the complete template.

## Runtime & API

| Variable | Description | Example / Default |
| --- | --- | --- |
| `ENVIRONMENT` | Runtime mode (`development`, `staging`, `production`, `test`) | `development` |
| `LOG_LEVEL` | Python logging level | `INFO` |
| `API_HOST` | FastAPI bind host | `0.0.0.0` |
| `API_PORT` | FastAPI bind port | `8000` |
| `API_V1_PREFIX` | Versioned API path prefix | `/api/v1` |
| `CORS_ORIGINS` | JSON array of allowed browser origins | `["http://localhost:3000"]` |

## PostgreSQL

Credentials must never be committed in source code. Supply either `DATABASE_URL` or both `POSTGRES_USER` and `POSTGRES_PASSWORD`.

| Variable | Description | Example / Default |
| --- | --- | --- |
| `POSTGRES_HOST` | Database hostname (`postgres` in Docker, `localhost` locally) | `postgres` |
| `POSTGRES_PORT` | Database port | `5432` |
| `POSTGRES_DB` | Database name | `stark_interface` |
| `POSTGRES_USER` | Database role name | *(required in `.env`)* |
| `POSTGRES_PASSWORD` | Database password | *(required in `.env`)* |
| `DATABASE_URL` | Full SQLAlchemy psycopg connection URI | `postgresql+psycopg://...` |

## Redis & Celery

| Variable | Description | Example / Default |
| --- | --- | --- |
| `REDIS_HOST` | Redis hostname | `redis` |
| `REDIS_PORT` | Redis port | `6379` |
| `REDIS_URL` | Redis connection URL | `redis://redis:6379/0` |
| `CELERY_BROKER_URL` | Celery broker URL | `redis://redis:6379/0` |
| `CELERY_RESULT_BACKEND` | Celery result store URL | `redis://redis:6379/1` |

## Storage Adapter

| Variable | Description | Example / Default |
| --- | --- | --- |
| `STORAGE_BACKEND` | Storage driver (`local` or `s3`) | `local` |
| `STORAGE_LOCAL_ROOT` | Filesystem root for `LocalStorageAdapter` | `/app/storage_data` |
| `STORAGE_S3_BUCKET` | S3 bucket name (Phase 1+) | `""` |
| `STORAGE_S3_ENDPOINT` | Custom S3-compatible endpoint (Phase 1+) | `""` |
| `STORAGE_S3_REGION` | S3 region (Phase 1+) | `us-east-1` |

## Frontend (`apps/web`)

| Variable | Description | Example / Default |
| --- | --- | --- |
| `NEXT_PUBLIC_APP_NAME` | Top bar title | `STARK INTERFACE` |
| `NEXT_PUBLIC_APP_PHASE` | Phase badge label | `Phase 0` |
| `NEXT_PUBLIC_API_URL` | Browser-accessible API base URL | `http://localhost:8000` |
| `INTERNAL_API_URL` | Server-side SSR API base URL (e.g. `http://api:8000` in Docker) | `http://localhost:8000` |
| `NEXT_PUBLIC_ENVIRONMENT` | Environment badge label | `development` |
