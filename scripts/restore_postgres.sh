#!/usr/bin/env bash
set -euo pipefail

# Verify checksum and restore a PostgreSQL 17 custom-format backup archive.
if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <path-to-backup.dump> [target_db]"
  exit 1
fi
DUMP_FILE="$1"
TARGET_DB="${2:-universal_erp_restore}"
DB_USER="${POSTGRES_USER:-postgres}"

if [[ -f "${DUMP_FILE}.sha256" ]]; then
  sha256sum -c "${DUMP_FILE}.sha256"
fi
pg_restore --list "${DUMP_FILE}" > /dev/null
createdb -U "${DB_USER}" "${TARGET_DB}" || true
pg_restore -U "${DB_USER}" -d "${TARGET_DB}" --clean --if-exists "${DUMP_FILE}"
echo "RESTORE_OK: ${TARGET_DB}"
