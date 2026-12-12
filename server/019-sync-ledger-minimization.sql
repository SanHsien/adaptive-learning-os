-- Minimize retained synchronization data; conflict retries read the current authorized snapshot.
BEGIN;
ALTER TABLE learnforge.sync_operations ADD COLUMN request_digest bytea;
UPDATE learnforge.sync_operations SET request_digest=sha256(convert_to(request_payload::text,'UTF8')), result=result - 'payload';
ALTER TABLE learnforge.sync_operations ALTER COLUMN request_digest SET NOT NULL;
ALTER TABLE learnforge.sync_operations ADD CHECK (octet_length(request_digest)=32);
ALTER TABLE learnforge.sync_operations DROP COLUMN request_payload;
ALTER TABLE learnforge.sync_operations ADD CHECK (NOT (result ? 'payload'));
CREATE OR REPLACE FUNCTION learnforge.sync_scope(target_household uuid, target_learner uuid, target_subject uuid,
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
    IF EXISTS (SELECT 1 FROM jsonb_array_elements(proposed->'attempts') AS a(entry)
        WHERE jsonb_typeof(a.entry) IS DISTINCT FROM 'object'
           OR COALESCE(a.entry->>'id','') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
           OR a.entry->>'learnerId' IS DISTINCT FROM target_learner::text
           OR a.entry->>'subjectId' IS DISTINCT FROM target_subject::text)
        OR EXISTS (SELECT 1 FROM jsonb_array_elements(proposed->'attempts') AS a(entry)
            GROUP BY a.entry->>'id' HAVING count(*) > 1)
        OR EXISTS (SELECT 1 FROM jsonb_array_elements(proposed->'versions') AS v(entry)
            WHERE jsonb_typeof(v.entry) IS DISTINCT FROM 'object'
               OR jsonb_typeof(v.entry->'version') IS DISTINCT FROM 'number'
               OR COALESCE(v.entry->>'version','') !~ '^[1-9][0-9]{0,6}$'
               OR CASE WHEN COALESCE(v.entry->>'version','') ~ '^[1-9][0-9]{0,6}$'
                       THEN (v.entry->>'version')::integer > 1000000 ELSE true END)
        OR EXISTS (SELECT 1 FROM jsonb_array_elements(proposed->'versions') AS v(entry)
            GROUP BY v.entry->>'version' HAVING count(*) > 1)
    THEN RETURN jsonb_build_object('status','invalid'); END IF;
    SELECT * INTO previous FROM learnforge.sync_operations
    WHERE household_id=target_household AND learner_id=target_learner
        AND subject_id=target_subject AND actor_id=actor AND operation_id=op_id;
    IF FOUND THEN
        IF previous.base_revision IS DISTINCT FROM expected_revision
            OR previous.request_digest IS DISTINCT FROM sha256(convert_to(proposed::text,'UTF8'))
        THEN RETURN jsonb_build_object('status','operation_mismatch'); END IF;
        IF previous.result->>'status' = 'conflict' THEN
            SELECT revision,payload INTO current_revision,current_payload FROM learnforge.learning_scopes
            WHERE household_id=target_household AND learner_id=target_learner AND subject_id=target_subject;
            RETURN jsonb_build_object('status','conflict','revision',COALESCE(current_revision,0),'payload',current_payload);
        END IF;
        RETURN previous.result;
    END IF;
    SELECT revision,payload INTO current_revision,current_payload FROM learnforge.learning_scopes
    WHERE household_id=target_household AND learner_id=target_learner AND subject_id=target_subject;
    current_revision := COALESCE(current_revision,0);
    IF current_revision <> expected_revision THEN
        outcome := jsonb_build_object('status','conflict','revision',current_revision,'payload',current_payload);
    ELSIF current_payload IS NOT NULL AND (
        EXISTS (SELECT 1 FROM jsonb_array_elements(current_payload->'attempts') AS old(entry)
            WHERE NOT EXISTS (SELECT 1 FROM jsonb_array_elements(proposed->'attempts') AS incoming(entry)
                WHERE incoming.entry = old.entry))
        OR EXISTS (SELECT 1 FROM jsonb_array_elements(current_payload->'versions') AS old(entry)
            WHERE NOT EXISTS (SELECT 1 FROM jsonb_array_elements(proposed->'versions') AS incoming(entry)
                WHERE learnforge.canonical_sync_version(incoming.entry) = learnforge.canonical_sync_version(old.entry)))
    ) THEN
        outcome := jsonb_build_object('status','immutable_history','revision',current_revision);
    ELSE
        INSERT INTO learnforge.learning_scopes(household_id,learner_id,subject_id,payload,revision)
        VALUES(target_household,target_learner,target_subject,proposed,current_revision+1)
        ON CONFLICT (household_id,learner_id,subject_id) DO UPDATE
        SET payload=EXCLUDED.payload,revision=EXCLUDED.revision;
        outcome := jsonb_build_object('status','ok','revision',current_revision+1);
    END IF;
    INSERT INTO learnforge.sync_operations(household_id,learner_id,subject_id,actor_id,operation_id,base_revision,request_digest,result)
    VALUES(target_household,target_learner,target_subject,actor,op_id,expected_revision,sha256(convert_to(proposed::text,'UTF8')),outcome - 'payload');
    RETURN outcome;
END;
$$;
REVOKE ALL ON FUNCTION learnforge.sync_scope(uuid,uuid,uuid,uuid,bigint,jsonb) FROM PUBLIC;
COMMIT;
