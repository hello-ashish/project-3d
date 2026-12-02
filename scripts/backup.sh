#!/usr/bin/env bash
set -euo pipefail

# STARK INTERFACE — Backup PostgreSQL database & storage artifacts
# Usage: ./scripts/backup.sh [output_dir]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
OUT_DIR="${1:-${REPO_ROOT}/backups}"
TIMESTAMP="$(date -u +"%Y%m%dT%H%M%SZ")"
TARGET_DIR="${OUT_DIR}/stark_backup_${TIMESTAMP}"

mkdir -p "${TARGET_DIR}"

PG_CONTAINER="${STARK_PG_CONTAINER:-stark_postgres}"
API_CONTAINER="${STARK_API_CONTAINER:-stark_api}"
PG_USER="${POSTGRES_USER:-stark_dev}"
PG_DB="${POSTGRES_DB:-stark_interface}"

echo "[1/3] Dumping PostgreSQL database '${PG_DB}' from container '${PG_CONTAINER}'..."
docker exec "${PG_CONTAINER}" pg_dump -U "${PG_USER}" -d "${PG_DB}" --format=custom --no-owner > "${TARGET_DIR}/postgres.dump"

echo "[2/3] Archiving object storage data from '${API_CONTAINER}:/app/storage_data'..."
TAR_RC=0
docker exec "${API_CONTAINER}" tar --warning=no-file-changed -czf - -C /app storage_data > "${TARGET_DIR}/storage_data.tar.gz" || TAR_RC=$?
if [ "${TAR_RC}" -ne 0 ] && [ "${TAR_RC}" -ne 1 ]; then
  echo "Fatal tar failure (exit ${TAR_RC})."
  exit "${TAR_RC}"
fi

echo "[3/3] Writing SHA-256 integrity manifest..."
(
  cd "${TARGET_DIR}"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum postgres.dump storage_data.tar.gz > SHA256SUMS
  else
    shasum -a 256 postgres.dump storage_data.tar.gz > SHA256SUMS
  fi
)

echo "Backup completed cleanly at: ${TARGET_DIR}"
