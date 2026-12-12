-- Synthetic revision, replay, scope isolation and revocation regression.
\set ON_ERROR_STOP on
BEGIN;
INSERT INTO learnforge.accounts VALUES
 ('10000000-0000-0000-0000-000000000041','synthetic','sync-owner'),
 ('10000000-0000-0000-0000-000000000042','synthetic','sync-other');
INSERT INTO learnforge.sessions(token_digest,account_id,expires_at) VALUES
 (decode(repeat('41',32),'hex'),'10000000-0000-0000-0000-000000000041',now()+interval '1 hour'),
 (decode(repeat('42',32),'hex'),'10000000-0000-0000-0000-000000000042',now()+interval '1 hour');
INSERT INTO learnforge.households VALUES ('40000000-0000-0000-0000-000000000041');
INSERT INTO learnforge.memberships(household_id,account_id,role) VALUES
 ('40000000-0000-0000-0000-000000000041','10000000-0000-0000-0000-000000000041','owner');
INSERT INTO learnforge.learners(household_id,id) VALUES
 ('40000000-0000-0000-0000-000000000041','20000000-0000-0000-0000-000000000041');
INSERT INTO learnforge.subjects(household_id,learner_id,id) VALUES
 ('40000000-0000-0000-0000-000000000041','20000000-0000-0000-0000-000000000041','30000000-0000-0000-0000-000000000041');
DO $$
DECLARE
    home uuid := '40000000-0000-0000-0000-000000000041';
    learner uuid := '20000000-0000-0000-0000-000000000041';
    subject uuid := '30000000-0000-0000-0000-000000000041';
    op uuid := gen_random_uuid();
    stale_op uuid := gen_random_uuid();
    original jsonb; changed jsonb; outcome jsonb; conflict jsonb;
    old_epoch uuid; fresh_epoch uuid; future_op uuid := gen_random_uuid(); epoch_op uuid := gen_random_uuid();
BEGIN
    PERFORM set_config('learnforge.session_digest',repeat('41',32),true);
    original := jsonb_build_object('subject',jsonb_build_object('id',subject,'learnerId',learner,'name','Math'),
        'versions',jsonb_build_array(jsonb_build_object('version',1,'content','original')),
        'attempts',jsonb_build_array(jsonb_build_object('id',gen_random_uuid(),'learnerId',learner,'subjectId',subject,'answer','original')));
    IF learnforge.sync_scope(home,learner,subject,gen_random_uuid(),0,
        jsonb_set(original,'{attempts}',(original->'attempts') || (original->'attempts')))->>'status' IS DISTINCT FROM 'invalid' THEN
        RAISE EXCEPTION 'Duplicate attempt identity accepted';
    END IF;
    IF learnforge.sync_scope(home,learner,subject,gen_random_uuid(),0,
        jsonb_set(original,'{versions}',(original->'versions') || (original->'versions')))->>'status' IS DISTINCT FROM 'invalid' THEN
        RAISE EXCEPTION 'Duplicate material version accepted';
    END IF;
    IF learnforge.sync_scope(home,learner,subject,gen_random_uuid(),0,
        jsonb_set(original,'{attempts,0,subjectId}',to_jsonb(gen_random_uuid())))->>'status' IS DISTINCT FROM 'invalid' THEN
        RAISE EXCEPTION 'Foreign attempt scope accepted';
    END IF;
    changed := jsonb_set(original,'{subject,name}','"Revised"');
    outcome := learnforge.sync_scope(home,learner,subject,op,0,original);
    IF outcome IS DISTINCT FROM jsonb_build_object('status','ok','revision',1) THEN
        RAISE EXCEPTION 'Initial revision mismatch: %',outcome;
    END IF;
    IF learnforge.sync_scope(home,learner,subject,op,0,original) IS DISTINCT FROM outcome THEN
        RAISE EXCEPTION 'Replay changed outcome';
    END IF;
    IF learnforge.sync_scope(home,learner,subject,op,0,changed)->>'status' IS DISTINCT FROM 'operation_mismatch' THEN
        RAISE EXCEPTION 'Operation reuse accepted';
    END IF;
    conflict := learnforge.sync_scope(home,learner,subject,stale_op,0,changed);
    IF conflict IS DISTINCT FROM jsonb_build_object('status','conflict','revision',1,'payload',original) THEN
        RAISE EXCEPTION 'Conflict mismatch: %',conflict;
    END IF;
    outcome := learnforge.sync_scope(home,learner,subject,gen_random_uuid(),1,changed);
    IF outcome IS DISTINCT FROM jsonb_build_object('status','ok','revision',2) THEN
        RAISE EXCEPTION 'Update revision mismatch';
    END IF;
    IF learnforge.sync_scope(home,learner,subject,stale_op,0,changed) IS DISTINCT FROM jsonb_build_object('status','conflict','revision',2,'payload',changed) THEN
        RAISE EXCEPTION 'Conflict replay did not return current snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM learnforge.sync_operations WHERE subject_id=subject
        AND (octet_length(request_digest) <> 32 OR result ? 'payload')) THEN
        RAISE EXCEPTION 'Ledger retained excess content';
    END IF;
    IF (SELECT revision FROM learnforge.learning_scopes WHERE subject_id=subject) IS DISTINCT FROM 2::bigint
        OR (SELECT payload FROM learnforge.learning_scopes WHERE subject_id=subject) IS DISTINCT FROM changed THEN
        RAISE EXCEPTION 'Scope persistence mismatch';
    END IF;
    IF learnforge.sync_scope(home,learner,subject,gen_random_uuid(),2,
        jsonb_set(changed,'{attempts}','[]'))->>'status' IS DISTINCT FROM 'immutable_history' THEN
        RAISE EXCEPTION 'Attempt deletion accepted';
    END IF;
    IF learnforge.sync_scope(home,learner,subject,gen_random_uuid(),2,
        jsonb_set(changed,'{versions,0,content}','"tampered"'))->>'status' IS DISTINCT FROM 'immutable_history' THEN
        RAISE EXCEPTION 'Material history rewrite accepted';
    END IF;
    IF (SELECT revision FROM learnforge.learning_scopes WHERE subject_id=subject) IS DISTINCT FROM 2::bigint THEN
        RAISE EXCEPTION 'Rejected mutation advanced revision';
    END IF;
    -- Simulate a legacy import with unrecognized version/source metadata.
    UPDATE learnforge.learning_scopes
    SET payload=jsonb_set(changed,'{versions,0}',(changed->'versions'->0)
        || '{"legacy":true,"source":{"name":"legacy.txt","type":"text","extra":"ignored"}}'::jsonb)
    WHERE subject_id=subject;
    changed := jsonb_set(changed,'{versions,0,source}','{"name":"legacy.txt","type":"text"}');
    IF learnforge.sync_scope(home,learner,subject,gen_random_uuid(),2,
        jsonb_set(changed,'{versions,0,source,name}','"tampered.txt"'))->>'status' IS DISTINCT FROM 'immutable_history' THEN
        RAISE EXCEPTION 'Recognized legacy source mutation accepted';
    END IF;
    IF learnforge.sync_scope(home,learner,subject,gen_random_uuid(),2,changed)
        IS DISTINCT FROM jsonb_build_object('status','ok','revision',3) THEN
        RAISE EXCEPTION 'Canonical legacy material history rejected';
    END IF;
    IF (SELECT payload FROM learnforge.learning_scopes WHERE subject_id=subject) IS DISTINCT FROM changed THEN
        RAISE EXCEPTION 'Canonical legacy material not persisted';
    END IF;
    SET LOCAL ROLE learnforge_app;
    IF current_user <> 'learnforge_app' THEN RAISE EXCEPTION 'Application role not active'; END IF;
    outcome := learnforge.sync_snapshot(home,learner,subject);
    old_epoch := (outcome->>'epoch')::uuid;
    IF old_epoch IS NULL OR outcome IS DISTINCT FROM jsonb_build_object('status','ok','epoch',old_epoch,'revision',3,'payload',changed) THEN
        RAISE EXCEPTION 'Initial epoch snapshot mismatch';
    END IF;
    IF learnforge.sync_scope_epoch(home,learner,subject,old_epoch,future_op,4,changed)->>'status' IS DISTINCT FROM 'conflict' THEN
        RAISE EXCEPTION 'Future-base conflict not recorded';
    END IF;
    outcome := learnforge.sync_scope_epoch(home,learner,subject,old_epoch,epoch_op,3,changed);
    IF outcome IS DISTINCT FROM jsonb_build_object('status','ok','revision',4)
        OR learnforge.sync_scope_epoch(home,learner,subject,old_epoch,epoch_op,3,changed) IS DISTINCT FROM outcome THEN
        RAISE EXCEPTION 'Current epoch write or replay failed';
    END IF;
    RESET ROLE;
    UPDATE learnforge.sync_epochs SET expires_at=clock_timestamp()-interval '1 second' WHERE household_id=home;
    PERFORM set_config('learnforge.session_digest',repeat('42',32),true);
    SET LOCAL ROLE learnforge_app;
    IF learnforge.sync_snapshot(home,learner,subject)->>'status' IS DISTINCT FROM 'not_found'
        OR learnforge.sync_scope_epoch(home,learner,subject,old_epoch,future_op,4,changed)->>'status' IS DISTINCT FROM 'not_found' THEN
        RAISE EXCEPTION 'Unauthorized epoch access';
    END IF;
    RESET ROLE;
    IF (SELECT epoch FROM learnforge.sync_epochs WHERE household_id=home) IS DISTINCT FROM old_epoch THEN
        RAISE EXCEPTION 'Unauthorized access rotated epoch';
    END IF;
    IF learnforge.purge_expired_sync_epochs(1) IS DISTINCT FROM 1 THEN
        RAISE EXCEPTION 'Expected one expired household to be purged';
    END IF;
    IF EXISTS (SELECT 1 FROM learnforge.sync_epochs WHERE household_id=home)
        OR EXISTS (SELECT 1 FROM learnforge.sync_operations WHERE household_id=home)
        OR (SELECT revision FROM learnforge.learning_scopes WHERE subject_id=subject) IS DISTINCT FROM 4::bigint THEN
        RAISE EXCEPTION 'Expired maintenance cleanup failed';
    END IF;
    IF learnforge.purge_expired_sync_epochs(1) <> 0
        OR has_function_privilege('learnforge_app','learnforge.purge_expired_sync_epochs(integer)','EXECUTE')
        OR has_function_privilege('learnforge_identity_backend','learnforge.purge_expired_sync_epochs(integer)','EXECUTE') THEN
        RAISE EXCEPTION 'Unexpected maintenance replay or privilege';
    END IF;
    PERFORM set_config('learnforge.session_digest',repeat('41',32),true);
    SET LOCAL ROLE learnforge_app;
    IF learnforge.sync_scope_epoch(home,learner,subject,old_epoch,future_op,4,changed)
        IS DISTINCT FROM jsonb_build_object('status','resnapshot_required') THEN
        RAISE EXCEPTION 'Expired future-base replay accepted';
    END IF;
    RESET ROLE;
    IF EXISTS (SELECT 1 FROM learnforge.sync_operations WHERE household_id=home)
        OR (SELECT revision FROM learnforge.learning_scopes WHERE subject_id=subject) IS DISTINCT FROM 4::bigint THEN
        RAISE EXCEPTION 'Epoch rotation retained ledger or mutated scope';
    END IF;
    SET LOCAL ROLE learnforge_app;
    outcome := learnforge.sync_snapshot(home,learner,subject);
    fresh_epoch := (outcome->>'epoch')::uuid;
    IF fresh_epoch IS NULL OR fresh_epoch=old_epoch OR outcome IS DISTINCT FROM jsonb_build_object('status','ok','epoch',fresh_epoch,'revision',4,'payload',changed) THEN
        RAISE EXCEPTION 'Rotated snapshot mismatch';
    END IF;
    outcome := learnforge.sync_scope_epoch(home,learner,subject,fresh_epoch,epoch_op,4,changed);
    IF outcome IS DISTINCT FROM jsonb_build_object('status','ok','revision',5)
        OR learnforge.sync_scope_epoch(home,learner,subject,fresh_epoch,epoch_op,4,changed) IS DISTINCT FROM outcome THEN
        RAISE EXCEPTION 'Fresh epoch write or replay failed';
    END IF;
    RESET ROLE;
    IF learnforge.purge_expired_sync_epochs(1) <> 0
        OR (SELECT epoch FROM learnforge.sync_epochs WHERE household_id=home) IS DISTINCT FROM fresh_epoch
        OR NOT EXISTS (SELECT 1 FROM learnforge.sync_operations WHERE household_id=home) THEN
        RAISE EXCEPTION 'Maintenance affected unexpired epoch';
    END IF;
    IF has_table_privilege('learnforge_app','learnforge.sync_epochs','SELECT,INSERT,UPDATE,DELETE')
        OR has_function_privilege('learnforge_app','learnforge.current_sync_epoch(uuid)','EXECUTE')
        OR NOT has_function_privilege('learnforge_app','learnforge.sync_snapshot(uuid,uuid,uuid)','EXECUTE')
        OR NOT has_function_privilege('learnforge_app','learnforge.sync_scope_epoch(uuid,uuid,uuid,uuid,uuid,bigint,jsonb)','EXECUTE') THEN
        RAISE EXCEPTION 'Unexpected epoch privileges';
    END IF;
    PERFORM set_config('learnforge.session_digest',repeat('42',32),true);
    IF learnforge.sync_scope(home,learner,subject,op,0,original)->>'status' IS DISTINCT FROM 'not_found' THEN
        RAISE EXCEPTION 'Unauthorized replay accepted';
    END IF;
    SET LOCAL ROLE learnforge_app;
    IF current_user <> 'learnforge_app' THEN RAISE EXCEPTION 'Application role not active'; END IF;
    IF learnforge.delete_subject(home,learner,subject,5)->>'status' IS DISTINCT FROM 'not_found' THEN
        RAISE EXCEPTION 'Unauthorized deletion accepted';
    END IF;
    PERFORM set_config('learnforge.session_digest',repeat('41',32),true);
    IF learnforge.delete_subject(home,learner,subject,4)
        IS DISTINCT FROM jsonb_build_object('status','conflict','revision',5) THEN
        RAISE EXCEPTION 'Stale deletion accepted';
    END IF;
    IF learnforge.delete_subject(home,learner,subject,5)->>'status' IS DISTINCT FROM 'deleted'
        OR learnforge.delete_subject(home,learner,subject,5)->>'status' IS DISTINCT FROM 'deleted' THEN
        RAISE EXCEPTION 'Deletion or repeat deletion failed';
    END IF;
    RESET ROLE;
    IF EXISTS (SELECT 1 FROM learnforge.learning_scopes WHERE subject_id=subject)
        OR EXISTS (SELECT 1 FROM learnforge.sync_operations WHERE subject_id=subject)
        OR EXISTS (SELECT 1 FROM learnforge.subjects WHERE id=subject)
        OR NOT EXISTS (SELECT 1 FROM learnforge.subject_tombstones WHERE subject_id=subject) THEN
        RAISE EXCEPTION 'Deletion state inconsistent';
    END IF;
    IF learnforge.sync_scope(home,learner,subject,op,0,original)->>'status' IS DISTINCT FROM 'not_found'
        OR learnforge.sync_scope(home,learner,subject,gen_random_uuid(),0,original)->>'status' IS DISTINCT FROM 'not_found' THEN
        RAISE EXCEPTION 'Deleted scope synchronized';
    END IF;
    BEGIN
        INSERT INTO learnforge.subjects(household_id,learner_id,id) VALUES(home,learner,subject);
        RAISE EXCEPTION 'Deleted subject resurrected';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    IF has_table_privilege('learnforge_app','learnforge.subject_tombstones','SELECT,INSERT,UPDATE,DELETE')
        OR NOT has_function_privilege('learnforge_app','learnforge.delete_subject(uuid,uuid,uuid,bigint)','EXECUTE')
        OR has_function_privilege('learnforge_identity_backend','learnforge.delete_subject(uuid,uuid,uuid,bigint)','EXECUTE') THEN
        RAISE EXCEPTION 'Unexpected deletion privileges';
    END IF;
    UPDATE learnforge.sessions SET revoked_at=now() WHERE token_digest=decode(repeat('41',32),'hex');
    PERFORM set_config('learnforge.session_digest',repeat('41',32),true);
    IF learnforge.sync_scope(home,learner,subject,op,0,original)->>'status' IS DISTINCT FROM 'unauthenticated' THEN
        RAISE EXCEPTION 'Revoked replay accepted';
    END IF;
    SET LOCAL ROLE learnforge_app;
    IF current_user <> 'learnforge_app' THEN RAISE EXCEPTION 'Application role not active'; END IF;
    IF learnforge.sync_snapshot(home,learner,subject)->>'status' IS DISTINCT FROM 'unauthenticated'
        OR learnforge.sync_scope_epoch(home,learner,subject,fresh_epoch,epoch_op,5,changed)->>'status' IS DISTINCT FROM 'unauthenticated' THEN
        RAISE EXCEPTION 'Revoked epoch access accepted';
    END IF;
    IF learnforge.delete_subject(home,learner,subject,5)->>'status' IS DISTINCT FROM 'unauthenticated' THEN
        RAISE EXCEPTION 'Revoked deletion accepted';
    END IF;
    RESET ROLE;
    IF has_table_privilege('learnforge_app','learnforge.sync_operations','SELECT,INSERT,UPDATE,DELETE') THEN
        RAISE EXCEPTION 'Direct ledger privilege';
    END IF;
END
$$;
ROLLBACK;
