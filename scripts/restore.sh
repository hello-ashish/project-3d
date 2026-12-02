#!/usr/bin/env bash
set -euo pipefail

# STARK INTERFACE — Verified Restore for PostgreSQL & Storage Artifacts
# Usage: ./scripts/restore.sh <backup_dir> [--target-db <db_name>]

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <backup_dir> [--target-db <db_name>]"
  exit 1
fi

BACKUP_DIR="$1"
shift || true

TARGET_DB="${POSTGRES_DB:-stark_interface}"
if [ "${1:-}" = "--target-db" ] && [ -n "${2:-}" ]; then
  TARGET_DB="$2"
fi

PG_CONTAINER="${STARK_PG_CONTAINER:-stark_postgres}"
API_CONTAINER="${STARK_API_CONTAINER:-stark_api}"
PG_USER="${POSTGRES_USER:-stark_dev}"

if [ ! -f "${BACKUP_DIR}/postgres.dump" ] || [ ! -f "${BACKUP_DIR}/storage_data.tar.gz" ]; then
  echo "Missing postgres.dump or storage_data.tar.gz in ${BACKUP_DIR}"
  exit 1
fi

if [ -f "${BACKUP_DIR}/SHA256SUMS" ]; then
  echo "[1/3] Verifying SHA-256 checksums..."
  (
    cd "${BACKUP_DIR}"
    if command -v sha256sum >/dev/null 2>&1; then
      sha256sum -c SHA256SUMS
    else
      shasum -a 256 -c SHA256SUMS
    fi
  )
fi

echo "[2/3] Restoring PostgreSQL archive into '${TARGET_DB}'..."
cat "${BACKUP_DIR}/postgres.dump" | docker exec -i "${PG_CONTAINER}" pg_restore \
  -U "${PG_USER}" \
  -d "${TARGET_DB}" \
  --clean --if-exists --no-owner

echo "[3/3] Restoring storage_data archive into '${API_CONTAINER}:/app'..."
cat "${BACKUP_DIR}/storage_data.tar.gz" | docker exec -i "${API_CONTAINER}" tar -xzf - -C /app

echo "Restore completed successfully into database '${TARGET_DB}'."
