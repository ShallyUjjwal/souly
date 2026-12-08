#!/usr/bin/env bash
# Souly restore verification: restores a backup into a THROWAWAY database,
# compares revision/counts with the backup manifest, then drops it.
#
#   ./deploy/restore-verify.sh /var/backups/souly/daily/2026-12-08T023000Z/database.dump.age
#
# The target name is always souly_restore_check_<UTC timestamp>; the script
# refuses any other database name and never restores over the live database.
# KEEP_RESTORE_DB=1 keeps the throwaway database for inspection.
#
# Encrypted artifacts need BACKUP_AGE_IDENTITY (mode 600, kept off the host or
# in the operator's secret store).
set -euo pipefail
umask 077

log() { printf '[restore-verify] %s\n' "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

DUMP="${1:?usage: restore-verify.sh <database.dump[.age]> [manifest.txt]}"
MANIFEST="${2:-$(dirname "$DUMP")/manifest.txt}"
COMPOSE="${COMPOSE_CMD:-docker compose}"

[ -f "$DUMP" ] || die "backup file not found: $DUMP"
[ -f "$MANIFEST" ] || die "manifest not found: $MANIFEST"

DB="souly_restore_check_$(date -u +%Y%m%d%H%M%S)_$$"
case "$DB" in
  souly_restore_check_*) ;;
  *) die "refusing unexpected target database name: $DB" ;;
esac
if [ "$DB" = "${POSTGRES_DB:-souly}" ]; then
  die "refusing to restore over the live database"
fi

manifest_value() {
  grep -m1 "^$1=" "$MANIFEST" | cut -d= -f2- | tr -d '\r'
}

EXPECTED_REVISION="$(manifest_value database_revision)"
EXPECTED_SHA="$(manifest_value database_dump_sha256)"
[ -n "$EXPECTED_REVISION" ] || die "manifest has no database_revision"
[ -n "$EXPECTED_SHA" ] || die "manifest has no database_dump_sha256"

if [ "${DUMP##*.}" = "age" ]; then
  : "${BACKUP_AGE_IDENTITY:?set BACKUP_AGE_IDENTITY to decrypt $DUMP}"
  command -v age >/dev/null || die "age not installed"
  decrypt() { age -d -i "$BACKUP_AGE_IDENTITY" "$DUMP"; }
else
  decrypt() { cat "$DUMP"; }
fi

log "verifying checksum before any restore"
# backup.sh records the checksum of the file as stored (the .age ciphertext for
# encrypted backups), and age output is not reproducible, so hash the file
# itself rather than the decrypted stream.
ACTUAL_SHA="$(sha256sum "$DUMP" | cut -d' ' -f1)"
[ "$ACTUAL_SHA" = "$EXPECTED_SHA" ] || die "checksum mismatch (expected $EXPECTED_SHA, got $ACTUAL_SHA)"

db_scalar() {
  $COMPOSE exec -T db sh -c \
    'psql -U "$POSTGRES_USER" -d "$0" -tAc "$1"' "$DB" "$1" 2>/dev/null || true
}

cleanup() {
  if [ "${KEEP_RESTORE_DB:-0}" = "1" ]; then
    log "KEEP_RESTORE_DB=1 - leaving $DB in place"
    return
  fi
  $COMPOSE exec -T db sh -c \
    'psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$0\" WITH (FORCE)"' \
    "$DB" >/dev/null 2>&1 || log "WARNING: could not drop $DB; drop it manually"
}
trap cleanup EXIT

log "creating throwaway database $DB"
$COMPOSE exec -T db sh -c \
  'psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"$0\" TEMPLATE template0"' \
  "$DB" >/dev/null

log "restoring $DUMP"
decrypt | $COMPOSE exec -T db sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$0" --no-owner --no-privileges --exit-on-error' \
  "$DB"

REVISION="$(db_scalar "select version_num from alembic_version")"
log "restored revision: $REVISION"
[ "$REVISION" = "$EXPECTED_REVISION" ] || die "revision mismatch (expected $EXPECTED_REVISION)"

for table in users workspaces workspace_members datasets reports auth_sessions; do
  expected="$(manifest_value "count_$table")"
  [ -n "$expected" ] || continue
  actual="$(db_scalar "select count(*) from $table")"
  log "count_$table expected=$expected actual=$actual"
  [ "$actual" = "$expected" ] || die "row-count mismatch for $table"
done

# Prove restored rows are readable through ordinary queries (no PII printed).
readable="$(db_scalar "select count(*) from users where email is not null")"
[ "${readable:-0}" -ge 1 ] || die "restored users table is not readable"
log "restored data readable (users with email: $readable)"

log "RESULT: restore verification passed for $DB"
