#!/usr/bin/env bash
set -euo pipefail
base="${1:-learnforge_ci}"
suffix="$(sudo -u postgres psql -X -qAt -d "$base" -c "SELECT replace(gen_random_uuid()::text, '-', '')")"
db="lf_purge_$suffix"
sudo -u postgres createdb -T "$base" "$db"
trap 'sudo -u postgres dropdb "$db"' EXIT
query() { sudo -u postgres psql -X -qAt -v ON_ERROR_STOP=1 -d "$db" -c "$1"; }
query "
INSERT INTO learnforge.households(id) SELECT gen_random_uuid() FROM generate_series(1,4);
INSERT INTO learnforge.sync_epochs(household_id,expires_at)
SELECT id, CASE WHEN row_number() OVER (ORDER BY id) <= 3 THEN now()-interval '1 day' ELSE now()+interval '1 day' END
FROM learnforge.households;
"
run_cleanup() {
    sudo -u postgres env PGDATABASE="$db" PGOPTIONS="-c role=learnforge_epoch_maintenance" LEARNFORGE_CLEANUP_BATCH_SIZE=2 LEARNFORGE_CLEANUP_MAX_BATCHES="$1" bash server/purge-expired-epochs.sh
}
[[ "$(run_cleanup 1)" == 'Expired synchronization epochs removed: 2' ]]
[[ "$(query 'SELECT count(*) FROM learnforge.sync_epochs WHERE expires_at <= now()')" == 1 ]]
[[ "$(run_cleanup 3)" == 'Expired synchronization epochs removed: 1' ]]
[[ "$(run_cleanup 3)" == 'Expired synchronization epochs removed: 0' ]]
[[ "$(query 'SELECT count(*) FROM learnforge.sync_epochs WHERE expires_at > now()')" == 1 ]]
echo 'Bounded epoch maintenance passed'
