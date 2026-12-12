-- Session-bound invitation discovery and cancellation.
BEGIN;
ALTER TABLE learnforge.membership_invitations ADD COLUMN cancelled_at timestamptz;
ALTER TABLE learnforge.membership_invitations ADD CHECK (accepted_at IS NULL OR cancelled_at IS NULL);
ALTER TABLE learnforge.membership_audit DROP CONSTRAINT membership_audit_check;
ALTER TABLE learnforge.membership_audit ADD CHECK (
    (operation = 'revoke_membership' AND result = 'revoked')
    OR (operation IN ('create_household', 'enroll_member', 'create_learner', 'invite_member') AND result = 'created')
    OR (operation = 'cancel_invitation' AND result = 'cancelled')
);
CREATE OR REPLACE FUNCTION learnforge.invite_member(target_household uuid,target_account uuid,member_role text,target_learner uuid)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; invitation uuid;
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account(target_account);
    IF actor IS NULL OR NOT EXISTS (SELECT 1 FROM learnforge.memberships
        WHERE household_id=target_household AND account_id=actor AND role='owner' AND revoked_at IS NULL)
       OR member_role IS NULL OR member_role NOT IN ('guardian','learner') OR target_account=actor
       OR NOT EXISTS (SELECT 1 FROM learnforge.accounts WHERE id=target_account)
       OR EXISTS (SELECT 1 FROM learnforge.memberships WHERE household_id=target_household AND account_id=target_account)
       OR NOT EXISTS (SELECT 1 FROM learnforge.learners WHERE household_id=target_household AND id=target_learner)
       OR EXISTS (SELECT 1 FROM learnforge.membership_invitations WHERE household_id=target_household
           AND account_id=target_account AND accepted_at IS NULL AND cancelled_at IS NULL AND expires_at > statement_timestamp())
    THEN RETURN NULL; END IF;
    INSERT INTO learnforge.membership_invitations(household_id,account_id,invited_by,role,learner_id)
    VALUES(target_household,target_account,actor,member_role,target_learner) RETURNING id INTO invitation;
    INSERT INTO learnforge.membership_audit(household_id,actor_id,target_id,operation,result)
    VALUES(target_household,actor,target_account,'invite_member','created');
    RETURN invitation;
END;
$$;

CREATE OR REPLACE FUNCTION learnforge.accept_invitation(invitation_id uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; home uuid; invitation learnforge.membership_invitations%ROWTYPE;
BEGIN
    SELECT household_id INTO home FROM learnforge.membership_invitations WHERE id=invitation_id;
    PERFORM 1 FROM learnforge.households WHERE id=home FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL THEN RETURN 'unauthenticated'; END IF;
    SELECT * INTO invitation FROM learnforge.membership_invitations WHERE id=invitation_id AND account_id=actor
        AND accepted_at IS NULL AND cancelled_at IS NULL AND expires_at > statement_timestamp() FOR UPDATE;
    IF NOT FOUND OR NOT EXISTS (SELECT 1 FROM learnforge.memberships WHERE household_id=home
        AND account_id=invitation.invited_by AND role='owner' AND revoked_at IS NULL)
    THEN RETURN 'forbidden'; END IF;
    INSERT INTO learnforge.memberships(household_id,account_id,role)
    VALUES(home,actor,invitation.role) ON CONFLICT (household_id,account_id) DO NOTHING;
    IF NOT FOUND THEN RETURN 'forbidden'; END IF;
    INSERT INTO learnforge.learner_assignments(household_id,account_id,learner_id)
    VALUES(home,actor,invitation.learner_id);
    UPDATE learnforge.membership_invitations SET accepted_at=statement_timestamp() WHERE id=invitation_id;
    INSERT INTO learnforge.membership_audit(household_id,actor_id,target_id,operation,result)
    VALUES(home,actor,actor,'enroll_member','created');
    RETURN 'created';
END;
$$;

CREATE FUNCTION learnforge.cancel_invitation(invitation_id uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; home uuid; target uuid;
BEGIN
    SELECT household_id, account_id INTO home, target
      FROM learnforge.membership_invitations WHERE id=invitation_id;
    PERFORM 1 FROM learnforge.households WHERE id=home FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL THEN RETURN 'unauthenticated'; END IF;
    IF actor IS DISTINCT FROM target AND NOT EXISTS (
        SELECT 1 FROM learnforge.memberships WHERE household_id=home AND account_id=actor
          AND role='owner' AND revoked_at IS NULL
    ) THEN RETURN 'forbidden'; END IF;
    UPDATE learnforge.membership_invitations SET cancelled_at=statement_timestamp()
      WHERE id=invitation_id AND accepted_at IS NULL AND cancelled_at IS NULL
        AND expires_at > statement_timestamp();
    IF NOT FOUND THEN RETURN 'forbidden'; END IF;
    INSERT INTO learnforge.membership_audit(household_id,actor_id,target_id,operation,result)
      VALUES(home,actor,target,'cancel_invitation','cancelled');
    RETURN 'cancelled';
END;
$$;

CREATE FUNCTION learnforge.read_account()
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
REVOKE ALL ON FUNCTION learnforge.cancel_invitation(uuid), learnforge.read_account() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION learnforge.cancel_invitation(uuid), learnforge.read_account() TO learnforge_app;
COMMIT;
