#!/usr/bin/env bash
set -euo pipefail

# STARK INTERFACE — Verified Restore for PostgreSQL & Storage Artifacts
# Usage: ./scripts/restore.sh <backup_dir> [--target-db <db_name>] [--skip-storage] [--storage-target <dir>]

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <backup_dir> [--target-db <db_name>] [--skip-storage] [--storage-target <dir>]"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKUP_DIR="$1"
shift || true

TARGET_DB="${POSTGRES_DB:-stark_interface}"
CUSTOM_DB=false
SKIP_STORAGE=false
STORAGE_TARGET=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --target-db)
      TARGET_DB="${2:-}"
      CUSTOM_DB=true
      shift 2
      ;;
    --skip-storage)
      SKIP_STORAGE=true
      shift
      ;;
    --storage-target)
      STORAGE_TARGET="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown option: $1"
      exit 1
      ;;
  esac
done

# Safety default: restoring into a separate verification DB does not overwrite live storage unless --storage-target is specified.
if [ "${CUSTOM_DB}" = true ] && [ -z "${STORAGE_TARGET}" ]; then
  SKIP_STORAGE=true
fi

PG_USER="${POSTGRES_USER:-stark_dev}"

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
if [ -n "${STARK_PG_HOST:-}" ]; then
  PG_PORT="${STARK_PG_PORT:-5432}"
  if [ "${CUSTOM_DB}" = true ]; then
    PGHOST="${STARK_PG_HOST}" PGPORT="${PG_PORT}" PGUSER="${PG_USER}" psql -d postgres -tc "SELECT 1 FROM pg_database WHERE datname = '${TARGET_DB}'" | grep -q 1 || \
      PGHOST="${STARK_PG_HOST}" PGPORT="${PG_PORT}" PGUSER="${PG_USER}" createdb "${TARGET_DB}"
  fi
  PGHOST="${STARK_PG_HOST}" PGPORT="${PG_PORT}" PGUSER="${PG_USER}" pg_restore \
    -d "${TARGET_DB}" \
    --clean --if-exists --no-owner \
    "${BACKUP_DIR}/postgres.dump"
else
  PG_CONTAINER="$(resolve_container "${STARK_PG_CONTAINER:-stark_postgres}" "postgres")"
  if [ "${CUSTOM_DB}" = true ]; then
    docker exec "${PG_CONTAINER}" psql -U "${PG_USER}" -d postgres -tc "SELECT 1 FROM pg_database WHERE datname = '${TARGET_DB}'" | grep -q 1 || \
      docker exec "${PG_CONTAINER}" createdb -U "${PG_USER}" "${TARGET_DB}"
  fi
  cat "${BACKUP_DIR}/postgres.dump" | docker exec -i "${PG_CONTAINER}" pg_restore \
    -U "${PG_USER}" \
    -d "${TARGET_DB}" \
    --clean --if-exists --no-owner
fi

if [ "${SKIP_STORAGE}" = true ]; then
  echo "[3/3] Skipping storage overwrite (verification/isolated mode)."
elif [ -n "${STORAGE_TARGET}" ]; then
  echo "[3/3] Extracting storage archive into '${STORAGE_TARGET}'..."
  mkdir -p "${STORAGE_TARGET}"
  tar -xzf "${BACKUP_DIR}/storage_data.tar.gz" -C "${STORAGE_TARGET}"
else
  API_CONTAINER="$(resolve_container "${STARK_API_CONTAINER:-stark_api}" "api")"
  echo "[3/3] Restoring storage_data archive into '${API_CONTAINER}:/app'..."
  cat "${BACKUP_DIR}/storage_data.tar.gz" | docker exec -i "${API_CONTAINER}" tar -xzf - -C /app
fi

echo "Restore completed successfully into database '${TARGET_DB}'."
