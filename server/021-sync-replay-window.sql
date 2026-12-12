-- A server-issued epoch binds every synchronization operation to a finite replay window.
BEGIN;
CREATE TABLE learnforge.sync_epochs (
    household_id uuid NOT NULL REFERENCES learnforge.households(id),
    epoch uuid NOT NULL DEFAULT gen_random_uuid(),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '90 days'),
    PRIMARY KEY (household_id)
);
ALTER TABLE learnforge.sync_epochs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON learnforge.sync_epochs FROM PUBLIC, learnforge_app, learnforge_identity_backend;

-- The household lock serializes rotation, ledger expiry, writes, and deletion.
CREATE FUNCTION learnforge.current_sync_epoch(target_household uuid)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE current_epoch uuid; expiry timestamptz;
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT epoch,expires_at INTO current_epoch,expiry FROM learnforge.sync_epochs
    WHERE household_id=target_household;
    IF NOT FOUND OR expiry <= clock_timestamp() THEN
        DELETE FROM learnforge.sync_operations WHERE household_id=target_household;
        INSERT INTO learnforge.sync_epochs(household_id) VALUES(target_household)
        ON CONFLICT (household_id) DO UPDATE SET epoch=gen_random_uuid(),
            expires_at=clock_timestamp()+interval '90 days'
        RETURNING epoch INTO current_epoch;
    END IF;
    RETURN current_epoch;
END;
$$;
REVOKE ALL ON FUNCTION learnforge.current_sync_epoch(uuid) FROM PUBLIC, learnforge_app, learnforge_identity_backend;

-- Only an authorized subject can obtain its current epoch and snapshot.
CREATE FUNCTION learnforge.sync_snapshot(target_household uuid, target_learner uuid, target_subject uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; current_epoch uuid; current_revision bigint; current_payload jsonb;
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL THEN RETURN jsonb_build_object('status','unauthenticated'); END IF;
    IF NOT learnforge.can_access_learner(target_household,target_learner) OR NOT EXISTS (
        SELECT 1 FROM learnforge.subjects WHERE household_id=target_household
            AND learner_id=target_learner AND id=target_subject
    ) THEN RETURN jsonb_build_object('status','not_found'); END IF;
    current_epoch := learnforge.current_sync_epoch(target_household);
    SELECT revision,payload INTO current_revision,current_payload FROM learnforge.learning_scopes
    WHERE household_id=target_household AND learner_id=target_learner AND subject_id=target_subject;
    RETURN jsonb_build_object('status','ok','epoch',current_epoch,'revision',COALESCE(current_revision,0),'payload',current_payload);
END;
$$;
REVOKE ALL ON FUNCTION learnforge.sync_snapshot(uuid,uuid,uuid) FROM PUBLIC, learnforge_app, learnforge_identity_backend;

CREATE FUNCTION learnforge.sync_scope_epoch(target_household uuid, target_learner uuid, target_subject uuid,
    supplied_epoch uuid, op_id uuid, expected_revision bigint, proposed jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; current_epoch uuid;
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL THEN RETURN jsonb_build_object('status','unauthenticated'); END IF;
    IF NOT learnforge.can_access_learner(target_household,target_learner) OR NOT EXISTS (
        SELECT 1 FROM learnforge.subjects WHERE household_id=target_household
            AND learner_id=target_learner AND id=target_subject
    ) THEN RETURN jsonb_build_object('status','not_found'); END IF;
    current_epoch := learnforge.current_sync_epoch(target_household);
    IF supplied_epoch IS DISTINCT FROM current_epoch THEN
        RETURN jsonb_build_object('status','resnapshot_required');
    END IF;
    RETURN learnforge.sync_scope(target_household,target_learner,target_subject,op_id,expected_revision,proposed);
END;
$$;
REVOKE ALL ON FUNCTION learnforge.sync_scope_epoch(uuid,uuid,uuid,uuid,uuid,bigint,jsonb) FROM PUBLIC, learnforge_app, learnforge_identity_backend;
GRANT EXECUTE ON FUNCTION learnforge.sync_snapshot(uuid,uuid,uuid) TO learnforge_app;
GRANT EXECUTE ON FUNCTION learnforge.sync_scope_epoch(uuid,uuid,uuid,uuid,uuid,bigint,jsonb) TO learnforge_app;
COMMIT;
