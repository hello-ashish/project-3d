# Development Setup

## Prerequisites

- **Docker & Docker Compose v2** (recommended for reproducible full-stack runs)
- For local non-Docker execution:
  - Node.js `>= 20` and npm `>= 10`
  - Python `>= 3.11`
  - PostgreSQL `16+`
  - Redis `7+`

## Option A: Full Stack with Docker Compose

1. Copy the environment template:

   ```bash
   cp .env.example .env
   ```

2. Start all services (`postgres`, `redis`, `api`, `worker`, `web`):

   ```bash
   docker compose up --build
   ```

3. Run in detached mode and inspect logs:

   ```bash
   docker compose up -d --build
   docker compose logs -f api worker web
   ```

4. Stop services (preserving database & Redis volumes):

   ```bash
   docker compose down
   ```

## Option B: Local Process Development

### 1. Start Infrastructure Only (or local Postgres/Redis)

```bash
cp .env.example .env
# Update DATABASE_URL, REDIS_URL, CELERY_BROKER_URL, CELERY_RESULT_BACKEND in .env
# to point to localhost instead of postgres/redis container hostnames.
docker compose up -d postgres redis
```

### 2. Backend (`apps/api`)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ./packages/shared-types -e ./packages/scene-schema -e ./packages/operation-schema -e ./infrastructure/storage
pip install -r ./apps/api/requirements.txt

cd apps/api
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Celery Worker (`workers/tasks`)

In a separate terminal with `.venv` activated:

```bash
pip install -r ./workers/tasks/requirements.txt
pip install -e ./workers/tasks
cd workers/tasks
celery -A stark_worker_tasks.celery_app worker -Q tasks,reconstruction,ai --loglevel=INFO
```

### 4. Frontend (`apps/web`)

```bash
npm install
npm run dev:web
```

## Verification Commands

- **TypeScript typecheck across workspace**: `npm run typecheck`
- **Next.js production build**: `npm run build:web`
- **Backend unit tests**: `cd apps/api && pytest`
- **Health endpoint check**: `curl -s http://localhost:8000/api/v1/health | python3 -m json.tool`
- **Queue diagnostic worker task**:

  ```bash
  python3 -c 'from stark_worker_tasks.tasks import ping_task; res = ping_task.delay({"probe": "phase0"}); print(res.get(timeout=10))'
  ```
