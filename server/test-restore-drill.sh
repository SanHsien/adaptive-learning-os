#!/usr/bin/env bash
# Exercise real dump and restore against disposable synthetic databases.
set -euo pipefail
base="${1:-learnforge_ci}"
suffix="$(sudo -u postgres psql -X -qAt -d "$base" -c "SELECT replace(gen_random_uuid()::text, '-', '')")"
source_db="lf_src_$suffix"
restore_db="lf_dst_$suffix"
tmp="$(mktemp -d)"
source_created=false
restore_created=false
cleanup() {
    if "$restore_created"; then sudo -u postgres dropdb "$restore_db" || true; fi
    if "$source_created"; then sudo -u postgres dropdb "$source_db" || true; fi
    rm -rf -- "$tmp"
}
trap cleanup EXIT
sudo -u postgres createdb -T "$base" "$source_db"
source_created=true
sudo -u postgres createdb "$restore_db"
restore_created=true
query() { sudo -u postgres psql -X -qAt -v ON_ERROR_STOP=1 -d "$1" -c "$2"; }
query "$source_db" "
INSERT INTO learnforge.accounts(id,issuer,subject)
VALUES ('11111111-1111-4111-8111-111111111111','restore-drill','owner');
INSERT INTO learnforge.households(id) VALUES ('22222222-2222-4222-8222-222222222222');
INSERT INTO learnforge.memberships(household_id,account_id,role)
VALUES ('22222222-2222-4222-8222-222222222222','11111111-1111-4111-8111-111111111111','owner');
INSERT INTO learnforge.sessions(token_digest,account_id,expires_at)
VALUES (sha256(convert_to('restore-drill','UTF8')),'11111111-1111-4111-8111-111111111111',now()+interval '1 hour');
INSERT INTO learnforge.learners(household_id,id)
VALUES ('22222222-2222-4222-8222-222222222222','33333333-3333-4333-8333-333333333333');
INSERT INTO learnforge.subjects(household_id,learner_id,id)
VALUES ('22222222-2222-4222-8222-222222222222','33333333-3333-4333-8333-333333333333','44444444-4444-4444-8444-444444444444');
INSERT INTO learnforge.sync_epochs(household_id) VALUES ('22222222-2222-4222-8222-222222222222');
"
export_checkpoint() { sudo -u postgres env PGDATABASE="$source_db" LEARNFORGE_SOURCE_QUIESCED=yes bash "$(dirname "$0")/export-restore-checkpoint.sh"; }
prepare() { printf '%s\n' "$1" | sudo -u postgres env PGDATABASE="$restore_db" LEARNFORGE_RESTORE_ISOLATED=yes bash "$(dirname "$0")/prepare-restored-database.sh"; }
# Subject deletion alone must invalidate a backup while membership is unchanged.
sudo -u postgres pg_dump -Fc "$source_db" > "$tmp/pre-deletion.dump"
[[ "$(query "$source_db" "SELECT set_config('learnforge.session_digest',encode(sha256(convert_to('restore-drill','UTF8')),'hex'),true);
SELECT learnforge.delete_subject('22222222-2222-4222-8222-222222222222','33333333-3333-4333-8333-333333333333','44444444-4444-4444-8444-444444444444',0)->>'status';" | tail -n 1)" == deleted ]]
deletion_checkpoint="$(export_checkpoint)"
sudo -u postgres pg_restore --exit-on-error -d "$restore_db" < "$tmp/pre-deletion.dump"
deletion_epoch="$(query "$restore_db" "SELECT epoch FROM learnforge.sync_epochs WHERE household_id='22222222-2222-4222-8222-222222222222'")"
if prepare "$deletion_checkpoint" > "$tmp/deletion-rejected.log" 2>&1; then
    echo 'Backup predating subject deletion unexpectedly accepted' >&2
    exit 1
fi
grep -q 'Restore preparation failed' "$tmp/deletion-rejected.log"
[[ "$(query "$restore_db" "SELECT count(*) FROM learnforge.subjects WHERE id='44444444-4444-4444-8444-444444444444'")" == 1 ]]
[[ "$(query "$restore_db" "SELECT count(*) FROM learnforge.sessions WHERE account_id='11111111-1111-4111-8111-111111111111' AND revoked_at IS NULL")" == 1 ]]
[[ "$(query "$restore_db" "SELECT epoch FROM learnforge.sync_epochs WHERE household_id='22222222-2222-4222-8222-222222222222'")" == "$deletion_epoch" ]]
sudo -u postgres pg_dump -Fc "$source_db" > "$tmp/post-deletion.dump"
sudo -u postgres pg_restore --exit-on-error --clean --if-exists -d "$restore_db" < "$tmp/post-deletion.dump"
prepare "$deletion_checkpoint"
[[ "$(query "$restore_db" "SELECT count(*) FROM learnforge.subjects WHERE id='44444444-4444-4444-8444-444444444444'")" == 0 ]]
[[ "$(query "$restore_db" "SELECT count(*) FROM learnforge.subject_tombstones WHERE subject_id='44444444-4444-4444-8444-444444444444'")" == 1 ]]
sudo -u postgres pg_dump -Fc "$source_db" > "$tmp/old.dump"
query "$source_db" "UPDATE learnforge.memberships SET revoked_at=now() WHERE household_id='22222222-2222-4222-8222-222222222222';"
if sudo -u postgres env -u LEARNFORGE_SOURCE_QUIESCED PGDATABASE="$source_db" bash "$(dirname "$0")/export-restore-checkpoint.sh" > "$tmp/unconfirmed.out" 2>/dev/null; then
    echo 'Unconfirmed source unexpectedly exported a checkpoint' >&2
    exit 1
fi
[[ ! -s "$tmp/unconfirmed.out" ]]
checkpoint="$(export_checkpoint)"
[[ "$checkpoint" == "$(query "$source_db" 'SELECT learnforge.restore_security_fingerprint()')" ]]
[[ "$checkpoint" =~ ^[0-9a-f]{64}$ ]]
sudo -u postgres pg_restore --exit-on-error --clean --if-exists -d "$restore_db" < "$tmp/old.dump"
if prepare "$checkpoint" > "$tmp/rejected.log" 2>&1; then
    echo 'Stale backup unexpectedly accepted' >&2
    exit 1
fi
grep -q 'Restore preparation failed' "$tmp/rejected.log"
[[ "$(query "$restore_db" "SELECT count(*) FROM learnforge.sessions WHERE account_id='11111111-1111-4111-8111-111111111111' AND revoked_at IS NULL")" == 1 ]]
sudo -u postgres pg_dump -Fc "$source_db" > "$tmp/current.dump"
sudo -u postgres pg_restore --exit-on-error --clean --if-exists -d "$restore_db" < "$tmp/current.dump"
old_epoch="$(query "$restore_db" "SELECT epoch FROM learnforge.sync_epochs WHERE household_id='22222222-2222-4222-8222-222222222222'")"
for invalid in '' 'not-a-checkpoint' "$checkpoint"$'\n\n'; do
    if prepare "$invalid" > "$tmp/invalid.log" 2>&1; then
        echo 'Invalid checkpoint unexpectedly accepted' >&2
        exit 1
    fi
    grep -q 'Invalid restore checkpoint' "$tmp/invalid.log"
done
prepare "$checkpoint"
[[ "$(query "$restore_db" "SELECT count(*) FROM learnforge.sessions WHERE account_id='11111111-1111-4111-8111-111111111111' AND revoked_at IS NULL")" == 0 ]]
[[ "$(query "$restore_db" "SELECT count(*) FROM learnforge.memberships WHERE household_id='22222222-2222-4222-8222-222222222222' AND revoked_at IS NOT NULL")" == 1 ]]
[[ "$(query "$restore_db" "SELECT epoch FROM learnforge.sync_epochs WHERE household_id='22222222-2222-4222-8222-222222222222'")" != "$old_epoch" ]]
echo 'PostgreSQL dump/restore drill passed'
