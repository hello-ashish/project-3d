FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libegl1 \
    libgfortran5 \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    libidn2-0 \
    libopenblas0 \
    libx11-6 \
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

# Install API dependencies
COPY apps/api/requirements.txt /app/apps/api/requirements.txt
RUN pip install --no-cache-dir -r /app/apps/api/requirements.txt

COPY apps/api /app/apps/api
WORKDIR /app/apps/api

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
