#!/usr/bin/env bash
# Run only after isolating the restored database from application traffic.
set -euo pipefail
: "${PGDATABASE:?Set PGDATABASE to the isolated restore database}"
if [[ "${LEARNFORGE_RESTORE_ISOLATED:-}" != yes ]]; then
    echo 'Confirm the restore is isolated with LEARNFORGE_RESTORE_ISOLATED=yes' >&2
    exit 2
fi
if (( $# != 0 )); then
    echo 'Supply the independent checkpoint on stdin' >&2
    exit 2
fi
# Bound input, accept one lowercase hexadecimal SHA-256 and optional newline.
checkpoint="$(head -c 66 | od -An -v -tx1 | tr -d ' \n')"
if [[ ! "$checkpoint" =~ ^(3[0-9]|6[1-6]){64}(0a)?$ ]]; then
    echo 'Invalid restore checkpoint' >&2
    exit 2
fi
checkpoint="$(printf '%b' "$(printf '%s' "${checkpoint:0:128}" | sed 's/../\\x&/g')")"
export PGCONNECT_TIMEOUT="${PGCONNECT_TIMEOUT:-10}"
# Validated hex is safe as a SQL literal. Keep it off the process argument list.
if ! printf "BEGIN; SET LOCAL lock_timeout='10s'; SET LOCAL statement_timeout='60s'; SELECT learnforge.prepare_restored_database('%s'); COMMIT;\n" "$checkpoint" |
    psql -X -q -w -v ON_ERROR_STOP=1 >/dev/null 2>&1; then
    echo 'Restore preparation failed; keep the database isolated' >&2
    exit 1
fi
echo 'Restore preparation committed'
