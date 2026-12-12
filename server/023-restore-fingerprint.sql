-- Compare restored authorization and synchronization state against an independent checkpoint.
BEGIN;
CREATE FUNCTION learnforge.restore_security_fingerprint()
RETURNS text LANGUAGE sql STABLE SET search_path = pg_catalog SET TimeZone = 'UTC' AS $$
    SELECT encode(sha256(convert_to(jsonb_build_array(
        COALESCE((SELECT jsonb_agg(to_jsonb(a) ORDER BY id) FROM learnforge.accounts a),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(m) ORDER BY household_id,account_id) FROM learnforge.memberships m),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(a) ORDER BY household_id,account_id,learner_id) FROM learnforge.learner_assignments a),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(i) ORDER BY id) FROM learnforge.membership_invitations i),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY household_id,learner_id,subject_id) FROM learnforge.subject_tombstones t),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(jsonb_build_array(household_id,learner_id,id) ORDER BY household_id,learner_id,id) FROM learnforge.subjects),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY household_id,learner_id,subject_id) FROM learnforge.learning_scopes s),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(h) ORDER BY id) FROM learnforge.households h),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(l) ORDER BY household_id,id) FROM learnforge.learners l),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(e) ORDER BY household_id) FROM learnforge.sync_epochs e),'[]'::jsonb),
        COALESCE((SELECT jsonb_agg(to_jsonb(o) ORDER BY household_id,learner_id,subject_id,actor_id,operation_id) FROM learnforge.sync_operations o),'[]'::jsonb)
    )::text,'UTF8')),'hex');
$$;
REVOKE ALL ON FUNCTION learnforge.restore_security_fingerprint() FROM PUBLIC, learnforge_app, learnforge_identity_backend;
-- Run only against an isolated restore with a current external checkpoint.
CREATE FUNCTION learnforge.prepare_restored_database(expected_fingerprint text)
RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    LOCK TABLE learnforge.accounts, learnforge.households, learnforge.memberships,
        learnforge.learners, learnforge.learner_assignments, learnforge.subjects,
        learnforge.sessions, learnforge.membership_invitations, learnforge.subject_tombstones,
        learnforge.learning_scopes, learnforge.sync_epochs, learnforge.sync_operations
        IN ACCESS EXCLUSIVE MODE;
    IF expected_fingerprint IS NULL OR expected_fingerprint !~ '^[0-9a-f]{64}$'
        OR learnforge.restore_security_fingerprint() IS DISTINCT FROM expected_fingerprint THEN
        RAISE EXCEPTION 'restore security checkpoint mismatch' USING ERRCODE = '22023';
    END IF;
    UPDATE learnforge.sessions SET revoked_at=clock_timestamp() WHERE revoked_at IS NULL;
    UPDATE learnforge.membership_invitations SET expires_at=LEAST(expires_at,clock_timestamp())
        WHERE accepted_at IS NULL;
    DELETE FROM learnforge.sync_operations;
    UPDATE learnforge.sync_epochs SET epoch=gen_random_uuid(),
        expires_at=clock_timestamp()+interval '90 days';
END;
$$;
REVOKE ALL ON FUNCTION learnforge.prepare_restored_database(text) FROM PUBLIC, learnforge_app, learnforge_identity_backend;
COMMIT;
