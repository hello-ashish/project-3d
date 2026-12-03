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

PG_USER="${POSTGRES_USER:-stark_dev}"
PG_DB="${POSTGRES_DB:-stark_interface}"

resolve_container() {
  local explicit="$1"
  local service_name="$2"
  local compose_file="${STARK_COMPOSE_FILE:-}"
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "${explicit}"; then
    echo "${explicit}"
    return 0
  fi
  if [ -n "${compose_file}" ] && [ -f "${REPO_ROOT}/${compose_file}" ]; then
    local cid
    cid="$(docker compose -f "${REPO_ROOT}/${compose_file}" ps -q "${service_name}" 2>/dev/null || true)"
    if [ -n "${cid}" ]; then
      echo "${cid}"
      return 0
    fi
  fi
  for cf in docker-compose.yml docker-compose.prod.yml; do
    if [ -f "${REPO_ROOT}/${cf}" ]; then
      local cid
      cid="$(docker compose -f "${REPO_ROOT}/${cf}" ps -q "${service_name}" 2>/dev/null || true)"
      if [ -n "${cid}" ]; then
        echo "${cid}"
        return 0
      fi
    fi
  done
  echo "${explicit}"
}

if [ -n "${STARK_PG_HOST:-}" ]; then
  PG_PORT="${STARK_PG_PORT:-5432}"
  echo "[1/3] Dumping PostgreSQL database '${PG_DB}' from ${STARK_PG_HOST}:${PG_PORT}..."
  PGHOST="${STARK_PG_HOST}" PGPORT="${PG_PORT}" PGUSER="${PG_USER}" pg_dump -d "${PG_DB}" --format=custom --no-owner > "${TARGET_DIR}/postgres.dump"
else
  PG_CONTAINER="$(resolve_container "${STARK_PG_CONTAINER:-stark_postgres}" "postgres")"
  echo "[1/3] Dumping PostgreSQL database '${PG_DB}' from container '${PG_CONTAINER}'..."
  docker exec "${PG_CONTAINER}" pg_dump -U "${PG_USER}" -d "${PG_DB}" --format=custom --no-owner > "${TARGET_DIR}/postgres.dump"
fi

if [ -n "${STARK_STORAGE_LOCAL_ROOT:-}" ]; then
  echo "[2/3] Archiving local object storage from '${STARK_STORAGE_LOCAL_ROOT}'..."
  mkdir -p "${STARK_STORAGE_LOCAL_ROOT}"
  PARENT_DIR="$(dirname "${STARK_STORAGE_LOCAL_ROOT}")"
  BASE_NAME="$(basename "${STARK_STORAGE_LOCAL_ROOT}")"
  TAR_RC=0
  tar -czf "${TARGET_DIR}/storage_data.tar.gz" -C "${PARENT_DIR}" "${BASE_NAME}" || TAR_RC=$?
  if [ "${TAR_RC}" -ne 0 ] && [ "${TAR_RC}" -ne 1 ]; then
    echo "Fatal tar failure (exit ${TAR_RC})."
    exit "${TAR_RC}"
  fi
else
  API_CONTAINER="$(resolve_container "${STARK_API_CONTAINER:-stark_api}" "api")"
  echo "[2/3] Archiving object storage data from '${API_CONTAINER}:/app/storage_data'..."
  TAR_RC=0
  docker exec "${API_CONTAINER}" tar --warning=no-file-changed -czf - -C /app storage_data > "${TARGET_DIR}/storage_data.tar.gz" || TAR_RC=$?
  if [ "${TAR_RC}" -ne 0 ] && [ "${TAR_RC}" -ne 1 ]; then
    echo "Fatal tar failure (exit ${TAR_RC})."
    exit "${TAR_RC}"
  fi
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
