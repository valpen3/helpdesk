#!/usr/bin/env bash
set -euo pipefail
umask 077
export PGCONNECT_TIMEOUT=5
: "${PGDATABASE:?Set PGDATABASE to the source database name}"
backup_dir=${BACKUP_DIR:-backups}
mkdir -p -- "$backup_dir"
exec 9>"$backup_dir/.lock"
flock -x 9

work_file=$(mktemp "$backup_dir/.ticket-dump.XXXXXXXX")
trap 'rm -f -- "$work_file"' EXIT
trap 'exit 1' HUP INT TERM
timestamp=$(date -u +%Y%m%dT%H%M%SZ)
archive="$backup_dir/tickets-$timestamp.dump"
if [[ -e "$archive" ]]; then
    echo "Backup already exists for $timestamp" >&2
    exit 1
fi

pg_dump --no-password --format=custom --file="$work_file"
pg_restore --list "$work_file" >/dev/null
mv -- "$work_file" "$archive"

shopt -s nullglob
copies=("$backup_dir"/tickets-????????T??????Z.dump)
excess=$(("${#copies[@]}" - 7))
if (( excess > 0 )); then
    rm -- "${copies[@]:0:excess}"
fi
printf '%s backup_ok archive=%s\n' "$(date -u +%FT%TZ)" "$archive"
