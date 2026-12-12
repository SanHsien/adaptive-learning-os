-- Run as migration owner in a disposable database after 001 and 002.
-- All fixtures, roles and grants roll back even on successful execution.
\set ON_ERROR_STOP on
BEGIN;
CREATE ROLE learnforge_test_reader NOLOGIN NOSUPERUSER NOBYPASSRLS;
GRANT USAGE ON SCHEMA learnforge TO learnforge_test_reader;
GRANT SELECT ON learnforge.learners, learnforge.subjects TO learnforge_test_reader;
GRANT EXECUTE ON FUNCTION learnforge.can_access_learner(uuid, uuid) TO learnforge_test_reader;

INSERT INTO learnforge.accounts VALUES
 ('10000000-0000-0000-0000-000000000001', 'synthetic', 'owner'),
 ('10000000-0000-0000-0000-000000000002', 'synthetic', 'guardian'),
 ('10000000-0000-0000-0000-000000000003', 'synthetic', 'learner');
INSERT INTO learnforge.households VALUES
 ('20000000-0000-0000-0000-000000000001'),
 ('20000000-0000-0000-0000-000000000002');
INSERT INTO learnforge.memberships (household_id, account_id, role) VALUES
 ('20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', 'owner'),
 ('20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000002', 'guardian'),
 ('20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000003', 'learner');
INSERT INTO learnforge.learners VALUES
 ('20000000-0000-0000-0000-000000000001', '30000000-0000-0000-0000-000000000001'),
 ('20000000-0000-0000-0000-000000000001', '30000000-0000-0000-0000-000000000002'),
 ('20000000-0000-0000-0000-000000000002', '30000000-0000-0000-0000-000000000003');
INSERT INTO learnforge.learner_assignments VALUES
 ('20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000002', '30000000-0000-0000-0000-000000000001'),
 ('20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000003', '30000000-0000-0000-0000-000000000002');
INSERT INTO learnforge.subjects
 SELECT household_id, id, id FROM learnforge.learners;
INSERT INTO learnforge.sessions (token_digest, account_id, expires_at, revoked_at) VALUES
 (decode(repeat('01',32),'hex'), '10000000-0000-0000-0000-000000000001', now() + interval '1 hour', NULL),
 (decode(repeat('02',32),'hex'), '10000000-0000-0000-0000-000000000002', now() + interval '1 hour', NULL),
 (decode(repeat('03',32),'hex'), '10000000-0000-0000-0000-000000000003', now() + interval '1 hour', NULL),
 (decode(repeat('04',32),'hex'), '10000000-0000-0000-0000-000000000001', now() - interval '1 hour', NULL),
 (decode(repeat('05',32),'hex'), '10000000-0000-0000-0000-000000000001', now() + interval '1 hour', now());

DO $$
BEGIN
    BEGIN
        INSERT INTO learnforge.learner_assignments VALUES
          ('20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000002', '30000000-0000-0000-0000-000000000003');
        RAISE EXCEPTION 'Cross-household assignment allowed';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
END
$$;
SET LOCAL ROLE learnforge_app;
DO $$
BEGIN
    IF learnforge.is_session_active() OR (SELECT count(*) FROM learnforge.subjects) <> 0 OR EXISTS (SELECT 1 FROM learnforge.learners) THEN
        RAISE EXCEPTION 'Anonymous read allowed';
    END IF;
    PERFORM set_config('learnforge.session_digest', repeat('01',32), true);
    IF NOT learnforge.is_session_active() OR (SELECT count(*) FROM learnforge.subjects) <> 2 OR (SELECT count(*) FROM learnforge.learners) <> 2 OR
       EXISTS (SELECT 1 FROM learnforge.subjects WHERE household_id = '20000000-0000-0000-0000-000000000002') THEN
        RAISE EXCEPTION 'Owner scope incorrect';
    END IF;
    PERFORM set_config('learnforge.session_digest', repeat('02',32), true);
    IF (SELECT count(*) FROM learnforge.subjects) <> 1 OR (SELECT count(*) FROM learnforge.learners) <> 1 OR
       NOT EXISTS (SELECT 1 FROM learnforge.subjects WHERE learner_id = '30000000-0000-0000-0000-000000000001') THEN
        RAISE EXCEPTION 'Guardian assignment scope incorrect';
    END IF;
    PERFORM set_config('learnforge.session_digest', repeat('03',32), true);
    IF (SELECT count(*) FROM learnforge.subjects) <> 1 OR (SELECT count(*) FROM learnforge.learners) <> 1 OR
       NOT EXISTS (SELECT 1 FROM learnforge.subjects WHERE learner_id = '30000000-0000-0000-0000-000000000002') THEN
        RAISE EXCEPTION 'Learner assignment scope incorrect';
    END IF;
    PERFORM set_config('learnforge.session_digest', repeat('04',32), true);
    IF learnforge.is_session_active() OR EXISTS (SELECT 1 FROM learnforge.subjects) THEN RAISE EXCEPTION 'Expired session allowed'; END IF;
    PERFORM set_config('learnforge.session_digest', repeat('05',32), true);
    IF learnforge.is_session_active() OR EXISTS (SELECT 1 FROM learnforge.subjects) THEN RAISE EXCEPTION 'Revoked session allowed'; END IF;
    PERFORM set_config('learnforge.session_digest', repeat('ff',32), true);
    IF learnforge.is_session_active() OR EXISTS (SELECT 1 FROM learnforge.subjects) THEN RAISE EXCEPTION 'Unknown session allowed'; END IF;
    PERFORM set_config('learnforge.session_digest', repeat('01',32), true);
    BEGIN
        DELETE FROM learnforge.subjects;
        RAISE EXCEPTION 'Direct write allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        SELECT 1 FROM learnforge.sessions LIMIT 1;
        RAISE EXCEPTION 'Session table read allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END
$$;
RESET ROLE;
UPDATE learnforge.memberships SET revoked_at = now()
 WHERE account_id = '10000000-0000-0000-0000-000000000002';
SET LOCAL ROLE learnforge_app;
DO $$
BEGIN
    PERFORM set_config('learnforge.session_digest', repeat('02',32), true);
    IF EXISTS (SELECT 1 FROM learnforge.learners) THEN RAISE EXCEPTION 'Revoked membership allowed'; END IF;
END
$$;
RESET ROLE;
ROLLBACK;
