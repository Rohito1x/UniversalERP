#!/usr/bin/env bash
set -euo pipefail

# Automated PostgreSQL 17 custom-format backup with SHA-256 verification.
BACKUP_DIR="${BACKUP_DIR:-/var/backups/universal-erp}"
DB_NAME="${POSTGRES_DB:-universal_erp}"
DB_USER="${POSTGRES_USER:-postgres}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/${DB_NAME}_${STAMP}.dump"

mkdir -p "${BACKUP_DIR}"
pg_dump -U "${DB_USER}" -d "${DB_NAME}" -Fc -f "${OUT_FILE}"
pg_restore --list "${OUT_FILE}" > /dev/null
sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"
find "${BACKUP_DIR}" -name "${DB_NAME}_*.dump*" -mtime +"${RETENTION_DAYS}" -delete
echo "BACKUP_OK: ${OUT_FILE}"
