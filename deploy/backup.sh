#!/usr/bin/env bash
# Souly daily backup: PostgreSQL (pg_dump -Fc) + export files, encrypted,
# checksummed, with 7 daily / 4 weekly retention. Never uploads anything.
#
# Run from the repository root on the Docker host, as the deploy user:
#   BACKUP_ROOT=/var/backups/souly \
#   BACKUP_AGE_RECIPIENT=age1... \
#   ./deploy/backup.sh
#
# Required environment:
#   BACKUP_ROOT            Backup directory (ideally on a disk synced off-host).
#   BACKUP_AGE_RECIPIENT   age public key used to encrypt every artifact.
# Optional:
#   BACKUP_AGE_IDENTITY    age identity file (mode 600, offline) to verify the
#                          archive immediately with pg_restore --list.
#   BACKUP_ALLOW_UNENCRYPTED=1  Local dry runs only; never in production.
#   BACKUP_RETENTION_DAILY (default 7), BACKUP_RETENTION_WEEKLY (default 4)
#   COMPOSE_CMD            default "docker compose"
#
# The database password is read from the stack's .env by Docker Compose and is
# never passed on a command line or written to the manifest.
set -euo pipefail
umask 077

log() { printf '[backup] %s\n' "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

: "${BACKUP_ROOT:?set BACKUP_ROOT to the backup directory}"
BACKUP_ROOT="${BACKUP_ROOT%/}"
RETENTION_DAILY="${BACKUP_RETENTION_DAILY:-7}"
RETENTION_WEEKLY="${BACKUP_RETENTION_WEEKLY:-4}"
COMPOSE="${COMPOSE_CMD:-docker compose}"

command -v sha256sum >/dev/null || die "sha256sum not found"
if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
  command -v age >/dev/null || die "age not installed (https://age-encryption.org)"
elif [ "${BACKUP_ALLOW_UNENCRYPTED:-0}" != "1" ]; then
  die "BACKUP_AGE_RECIPIENT is required; set BACKUP_ALLOW_UNENCRYPTED=1 only for a local dry run"
else
  log "WARNING: BACKUP_ALLOW_UNENCRYPTED=1 - artifacts are NOT encrypted"
fi

mkdir -p "$BACKUP_ROOT"
chmod 700 "$BACKUP_ROOT"
LOCKDIR="$BACKUP_ROOT/.backup.lock"
if ! mkdir "$LOCKDIR" 2>/dev/null; then
  die "another backup appears to be running (remove $LOCKDIR only if stale)"
fi
trap 'rmdir "$LOCKDIR" 2>/dev/null || true' EXIT

STAMP="$(date -u +%Y-%m-%dT%H%M%SZ)"
DEST="$BACKUP_ROOT/daily/$STAMP"
if [ -e "$DEST" ]; then
  die "refusing to overwrite existing backup directory: $DEST"
fi
mkdir -p "$DEST"
chmod 700 "$DEST"

SUFFIX=""
ENCRYPTED="no"
if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
  SUFFIX=".age"
  ENCRYPTED="yes"
fi

encrypt() {
  if [ "$ENCRYPTED" = "yes" ]; then
    age -r "$BACKUP_AGE_RECIPIENT"
  else
    cat
  fi
}

sha_of() { sha256sum "$1" | cut -d' ' -f1; }

db_scalar() {
  $COMPOSE exec -T db sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$0"' "$1" | tr -d '\r'
}

log "dumping PostgreSQL (custom format)"
DUMP_FILE="database.dump$SUFFIX"
$COMPOSE exec -T db sh -c \
  'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges' \
  | encrypt > "$DEST/$DUMP_FILE"
[ -s "$DEST/$DUMP_FILE" ] || die "database dump is empty"
sha_of "$DEST/$DUMP_FILE" > "$DEST/$DUMP_FILE.sha256"

log "archiving export files (/srv/app/storage in the backend container)"
EXPORT_FILE="exports.tar.gz$SUFFIX"
$COMPOSE exec -T backend sh -c 'tar -C /srv/app/storage -czf - .' \
  | encrypt > "$DEST/$EXPORT_FILE"
[ -s "$DEST/$EXPORT_FILE" ] || die "export archive is empty"
sha_of "$DEST/$EXPORT_FILE" > "$DEST/$EXPORT_FILE.sha256"

log "recording revision, counts and checksums"
REVISION="$(db_scalar 'select version_num from alembic_version')"
{
  printf 'created_utc=%s\n' "$STAMP"
  printf 'database_revision=%s\n' "$REVISION"
  for table in users workspaces workspace_members datasets reports auth_sessions; do
    printf 'count_%s=%s\n' "$table" "$(db_scalar "select count(*) from $table")"
  done
  printf 'encrypted=%s\n' "$ENCRYPTED"
  printf 'database_dump_file=%s\n' "$DUMP_FILE"
  printf 'database_dump_sha256=%s\n' "$(sha_of "$DEST/$DUMP_FILE")"
  printf 'exports_file=%s\n' "$EXPORT_FILE"
  printf 'exports_sha256=%s\n' "$(sha_of "$DEST/$EXPORT_FILE")"
} > "$DEST/manifest.txt"

if [ -n "${BACKUP_AGE_IDENTITY:-}" ] && [ "$ENCRYPTED" = "yes" ]; then
  log "verifying archive readable with pg_restore --list"
  if age -d -i "$BACKUP_AGE_IDENTITY" "$DEST/$DUMP_FILE" \
      | $COMPOSE exec -T db pg_restore --list > "$DEST/.toc.txt"; then
    grep -q 'alembic_version' "$DEST/.toc.txt" || die "archive listing lacks alembic_version"
    rm -f "$DEST/.toc.txt"
  else
    rm -f "$DEST/.toc.txt"
    die "backup failed immediate pg_restore --list verification"
  fi
  if age -d -i "$BACKUP_AGE_IDENTITY" "$DEST/$EXPORT_FILE" | tar -tzf - >/dev/null; then
    log "export archive verified"
  else
    die "export archive failed tar verification"
  fi
elif [ "$ENCRYPTED" = "yes" ]; then
  log "WARNING: BACKUP_AGE_IDENTITY not set - checksums recorded but archive not opened"
fi

# Weekly copy: the Sunday run is promoted to weekly/<ISO week>.
if [ "$(date -u +%u)" = "7" ]; then
  WEEK="$(date -u +%G-W%V)"
  mkdir -p "$BACKUP_ROOT/weekly"
  if [ -e "$BACKUP_ROOT/weekly/$WEEK" ]; then
    log "weekly/$WEEK already exists - leaving it untouched"
  else
    cp -a "$DEST" "$BACKUP_ROOT/weekly/$WEEK"
    log "weekly copy created: weekly/$WEEK"
  fi
fi

prune() {
  local dir="$1" keep="$2" name
  [ -d "$dir" ] || return 0
  find "$dir" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' \
    | sort -r \
    | tail -n +$((keep + 1)) \
    | while IFS= read -r name; do
        case "$name" in
          [0-9][0-9][0-9][0-9]-*)
            log "retention: removing $dir/$name"
            rm -rf -- "$dir/$name"
            ;;
        esac
      done
}

prune "$BACKUP_ROOT/daily" "$RETENTION_DAILY"
prune "$BACKUP_ROOT/weekly" "$RETENTION_WEEKLY"

log "done: $DEST (revision $REVISION)"
log "sync $BACKUP_ROOT off-host (see docs/deployment/DEPLOYMENT.md); this script never uploads"
