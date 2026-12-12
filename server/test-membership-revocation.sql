-- Synthetic membership revocation fixtures; no persistent data.
\set ON_ERROR_STOP on
BEGIN;
INSERT INTO learnforge.accounts VALUES
 ('10000000-0000-0000-0000-000000000001','synthetic','owner'),
 ('10000000-0000-0000-0000-000000000002','synthetic','guardian'),
 ('10000000-0000-0000-0000-000000000003','synthetic','other');
INSERT INTO learnforge.households VALUES
 ('20000000-0000-0000-0000-000000000001'),
 ('20000000-0000-0000-0000-000000000002');
INSERT INTO learnforge.memberships (household_id, account_id, role) VALUES
 ('20000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000001','owner'),
 ('20000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000002','guardian'),
 ('20000000-0000-0000-0000-000000000002','10000000-0000-0000-0000-000000000003','owner');
INSERT INTO learnforge.learners VALUES
 ('20000000-0000-0000-0000-000000000001','30000000-0000-0000-0000-000000000001');
INSERT INTO learnforge.learner_assignments VALUES
 ('20000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000002','30000000-0000-0000-0000-000000000001');
INSERT INTO learnforge.sessions (token_digest, account_id, expires_at) VALUES
 (decode(repeat('01',32),'hex'),'10000000-0000-0000-0000-000000000001',now()+interval '1 hour'),
 (decode(repeat('02',32),'hex'),'10000000-0000-0000-0000-000000000002',now()+interval '1 hour'),
 (decode(repeat('03',32),'hex'),'10000000-0000-0000-0000-000000000002',now()+interval '1 hour'),
 (decode(repeat('04',32),'hex'),'10000000-0000-0000-0000-000000000003',now()+interval '1 hour');
SET LOCAL ROLE learnforge_app;
DO $$
DECLARE
    home uuid := '20000000-0000-0000-0000-000000000001';
    other_home uuid := '20000000-0000-0000-0000-000000000002';
    owner_id uuid := '10000000-0000-0000-0000-000000000001';
    guardian_id uuid := '10000000-0000-0000-0000-000000000002';
    other_id uuid := '10000000-0000-0000-0000-000000000003';
BEGIN
    PERFORM set_config('learnforge.session_digest', repeat('ff',32), true);
    IF learnforge.revoke_membership(home,guardian_id) <> 'unauthenticated' THEN RAISE EXCEPTION 'Anonymous revoke allowed'; END IF;
    PERFORM set_config('learnforge.session_digest', repeat('02',32), true);
    IF learnforge.revoke_membership(home,owner_id) <> 'forbidden' THEN RAISE EXCEPTION 'Guardian revoke allowed'; END IF;
    PERFORM set_config('learnforge.session_digest', repeat('01',32), true);
    IF learnforge.revoke_membership(other_home,other_id) <> 'forbidden'
       OR learnforge.revoke_membership(home,owner_id) <> 'forbidden'
       OR learnforge.revoke_membership(home,other_id) <> 'forbidden' THEN RAISE EXCEPTION 'Invalid revoke allowed'; END IF;
    IF learnforge.revoke_membership(home,guardian_id) <> 'revoked' THEN RAISE EXCEPTION 'Owner revoke failed'; END IF;
    IF learnforge.revoke_membership(home,guardian_id) <> 'forbidden' THEN RAISE EXCEPTION 'Duplicate revoke allowed'; END IF;
    IF NOT learnforge.is_session_active() THEN RAISE EXCEPTION 'Owner session revoked'; END IF;
    PERFORM set_config('learnforge.session_digest', repeat('02',32), true);
    IF learnforge.is_session_active() OR EXISTS (SELECT 1 FROM learnforge.learners) THEN RAISE EXCEPTION 'Revoked session retains access'; END IF;
    PERFORM set_config('learnforge.session_digest', repeat('03',32), true);
    IF learnforge.is_session_active() THEN RAISE EXCEPTION 'Second session remains active'; END IF;
    PERFORM set_config('learnforge.session_digest', repeat('04',32), true);
    IF NOT learnforge.is_session_active() THEN RAISE EXCEPTION 'Unrelated session revoked'; END IF;
END
$$;
RESET ROLE;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM learnforge.memberships WHERE account_id='10000000-0000-0000-0000-000000000002' AND revoked_at IS NOT NULL)
       OR EXISTS (SELECT 1 FROM learnforge.learner_assignments WHERE account_id='10000000-0000-0000-0000-000000000002') THEN RAISE EXCEPTION 'Membership cleanup failed'; END IF;
    IF (SELECT count(*) FROM learnforge.membership_audit) <> 1
       OR NOT EXISTS (SELECT 1 FROM learnforge.membership_audit WHERE household_id='20000000-0000-0000-0000-000000000001' AND actor_id='10000000-0000-0000-0000-000000000001' AND target_id='10000000-0000-0000-0000-000000000002' AND operation='revoke_membership' AND result='revoked') THEN RAISE EXCEPTION 'Audit incorrect'; END IF;
    IF has_table_privilege('learnforge_app','learnforge.membership_audit','SELECT,INSERT,UPDATE,DELETE')
       OR has_table_privilege('learnforge_identity_backend','learnforge.membership_audit','SELECT,INSERT,UPDATE,DELETE')
       OR has_function_privilege('learnforge_identity_backend','learnforge.revoke_membership(uuid,uuid)','EXECUTE') THEN RAISE EXCEPTION 'Unexpected revocation privileges'; END IF;
END
$$;
ROLLBACK;
