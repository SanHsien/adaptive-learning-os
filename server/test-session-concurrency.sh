#!/usr/bin/env bash
# Exercise two independent PostgreSQL connections with a shared predecessor.
set -euo pipefail
db="${1:-learnforge_ci}"
psql_cmd=(sudo -u postgres psql -X -qAt -v ON_ERROR_STOP=1 -d "$db")
query() { "${psql_cmd[@]}" -c "$1"; }
seed=$(query "SELECT replace(gen_random_uuid()::text, '-', '')")
issuer="concurrency-$seed"
old="$seed$seed"
first="${seed}$(printf '%032d' 1)"
second="${seed}$(printf '%032d' 2)"
tmp=$(mktemp -d)
first_pid=''
second_pid=''
cleanup() {
    if [[ -n "$first_pid" ]]; then kill "$first_pid" 2>/dev/null || true; wait "$first_pid" 2>/dev/null || true; fi
    if [[ -n "$second_pid" ]]; then kill "$second_pid" 2>/dev/null || true; wait "$second_pid" 2>/dev/null || true; fi
    query "DELETE FROM learnforge.sessions WHERE account_id IN (SELECT id FROM learnforge.accounts WHERE issuer='$issuer'); DELETE FROM learnforge.accounts WHERE issuer='$issuer';" >/dev/null
    rm -rf "$tmp"
}
trap cleanup EXIT
query "SELECT learnforge.rotate_session('$issuer','synthetic',decode('$old','hex'),NULL)" >/dev/null
mkfifo "$tmp/commands"
exec 3<>"$tmp/commands"
"${psql_cmd[@]}" <"$tmp/commands" >"$tmp/first.log" 2>&1 3>&- &
first_pid=$!
printf '%s\n' "BEGIN;" "SET LOCAL idle_in_transaction_session_timeout = '20s';" "SELECT learnforge.rotate_session('$issuer','synthetic',decode('$first','hex'),decode('$old','hex'));" "\\echo ROTATION_LOCKED" >&3
for ((i=0;i<100;i++)); do
    if grep -qx ROTATION_LOCKED "$tmp/first.log"; then break; fi
    sleep 0.1
done
grep -qx ROTATION_LOCKED "$tmp/first.log" || { cat "$tmp/first.log"; exit 1; }
"${psql_cmd[@]}" -c "SET application_name='$issuer'; SET statement_timeout='15s'; SELECT learnforge.rotate_session('$issuer','synthetic',decode('$second','hex'),decode('$old','hex'));" >"$tmp/second.log" 2>&1 3>&- &
second_pid=$!
locked=false
for ((i=0;i<100;i++)); do
    if [[ $(query "SELECT count(*) FROM pg_stat_activity WHERE application_name='$issuer' AND wait_event_type='Lock'") == 1 ]]; then locked=true; break; fi
    sleep 0.1
done
[[ "$locked" == true ]] || { cat "$tmp/second.log"; exit 1; }
printf '%s\n' "COMMIT;" "\\q" >&3
exec 3>&-
wait "$first_pid"
first_pid=''
if wait "$second_pid"; then echo 'Concurrent rotation unexpectedly succeeded' >&2; exit 1; fi
second_pid=''
grep -q 'Previous session was revoked' "$tmp/second.log" || { cat "$tmp/second.log"; exit 1; }
state=$(query "SELECT count(*) FILTER (WHERE token_digest=decode('$old','hex') AND revoked_at IS NOT NULL), count(*) FILTER (WHERE token_digest=decode('$first','hex') AND revoked_at IS NULL), count(*) FILTER (WHERE token_digest=decode('$second','hex')), count(*) FROM learnforge.sessions WHERE account_id IN (SELECT id FROM learnforge.accounts WHERE issuer='$issuer')")
[[ "$state" == '1|1|0|2' ]] || { echo "Unexpected rotation state: $state" >&2; exit 1; }
echo 'Concurrent session rotation passed'