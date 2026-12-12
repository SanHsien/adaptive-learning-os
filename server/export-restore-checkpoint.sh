#!/usr/bin/env bash
# Export a checkpoint from the authoritative source while all writers are stopped.
set -euo pipefail
: "${PGDATABASE:?Set PGDATABASE to the authoritative source database}"
if [[ "${LEARNFORGE_SOURCE_QUIESCED:-}" != yes || $# -ne 0 ]]; then
    echo 'Confirm all source writers are stopped with LEARNFORGE_SOURCE_QUIESCED=yes' >&2
    exit 2
fi
export PGCONNECT_TIMEOUT="${PGCONNECT_TIMEOUT:-10}"
if ! checkpoint="$(printf "%s\n" "BEGIN READ ONLY; SET LOCAL statement_timeout='60s'; SELECT learnforge.restore_security_fingerprint(); COMMIT;" | psql -X -qAt -w -v ON_ERROR_STOP=1 2>/dev/null)"; then
    echo 'Checkpoint export failed' >&2
    exit 1
fi
if [[ ! "$checkpoint" =~ ^[0-9a-f]{64}$ ]]; then
    echo 'Invalid source checkpoint' >&2
    exit 1
fi
printf '%s\n' "$checkpoint"
