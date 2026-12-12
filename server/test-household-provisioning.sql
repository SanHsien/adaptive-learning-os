-- Synthetic provisioning fixtures; rolled back after permission assertions.
\set ON_ERROR_STOP on
BEGIN;
INSERT INTO learnforge.accounts VALUES
 ('10000000-0000-0000-0000-000000000011','synthetic','provision-owner'),
 ('10000000-0000-0000-0000-000000000012','synthetic','provision-guardian'),
 ('10000000-0000-0000-0000-000000000013','synthetic','provision-other');
INSERT INTO learnforge.sessions(token_digest,account_id,expires_at) VALUES
 (decode(repeat('11',32),'hex'),'10000000-0000-0000-0000-000000000011',now()+interval '1 hour'),
 (decode(repeat('12',32),'hex'),'10000000-0000-0000-0000-000000000012',now()+interval '1 hour'),
 (decode(repeat('13',32),'hex'),'10000000-0000-0000-0000-000000000013',now()+interval '1 hour');
SET LOCAL ROLE learnforge_app;
DO $$
DECLARE
    home uuid;
    learner uuid;
    other_home uuid;
    other_learner uuid;
    second_learner uuid;
    invitation uuid;
    guardian uuid := '10000000-0000-0000-0000-000000000012';
BEGIN
    PERFORM set_config('learnforge.session_digest',repeat('ff',32),true);
    IF learnforge.create_household() IS NOT NULL OR learnforge.read_account() IS NOT NULL
    THEN RAISE EXCEPTION 'Anonymous creation or discovery allowed'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('13',32),true);
    other_home := learnforge.create_household();
    other_learner := learnforge.create_learner(other_home);
    PERFORM set_config('learnforge.session_digest',repeat('11',32),true);
    home := learnforge.create_household();
    learner := learnforge.create_learner(home);
    second_learner := learnforge.create_learner(home);
    IF home IS NULL OR learner IS NULL OR other_home IS NULL OR other_learner IS NULL
    THEN RAISE EXCEPTION 'Provisioning failed'; END IF;
    IF learnforge.create_learner(other_home) IS NOT NULL
       OR learnforge.invite_member(home,guardian,'owner',learner) IS NOT NULL
       OR learnforge.invite_member(home,guardian,'guardian',other_learner) IS NOT NULL
    THEN RAISE EXCEPTION 'Invalid scope or role accepted'; END IF;
    invitation := learnforge.invite_member(home,guardian,'guardian',learner);
    IF invitation IS NULL THEN RAISE EXCEPTION 'Invitation failed'; END IF;
    IF jsonb_array_length(learnforge.read_account()->'invitations') <> 1
    THEN RAISE EXCEPTION 'Owner cannot discover invitation'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('13',32),true);
    IF jsonb_array_length(learnforge.read_account()->'invitations') <> 0
       OR learnforge.cancel_invitation(invitation) IS DISTINCT FROM 'forbidden'
    THEN RAISE EXCEPTION 'Unrelated account can see or cancel invitation'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('12',32),true);
    IF jsonb_array_length(learnforge.read_account()->'invitations') <> 1
       OR jsonb_array_length(learnforge.read_account()->'members') <> 0
    THEN RAISE EXCEPTION 'Recipient discovery scope failed'; END IF;
    IF learnforge.cancel_invitation(invitation) IS DISTINCT FROM 'cancelled'
    THEN RAISE EXCEPTION 'Recipient cancellation failed'; END IF;
    IF learnforge.accept_invitation(invitation) IS DISTINCT FROM 'forbidden'
       OR jsonb_array_length(learnforge.read_account()->'invitations') <> 0
    THEN RAISE EXCEPTION 'Cancelled invitation remains active'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('11',32),true);
    invitation := learnforge.invite_member(home,guardian,'guardian',learner);
    IF invitation IS NULL OR learnforge.cancel_invitation(invitation) IS DISTINCT FROM 'cancelled'
    THEN RAISE EXCEPTION 'Owner cancellation failed'; END IF;
    invitation := learnforge.invite_member(home,guardian,'guardian',learner);
    IF invitation IS NULL THEN RAISE EXCEPTION 'Re-invitation failed'; END IF;
    IF learnforge.invite_member(home,guardian,'guardian',learner) IS NOT NULL
    THEN RAISE EXCEPTION 'Duplicate pending invitation accepted'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('13',32),true);
    IF learnforge.accept_invitation(invitation) IS DISTINCT FROM 'forbidden'
    THEN RAISE EXCEPTION 'Wrong account accepted invitation'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('12',32),true);
    IF EXISTS (SELECT 1 FROM learnforge.learners WHERE id=learner)
    THEN RAISE EXCEPTION 'Invitation granted premature access'; END IF;
    IF learnforge.accept_invitation(invitation) IS DISTINCT FROM 'created'
    THEN RAISE EXCEPTION 'Acceptance failed'; END IF;
    IF NOT EXISTS (SELECT 1 FROM learnforge.learners WHERE id=learner)
    THEN RAISE EXCEPTION 'Acceptance failed'; END IF;
    IF learnforge.create_subject(home,learner) IS NULL
       OR learnforge.create_subject(other_home,other_learner) IS NOT NULL
       OR learnforge.create_subject(home,other_learner) IS NOT NULL
    THEN RAISE EXCEPTION 'Subject write authorization failed'; END IF;
    IF learnforge.accept_invitation(invitation) IS DISTINCT FROM 'forbidden'
       OR learnforge.create_learner(home) IS NOT NULL
       OR EXISTS (SELECT 1 FROM learnforge.learners WHERE id=other_learner)
    THEN RAISE EXCEPTION 'Replay, role or cross-household isolation failed'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('11',32),true);
    IF learnforge.set_guardian_assignment(home,guardian,other_learner,true) IS DISTINCT FROM 'forbidden'
    THEN RAISE EXCEPTION 'Cross-household assignment allowed'; END IF;
    IF learnforge.set_guardian_assignment(home,guardian,second_learner,true) IS DISTINCT FROM 'created'
    THEN RAISE EXCEPTION 'Assignment creation failed'; END IF;
    IF learnforge.set_guardian_assignment(home,guardian,second_learner,true) IS DISTINCT FROM 'forbidden'
    THEN RAISE EXCEPTION 'Duplicate assignment allowed'; END IF;
    IF learnforge.read_account()->'assignments' IS NULL OR
       jsonb_array_length(learnforge.read_account()->'assignments') <> 2 OR
       NOT (learnforge.read_account()->'assignments' @> jsonb_build_array(
           jsonb_build_object('householdId',home,'accountId',guardian,'learnerId',second_learner),
           jsonb_build_object('householdId',home,'accountId',guardian,'learnerId',learner)))
    THEN RAISE EXCEPTION 'Owner assignment discovery failed'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('12',32),true);
    IF NOT EXISTS (SELECT 1 FROM learnforge.learners WHERE id=second_learner)
       OR learnforge.set_guardian_assignment(home,guardian,learner,false) IS DISTINCT FROM 'forbidden'
    THEN RAISE EXCEPTION 'Guardian assignment visibility or owner restriction failed'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('11',32),true);
    IF learnforge.set_guardian_assignment(home,guardian,second_learner,false) IS DISTINCT FROM 'revoked'
    THEN RAISE EXCEPTION 'Assignment removal failed'; END IF;
    IF learnforge.set_guardian_assignment(home,guardian,second_learner,false) IS DISTINCT FROM 'forbidden'
    THEN RAISE EXCEPTION 'Repeated assignment removal allowed'; END IF;
    IF learnforge.read_account()->'assignments' IS DISTINCT FROM jsonb_build_array(
        jsonb_build_object('householdId',home,'accountId',guardian,'learnerId',learner))
    THEN RAISE EXCEPTION 'Owner assignment discovery after removal failed'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('12',32),true);
    IF learnforge.read_account() IS NOT NULL OR EXISTS (SELECT 1 FROM learnforge.learners WHERE id=second_learner)
    THEN RAISE EXCEPTION 'Assignment removal did not invalidate session'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('11',32),true);
    IF learnforge.revoke_membership(home,guardian) IS DISTINCT FROM 'revoked'
    THEN RAISE EXCEPTION 'Revocation failed'; END IF;
    PERFORM set_config('learnforge.session_digest',repeat('12',32),true);
    IF learnforge.create_subject(home,learner) IS NOT NULL
    THEN RAISE EXCEPTION 'Revoked session allowed subject creation'; END IF;
END
$$;
RESET ROLE;
DO $$
BEGIN
    IF (SELECT count(*) FROM learnforge.membership_audit WHERE operation='enroll_member') <> 1
       OR has_table_privilege('learnforge_app','learnforge.membership_invitations','SELECT,INSERT,UPDATE,DELETE')
       OR has_table_privilege('learnforge_app','learnforge.subjects','INSERT,UPDATE,DELETE')
       OR has_function_privilege('learnforge_app','learnforge.lock_current_account(uuid)','EXECUTE')
    THEN RAISE EXCEPTION 'Audit or privilege boundary failed'; END IF;
END
$$;
ROLLBACK;
