-- Revision and replay ledger for scoped synchronization.
BEGIN;
ALTER TABLE learnforge.learning_scopes ADD COLUMN revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0);
CREATE TABLE learnforge.sync_operations (
    household_id uuid NOT NULL,
    learner_id uuid NOT NULL,
    subject_id uuid NOT NULL,
    actor_id uuid NOT NULL REFERENCES learnforge.accounts(id),
    operation_id uuid NOT NULL,
    base_revision bigint NOT NULL CHECK (base_revision >= 0),
    request_payload jsonb NOT NULL,
    result jsonb NOT NULL,
    PRIMARY KEY (household_id, learner_id, subject_id, actor_id, operation_id),
    FOREIGN KEY (household_id, learner_id, subject_id)
        REFERENCES learnforge.subjects(household_id, learner_id, id)
);
ALTER TABLE learnforge.sync_operations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON learnforge.sync_operations FROM PUBLIC, learnforge_app;
CREATE FUNCTION learnforge.sync_scope(target_household uuid, target_learner uuid, target_subject uuid,
    op_id uuid, expected_revision bigint, proposed jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; previous learnforge.sync_operations%ROWTYPE;
    current_revision bigint; current_payload jsonb; outcome jsonb;
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL THEN RETURN jsonb_build_object('status','unauthenticated'); END IF;
    IF NOT learnforge.can_access_learner(target_household,target_learner) OR NOT EXISTS (
        SELECT 1 FROM learnforge.subjects WHERE household_id=target_household
            AND learner_id=target_learner AND id=target_subject
    ) THEN RETURN jsonb_build_object('status','not_found'); END IF;
    IF op_id IS NULL OR expected_revision IS NULL OR expected_revision<0
        OR jsonb_typeof(proposed) IS DISTINCT FROM 'object'
        OR octet_length(proposed::text)>33554432
        OR proposed->'subject'->>'id' IS DISTINCT FROM target_subject::text
        OR proposed->'subject'->>'learnerId' IS DISTINCT FROM target_learner::text
        OR jsonb_typeof(proposed->'versions') IS DISTINCT FROM 'array'
        OR jsonb_typeof(proposed->'attempts') IS DISTINCT FROM 'array'
    THEN RETURN jsonb_build_object('status','invalid'); END IF;
    SELECT * INTO previous FROM learnforge.sync_operations
    WHERE household_id=target_household AND learner_id=target_learner
        AND subject_id=target_subject AND actor_id=actor AND operation_id=op_id;
    IF FOUND THEN
        IF previous.base_revision IS DISTINCT FROM expected_revision
            OR previous.request_payload IS DISTINCT FROM proposed
        THEN RETURN jsonb_build_object('status','operation_mismatch'); END IF;
        RETURN previous.result;
    END IF;
    SELECT revision,payload INTO current_revision,current_payload FROM learnforge.learning_scopes
    WHERE household_id=target_household AND learner_id=target_learner AND subject_id=target_subject;
    current_revision := COALESCE(current_revision,0);
    IF current_revision <> expected_revision THEN
        outcome := jsonb_build_object('status','conflict','revision',current_revision,'payload',current_payload);
    ELSE
        INSERT INTO learnforge.learning_scopes(household_id,learner_id,subject_id,payload,revision)
        VALUES(target_household,target_learner,target_subject,proposed,current_revision+1)
        ON CONFLICT (household_id,learner_id,subject_id) DO UPDATE
        SET payload=EXCLUDED.payload,revision=EXCLUDED.revision;
        outcome := jsonb_build_object('status','ok','revision',current_revision+1);
    END IF;
    INSERT INTO learnforge.sync_operations(household_id,learner_id,subject_id,actor_id,operation_id,base_revision,request_payload,result)
    VALUES(target_household,target_learner,target_subject,actor,op_id,expected_revision,proposed,outcome);
    RETURN outcome;
END;
$$;
REVOKE ALL ON FUNCTION learnforge.sync_scope(uuid,uuid,uuid,uuid,bigint,jsonb) FROM PUBLIC;
-- Keep the function private until server-side content validation and HTTP integration are ready.
COMMIT;
