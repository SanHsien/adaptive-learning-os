-- Session-bound household provisioning and owner-controlled enrollment.
BEGIN;
ALTER TABLE learnforge.membership_audit DROP CONSTRAINT membership_audit_operation_check;
ALTER TABLE learnforge.membership_audit DROP CONSTRAINT membership_audit_result_check;
ALTER TABLE learnforge.membership_audit ADD CHECK (
    (operation = 'revoke_membership' AND result = 'revoked')
    OR (operation IN ('create_household', 'enroll_member', 'create_learner', 'invite_member') AND result = 'created')
);

CREATE FUNCTION learnforge.create_household()
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $$
DECLARE
    actor uuid;
    home uuid := gen_random_uuid();
BEGIN
    SELECT s.account_id INTO actor FROM learnforge.sessions s
    WHERE encode(s.token_digest,'hex') = current_setting('learnforge.session_digest',true)
      AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp();
    IF actor IS NULL THEN RETURN NULL; END IF;
    -- Match session rotation: lock the account before locking its session.
    PERFORM 1 FROM learnforge.accounts WHERE id = actor FOR UPDATE;
    PERFORM 1 FROM learnforge.sessions s
    WHERE s.account_id = actor
      AND encode(s.token_digest,'hex') = current_setting('learnforge.session_digest',true)
      AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp()
    FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    INSERT INTO learnforge.households(id) VALUES (home);
    INSERT INTO learnforge.memberships(household_id,account_id,role) VALUES (home,actor,'owner');
    INSERT INTO learnforge.membership_audit(household_id,actor_id,target_id,operation,result)
    VALUES (home,actor,actor,'create_household','created');
    RETURN home;
END;
$$;

-- Invitations confer no access until the intended account accepts.
CREATE TABLE learnforge.membership_invitations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id uuid NOT NULL REFERENCES learnforge.households(id),
    account_id uuid NOT NULL REFERENCES learnforge.accounts(id),
    invited_by uuid NOT NULL REFERENCES learnforge.accounts(id),
    role text NOT NULL CHECK (role IN ('guardian','learner')),
    learner_id uuid NOT NULL,
    expires_at timestamptz NOT NULL DEFAULT statement_timestamp() + interval '7 days',
    accepted_at timestamptz,
    FOREIGN KEY (household_id, learner_id) REFERENCES learnforge.learners(household_id,id)
);
ALTER TABLE learnforge.membership_invitations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON learnforge.membership_invitations FROM PUBLIC;

CREATE FUNCTION learnforge.lock_current_account(other_account uuid DEFAULT NULL)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid;
BEGIN
    SELECT s.account_id INTO actor FROM learnforge.sessions s
    WHERE encode(s.token_digest,'hex')=current_setting('learnforge.session_digest',true)
      AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp();
    IF actor IS NULL THEN RETURN NULL; END IF;
    PERFORM 1 FROM learnforge.accounts WHERE id IN (actor,other_account) ORDER BY id FOR UPDATE;
    PERFORM 1 FROM learnforge.sessions s WHERE s.account_id=actor
      AND encode(s.token_digest,'hex')=current_setting('learnforge.session_digest',true)
      AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp() FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    RETURN actor;
END;
$$;
REVOKE ALL ON FUNCTION learnforge.lock_current_account(uuid) FROM PUBLIC;

CREATE FUNCTION learnforge.create_learner(target_household uuid)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; learner uuid := gen_random_uuid();
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL OR NOT EXISTS (SELECT 1 FROM learnforge.memberships
        WHERE household_id=target_household AND account_id=actor AND role='owner' AND revoked_at IS NULL)
    THEN RETURN NULL; END IF;
    INSERT INTO learnforge.learners(household_id,id) VALUES(target_household,learner);
    INSERT INTO learnforge.membership_audit(household_id,actor_id,target_id,operation,result)
    VALUES(target_household,actor,actor,'create_learner','created');
    RETURN learner;
END;
$$;

CREATE FUNCTION learnforge.invite_member(target_household uuid,target_account uuid,member_role text,target_learner uuid)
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
           AND account_id=target_account AND accepted_at IS NULL AND expires_at > statement_timestamp())
    THEN RETURN NULL; END IF;
    INSERT INTO learnforge.membership_invitations(household_id,account_id,invited_by,role,learner_id)
    VALUES(target_household,target_account,actor,member_role,target_learner) RETURNING id INTO invitation;
    INSERT INTO learnforge.membership_audit(household_id,actor_id,target_id,operation,result)
    VALUES(target_household,actor,target_account,'invite_member','created');
    RETURN invitation;
END;
$$;

CREATE FUNCTION learnforge.accept_invitation(invitation_id uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; home uuid; invitation learnforge.membership_invitations%ROWTYPE;
BEGIN
    SELECT household_id INTO home FROM learnforge.membership_invitations WHERE id=invitation_id;
    PERFORM 1 FROM learnforge.households WHERE id=home FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL THEN RETURN 'unauthenticated'; END IF;
    SELECT * INTO invitation FROM learnforge.membership_invitations WHERE id=invitation_id AND account_id=actor
        AND accepted_at IS NULL AND expires_at > statement_timestamp() FOR UPDATE;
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
REVOKE ALL ON FUNCTION learnforge.create_household(), learnforge.create_learner(uuid), learnforge.invite_member(uuid,uuid,text,uuid), learnforge.accept_invitation(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION learnforge.create_household(), learnforge.create_learner(uuid), learnforge.invite_member(uuid,uuid,text,uuid), learnforge.accept_invitation(uuid) TO learnforge_app;
COMMIT;
