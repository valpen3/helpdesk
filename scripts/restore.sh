#!/usr/bin/env bash
set -euo pipefail
export PGCONNECT_TIMEOUT=5
if (( $# != 3 )); then
    echo "Usage: bash scripts/restore.sh archive.dump tickets_restore_NAME control_ticket_id" >&2
    exit 2
fi
archive=$1
target=$2
control_ticket=$3
if [[ ! -r "$archive" || ! "$target" =~ ^tickets_restore_[a-z0-9_]{1,40}$ || ! "$control_ticket" =~ ^[1-9][0-9]{0,17}$ ]]; then
    echo "Invalid archive, test database name or ticket ID" >&2
    exit 2
fi
if [[ "$target" == "${PGDATABASE:-}" ]]; then
    echo "Test database must differ from PGDATABASE" >&2
    exit 2
fi

started=$SECONDS
pg_restore --list "$archive" >/dev/null
createdb --no-password --maintenance-db=postgres "$target"
pg_restore --no-password --single-transaction --exit-on-error --no-owner --no-privileges -d "$target" "$archive"
psql --no-password -X -v ON_ERROR_STOP=1 -d "$target" <<SQL
SELECT count(*) AS users FROM users;
SELECT count(*) AS tickets FROM tickets;
SELECT id, status FROM tickets WHERE id = $control_ticket;
SELECT 1 / count(*) AS control_ticket_present FROM tickets WHERE id = $control_ticket;
SQL
printf '%s restore_ok database=%s elapsed_seconds=%s\n' "$(date -u +%FT%TZ)" "$target" "$((SECONDS - started))"
