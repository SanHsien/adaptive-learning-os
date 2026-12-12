#!/usr/bin/env bash
# A stale owner session must lose authorization while waiting on an account lock.
set -euo pipefail
db="${1:-learnforge_ci}"
psql_cmd=(sudo -u postgres psql -X -qAt -v ON_ERROR_STOP=1 -d "$db")
query() { "${psql_cmd[@]}" -c "$1"; }
seed=$(query "SELECT replace(gen_random_uuid()::text, '-', '')")
issuer="revoke-race-$seed"
owner_token="${seed}$(printf '%032d' 1)"
fresh_token="${seed}$(printf '%032d' 2)"
member_token="${seed}$(printf '%032d' 3)"
owner=$(query "SELECT learnforge.issue_session('$issuer','owner',decode('$owner_token','hex'))")
member=$(query "SELECT learnforge.issue_session('$issuer','member',decode('$member_token','hex'))")
home=$(query "SELECT gen_random_uuid()")
tmp=$(mktemp -d)
first_pid=''
second_pid=''
cleanup() {
    if [[ -n "$first_pid" ]]; then kill "$first_pid" 2>/dev/null || true; wait "$first_pid" 2>/dev/null || true; fi
    if [[ -n "$second_pid" ]]; then kill "$second_pid" 2>/dev/null || true; wait "$second_pid" 2>/dev/null || true; fi
    query "DELETE FROM learnforge.membership_audit WHERE household_id='$home'; DELETE FROM learnforge.memberships WHERE household_id='$home'; DELETE FROM learnforge.households WHERE id='$home'; DELETE FROM learnforge.sessions WHERE account_id IN ('$owner','$member'); DELETE FROM learnforge.accounts WHERE issuer='$issuer';" >/dev/null
    rm -rf "$tmp"
}
trap cleanup EXIT
query "INSERT INTO learnforge.households VALUES ('$home'); INSERT INTO learnforge.memberships(household_id,account_id,role) VALUES ('$home','$owner','owner'),('$home','$member','guardian');" >/dev/null
mkfifo "$tmp/commands"
exec 3<>"$tmp/commands"
"${psql_cmd[@]}" <"$tmp/commands" >"$tmp/rotation.log" 2>&1 3>&- &
first_pid=$!
printf '%s\n' "BEGIN;" "SET LOCAL idle_in_transaction_session_timeout='20s';" "SELECT learnforge.rotate_session('$issuer','owner',decode('$fresh_token','hex'),decode('$owner_token','hex'));" "\\echo ROTATION_LOCKED" >&3
for ((i=0;i<100;i++)); do
    if grep -qx ROTATION_LOCKED "$tmp/rotation.log"; then break; fi
    sleep 0.1
done
grep -qx ROTATION_LOCKED "$tmp/rotation.log" || { cat "$tmp/rotation.log"; exit 1; }
"${psql_cmd[@]}" -c "SET application_name='$issuer'; SET statement_timeout='15s'; SET ROLE learnforge_app; SET learnforge.session_digest='$owner_token'; SELECT learnforge.revoke_membership('$home','$member');" >"$tmp/revoke.log" 2>&1 3>&- &
second_pid=$!
locked=false
for ((i=0;i<100;i++)); do
    if [[ $(query "SELECT count(*) FROM pg_stat_activity WHERE application_name='$issuer' AND wait_event_type='Lock'") == 1 ]]; then locked=true; break; fi
    sleep 0.1
done
[[ "$locked" == true ]] || { cat "$tmp/revoke.log"; exit 1; }
printf '%s\n' "COMMIT;" "\\q" >&3
exec 3>&-
wait "$first_pid"
first_pid=''
wait "$second_pid"
second_pid=''
grep -qx unauthenticated "$tmp/revoke.log" || { cat "$tmp/revoke.log"; exit 1; }
state=$(query "SELECT (SELECT count(*) FROM learnforge.memberships WHERE household_id='$home' AND account_id='$member' AND revoked_at IS NULL), (SELECT count(*) FROM learnforge.sessions WHERE token_digest=decode('$member_token','hex') AND revoked_at IS NULL), (SELECT count(*) FROM learnforge.membership_audit WHERE household_id='$home');")
[[ "$state" == '1|1|0' ]] || { echo "Unexpected stale revocation state: $state" >&2; exit 1; }
echo 'Concurrent stale-owner revocation rejected'
