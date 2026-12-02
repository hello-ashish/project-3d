FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/apps/api

WORKDIR /app

# Install COLMAP + runtime libraries for Open3D and Pillow
RUN apt-get update && apt-get install -y --no-install-recommends \
    colmap \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    libidn2-0 \
    && rm -rf /var/lib/apt/lists/*

# Install shared Python schema & storage packages
COPY packages/shared-types /app/packages/shared-types
COPY packages/scene-schema /app/packages/scene-schema
COPY packages/operation-schema /app/packages/operation-schema
COPY infrastructure/storage /app/infrastructure/storage

RUN pip install --no-cache-dir \
    /app/packages/shared-types \
    /app/packages/scene-schema \
    /app/packages/operation-schema \
    /app/infrastructure/storage

# Install API dependencies (provides DB session, ORM models, storage & redis clients)
COPY apps/api/requirements.txt /app/apps/api/requirements.txt
RUN pip install --no-cache-dir -r /app/apps/api/requirements.txt

# Install worker dependencies & packages (includes Open3D)
COPY workers/tasks/requirements.txt /app/workers/tasks/requirements.txt
RUN pip install --no-cache-dir -r /app/workers/tasks/requirements.txt

COPY apps/api /app/apps/api
COPY workers /app/workers
RUN pip install --no-cache-dir \
    /app/workers/tasks \
    /app/workers/reconstruction \
    /app/workers/ai

WORKDIR /app/workers/tasks

CMD ["celery", "-A", "stark_worker_tasks.celery_app", "worker", "-Q", "tasks,reconstruction,ai", "--concurrency=2", "--loglevel=INFO"]
