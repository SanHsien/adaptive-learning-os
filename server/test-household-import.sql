-- Synthetic owner-only import, RLS and transaction rollback regression.
\set ON_ERROR_STOP on
BEGIN;
INSERT INTO learnforge.accounts VALUES
 ('10000000-0000-0000-0000-000000000031','synthetic','import-owner'),
 ('10000000-0000-0000-0000-000000000032','synthetic','import-guardian'),
 ('10000000-0000-0000-0000-000000000033','synthetic','import-other');
INSERT INTO learnforge.sessions(token_digest,account_id,expires_at) VALUES
 (decode(repeat('31',32),'hex'),'10000000-0000-0000-0000-000000000031',now()+interval '1 hour'),
 (decode(repeat('32',32),'hex'),'10000000-0000-0000-0000-000000000032',now()+interval '1 hour'),
 (decode(repeat('33',32),'hex'),'10000000-0000-0000-0000-000000000033',now()+interval '1 hour');
SET LOCAL ROLE learnforge_app;
DO $$
DECLARE
    home uuid;
    other_home uuid;
    first_learner uuid := '20000000-0000-0000-0000-000000000031';
    empty_learner uuid := '20000000-0000-0000-0000-000000000032';
    rollback_learner uuid := '20000000-0000-0000-0000-000000000033';
    subject uuid := '30000000-0000-0000-0000-000000000031';
    guardian uuid := '10000000-0000-0000-0000-000000000032';
    groups jsonb;
    scope jsonb;
    result jsonb;
    invitation uuid;
BEGIN
    PERFORM set_config('learnforge.session_digest',repeat('31',32),true);
    home := learnforge.create_household();
    scope := jsonb_build_object('subject',jsonb_build_object('id',subject,'learnerId',first_learner,'name','Math'),
        'versions','[]'::jsonb,'attempts','[]'::jsonb);
    groups := jsonb_build_array(
        jsonb_build_object('learner',jsonb_build_object('id',first_learner,'name','Same'),'scopes',jsonb_build_array(scope)),
        jsonb_build_object('learner',jsonb_build_object('id',empty_learner,'name','Same'),'scopes','[]'::jsonb));
    result := learnforge.import_household(home,groups);
    IF result IS DISTINCT FROM jsonb_build_object('status','created','groups',jsonb_build_array(
        jsonb_build_object('learnerId',first_learner,'subjectIds',jsonb_build_array(subject)),
        jsonb_build_object('learnerId',empty_learner,'subjectIds','[]'::jsonb)))
    THEN RAISE EXCEPTION 'Import mapping mismatch'; END IF;
    IF (SELECT count(*) FROM learnforge.learners WHERE id IN (first_learner,empty_learner) AND name='Same') <> 2
        OR (SELECT payload FROM learnforge.learning_scopes WHERE subject_id=subject) IS DISTINCT FROM scope
    THEN RAISE EXCEPTION 'Import persistence mismatch'; END IF;
    BEGIN
        PERFORM learnforge.import_household(home,jsonb_build_array(
            jsonb_build_object('learner',jsonb_build_object('id',rollback_learner,'name','Rollback'),'scopes','[]'::jsonb),
            groups->0));
        RAISE EXCEPTION 'Duplicate import succeeded';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    IF EXISTS (SELECT 1 FROM learnforge.learners WHERE id=rollback_learner)
    THEN RAISE EXCEPTION 'Partial import survived rollback'; END IF;
    invitation := learnforge.invite_member(home,guardian,'guardian',empty_learner);
    PERFORM set_config('learnforge.session_digest',repeat('32',32),true);
    IF learnforge.accept_invitation(invitation) IS DISTINCT FROM 'created'
    THEN RAISE EXCEPTION 'Guardian acceptance failed'; END IF;
    IF EXISTS (SELECT 1 FROM learnforge.learning_scopes WHERE subject_id=subject)
        OR learnforge.import_household(home,groups)->>'status' IS DISTINCT FROM 'forbidden'
    THEN RAISE EXCEPTION 'Unassigned guardian access'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('31',32),true);
    IF learnforge.set_guardian_assignment(home,guardian,first_learner,true) IS DISTINCT FROM 'created'
    THEN RAISE EXCEPTION 'Assignment failed'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('32',32),true);
    IF (SELECT payload FROM learnforge.learning_scopes WHERE subject_id=subject) IS DISTINCT FROM scope
    THEN RAISE EXCEPTION 'Assigned guardian scope unavailable'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('33',32),true);
    other_home := learnforge.create_household();
    IF other_home IS NULL OR EXISTS (SELECT 1 FROM learnforge.learning_scopes WHERE subject_id=subject)
        OR learnforge.import_household(home,groups)->>'status' IS DISTINCT FROM 'forbidden'
    THEN RAISE EXCEPTION 'Cross-household access'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('31',32),true);
    IF learnforge.revoke_membership(home,guardian) IS DISTINCT FROM 'revoked'
    THEN RAISE EXCEPTION 'Revocation failed'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('32',32),true);
    IF EXISTS (SELECT 1 FROM learnforge.learning_scopes WHERE subject_id=subject)
        OR learnforge.import_household(home,groups)->>'status' IS DISTINCT FROM 'unauthenticated'
    THEN RAISE EXCEPTION 'Revoked session access'; END IF;
END
$$;
RESET ROLE;
DO $$
BEGIN
    IF has_table_privilege('learnforge_app','learnforge.learning_scopes','INSERT,UPDATE,DELETE')
    THEN RAISE EXCEPTION 'Direct scope write privilege'; END IF;
END
$$;
ROLLBACK;
