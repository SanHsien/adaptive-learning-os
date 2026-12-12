-- Synthetic restore checkpoint and post-restore credential invalidation.
\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    home uuid := gen_random_uuid();
    owner_id uuid := gen_random_uuid();
    invitee uuid := gen_random_uuid();
    learner uuid := gen_random_uuid();
    old_epoch uuid;
    checkpoint text;
    changed_checkpoint text;
BEGIN
    INSERT INTO learnforge.accounts VALUES
        (owner_id,'synthetic','restore-owner'), (invitee,'synthetic','restore-invitee');
    INSERT INTO learnforge.households VALUES (home);
    INSERT INTO learnforge.memberships(household_id,account_id,role) VALUES (home,owner_id,'owner');
    INSERT INTO learnforge.learners(household_id,id) VALUES (home,learner);
    INSERT INTO learnforge.sessions(token_digest,account_id,expires_at)
        VALUES (sha256(convert_to(owner_id::text,'UTF8')),owner_id,now()+interval '1 hour');
    INSERT INTO learnforge.membership_invitations(household_id,account_id,invited_by,role,learner_id)
        VALUES (home,invitee,owner_id,'learner',learner);
    INSERT INTO learnforge.sync_epochs(household_id) VALUES (home) RETURNING epoch INTO old_epoch;
    checkpoint := learnforge.restore_security_fingerprint();
    PERFORM set_config('TimeZone','Asia/Taipei',true);
    IF checkpoint IS DISTINCT FROM learnforge.restore_security_fingerprint() THEN
        RAISE EXCEPTION 'Checkpoint changed with timezone';
    END IF;
    UPDATE learnforge.memberships SET revoked_at=now() WHERE household_id=home;
    changed_checkpoint := learnforge.restore_security_fingerprint();
    IF checkpoint = changed_checkpoint THEN RAISE EXCEPTION 'Revocation omitted from checkpoint'; END IF;
    BEGIN
        PERFORM learnforge.prepare_restored_database(checkpoint);
        RAISE EXCEPTION 'Stale checkpoint accepted';
    EXCEPTION WHEN invalid_parameter_value THEN NULL;
    END;
    BEGIN
        PERFORM learnforge.prepare_restored_database(NULL);
        RAISE EXCEPTION 'Missing checkpoint accepted';
    EXCEPTION WHEN invalid_parameter_value THEN NULL;
    END;
    IF EXISTS (SELECT 1 FROM learnforge.sessions WHERE account_id=owner_id AND revoked_at IS NOT NULL)
        OR (SELECT epoch FROM learnforge.sync_epochs WHERE household_id=home) IS DISTINCT FROM old_epoch
        THEN RAISE EXCEPTION 'Rejected restore mutated database'; END IF;
    PERFORM learnforge.prepare_restored_database(changed_checkpoint);
    IF EXISTS (SELECT 1 FROM learnforge.sessions WHERE account_id=owner_id AND revoked_at IS NULL)
        OR EXISTS (SELECT 1 FROM learnforge.membership_invitations WHERE household_id=home AND expires_at>clock_timestamp())
        OR (SELECT epoch FROM learnforge.sync_epochs WHERE household_id=home) IS NOT DISTINCT FROM old_epoch
        THEN RAISE EXCEPTION 'Restore credential cleanup incomplete'; END IF;
    IF has_function_privilege('learnforge_app','learnforge.prepare_restored_database(text)','EXECUTE')
        OR has_function_privilege('learnforge_identity_backend','learnforge.prepare_restored_database(text)','EXECUTE')
        OR has_function_privilege('learnforge_app','learnforge.restore_security_fingerprint()','EXECUTE')
        OR has_function_privilege('learnforge_identity_backend','learnforge.restore_security_fingerprint()','EXECUTE')
        THEN RAISE EXCEPTION 'Restore functions exposed to service roles'; END IF;
END;
$$;
ROLLBACK;
