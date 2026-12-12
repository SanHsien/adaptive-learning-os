-- Owner-managed guardian assignments, serialized with membership changes.
BEGIN;
ALTER TABLE learnforge.membership_audit DROP CONSTRAINT membership_audit_check;
ALTER TABLE learnforge.membership_audit ADD COLUMN learner_id uuid;
ALTER TABLE learnforge.membership_audit ADD FOREIGN KEY (household_id, learner_id)
    REFERENCES learnforge.learners(household_id,id);
ALTER TABLE learnforge.membership_audit ADD CHECK (
    (learner_id IS NULL AND (
      (operation = 'revoke_membership' AND result = 'revoked')
      OR (operation IN ('create_household','enroll_member','create_learner','invite_member') AND result = 'created')
      OR (operation = 'cancel_invitation' AND result = 'cancelled')))
    OR (learner_id IS NOT NULL AND (
      (operation = 'assign_learner' AND result = 'created')
      OR (operation = 'unassign_learner' AND result = 'revoked')))
);

CREATE FUNCTION learnforge.set_guardian_assignment(
    target_household uuid, target_account uuid, target_learner uuid, grant_access boolean)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid;
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account(target_account);
    IF actor IS NULL THEN RETURN 'unauthenticated'; END IF;
    IF grant_access IS NULL OR NOT EXISTS (
        SELECT 1 FROM learnforge.memberships
        WHERE household_id=target_household AND account_id=actor AND role='owner' AND revoked_at IS NULL
    ) OR NOT EXISTS (
        SELECT 1 FROM learnforge.memberships
        WHERE household_id=target_household AND account_id=target_account AND role='guardian' AND revoked_at IS NULL
    ) OR NOT EXISTS (
        SELECT 1 FROM learnforge.learners WHERE household_id=target_household AND id=target_learner
    ) THEN RETURN 'forbidden'; END IF;

    IF grant_access THEN
        INSERT INTO learnforge.learner_assignments(household_id,account_id,learner_id)
        VALUES(target_household,target_account,target_learner) ON CONFLICT DO NOTHING;
        IF NOT FOUND THEN RETURN 'forbidden'; END IF;
        INSERT INTO learnforge.membership_audit(household_id,actor_id,target_id,learner_id,operation,result)
        VALUES(target_household,actor,target_account,target_learner,'assign_learner','created');
        RETURN 'created';
    END IF;

    DELETE FROM learnforge.learner_assignments
    WHERE household_id=target_household AND account_id=target_account AND learner_id=target_learner;
    IF NOT FOUND THEN RETURN 'forbidden'; END IF;
    UPDATE learnforge.sessions SET revoked_at=statement_timestamp()
    WHERE account_id=target_account AND revoked_at IS NULL;
    INSERT INTO learnforge.membership_audit(household_id,actor_id,target_id,learner_id,operation,result)
    VALUES(target_household,actor,target_account,target_learner,'unassign_learner','revoked');
    RETURN 'revoked';
END;
$$;
REVOKE ALL ON FUNCTION learnforge.set_guardian_assignment(uuid,uuid,uuid,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION learnforge.set_guardian_assignment(uuid,uuid,uuid,boolean) TO learnforge_app;
CREATE OR REPLACE FUNCTION learnforge.read_account()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT jsonb_build_object(
      'accountId', s.account_id,
      'households', COALESCE((
        SELECT jsonb_agg(jsonb_build_object('id',m.household_id,'role',m.role) ORDER BY m.household_id)
        FROM learnforge.memberships m WHERE m.account_id=s.account_id AND m.revoked_at IS NULL
      ),'[]'::jsonb),
      'members', COALESCE((
        SELECT jsonb_agg(jsonb_build_object('householdId',m.household_id,'accountId',m.account_id,'role',m.role)
          ORDER BY m.household_id,m.account_id)
        FROM learnforge.memberships m
        WHERE m.revoked_at IS NULL AND EXISTS (
          SELECT 1 FROM learnforge.memberships own WHERE own.household_id=m.household_id
            AND own.account_id=s.account_id AND own.role='owner' AND own.revoked_at IS NULL)
      ),'[]'::jsonb),
      'assignments', COALESCE((
        SELECT jsonb_agg(jsonb_build_object('householdId',a.household_id,'accountId',a.account_id,
          'learnerId',a.learner_id) ORDER BY a.household_id,a.account_id,a.learner_id)
        FROM learnforge.learner_assignments a
        JOIN learnforge.memberships m ON m.household_id=a.household_id AND m.account_id=a.account_id
        WHERE m.revoked_at IS NULL AND (a.account_id=s.account_id OR EXISTS (
          SELECT 1 FROM learnforge.memberships own WHERE own.household_id=a.household_id
            AND own.account_id=s.account_id AND own.role='owner' AND own.revoked_at IS NULL))
      ),'[]'::jsonb),
      'invitations', COALESCE((
        SELECT jsonb_agg(jsonb_build_object('id',i.id,'householdId',i.household_id,
          'accountId',i.account_id,'role',i.role,'learnerId',i.learner_id,'expiresAt',i.expires_at)
          ORDER BY i.id)
        FROM learnforge.membership_invitations i
        WHERE i.accepted_at IS NULL AND i.cancelled_at IS NULL AND i.expires_at > statement_timestamp()
          AND (i.account_id=s.account_id OR EXISTS (
            SELECT 1 FROM learnforge.memberships m WHERE m.household_id=i.household_id
              AND m.account_id=s.account_id AND m.role='owner' AND m.revoked_at IS NULL))
      ),'[]'::jsonb)
    )
    FROM learnforge.sessions s
    WHERE encode(s.token_digest,'hex')=current_setting('learnforge.session_digest',true)
      AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp()
$$;
COMMIT;
