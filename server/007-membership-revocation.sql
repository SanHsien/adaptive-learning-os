-- Owner-authorized membership revocation and minimal audit trail.
BEGIN;
CREATE TABLE learnforge.membership_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id uuid NOT NULL REFERENCES learnforge.households(id),
    actor_id uuid NOT NULL REFERENCES learnforge.accounts(id),
    target_id uuid NOT NULL REFERENCES learnforge.accounts(id),
    occurred_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    operation text NOT NULL CHECK (operation = 'revoke_membership'),
    result text NOT NULL CHECK (result = 'revoked')
);
ALTER TABLE learnforge.membership_audit ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON learnforge.membership_audit FROM PUBLIC;

-- Acquire account locks before session rows, including identity switches.
CREATE OR REPLACE FUNCTION learnforge.rotate_session(identity_issuer text, identity_subject text, fresh_digest bytea, previous_digest bytea)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
BEGIN
    PERFORM a.id FROM learnforge.accounts a
    WHERE (a.issuer = identity_issuer AND a.subject = identity_subject)
       OR a.id = (SELECT account_id FROM learnforge.sessions WHERE token_digest = previous_digest)
    ORDER BY a.id FOR UPDATE;
    IF previous_digest IS NOT NULL THEN
        IF octet_length(previous_digest) <> 32 OR previous_digest = fresh_digest THEN
            RAISE EXCEPTION 'Invalid previous session digest';
        END IF;
        UPDATE learnforge.sessions SET revoked_at = statement_timestamp()
        WHERE token_digest = previous_digest AND revoked_at IS NULL;
        IF NOT FOUND AND EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = previous_digest AND revoked_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Previous session was revoked';
        END IF;
    END IF;
    RETURN learnforge.issue_session(identity_issuer, identity_subject, fresh_digest);
END;
$$;
CREATE FUNCTION learnforge.revoke_membership(target_household uuid, target_account uuid)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    actor uuid;
BEGIN
    SELECT s.account_id INTO actor
    FROM learnforge.sessions s
    WHERE encode(s.token_digest, 'hex') = current_setting('learnforge.session_digest', true)
      AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp();
    IF actor IS NULL THEN RETURN 'unauthenticated'; END IF;

    -- Serialize administration within a household.
    PERFORM 1 FROM learnforge.households WHERE id = target_household FOR UPDATE;
    IF NOT EXISTS (
        SELECT 1 FROM learnforge.memberships m
        JOIN learnforge.sessions s ON s.account_id = m.account_id
        WHERE m.household_id = target_household AND m.account_id = actor
          AND m.role = 'owner' AND m.revoked_at IS NULL
          AND encode(s.token_digest, 'hex') = current_setting('learnforge.session_digest', true)
          AND s.revoked_at IS NULL AND s.expires_at > statement_timestamp()
    ) THEN RETURN 'forbidden'; END IF;

    -- Session issuance also locks the account via its existing upsert.
    PERFORM 1 FROM learnforge.accounts WHERE id = target_account FOR UPDATE;
    UPDATE learnforge.memberships SET revoked_at = statement_timestamp()
    WHERE household_id = target_household AND account_id = target_account
      AND role <> 'owner' AND revoked_at IS NULL;
    IF NOT FOUND THEN RETURN 'forbidden'; END IF;

    DELETE FROM learnforge.learner_assignments
    WHERE household_id = target_household AND account_id = target_account;
    UPDATE learnforge.sessions SET revoked_at = statement_timestamp()
    WHERE account_id = target_account AND revoked_at IS NULL;
    INSERT INTO learnforge.membership_audit (household_id, actor_id, target_id, operation, result)
    VALUES (target_household, actor, target_account, 'revoke_membership', 'revoked');
    RETURN 'revoked';
END;
$$;
REVOKE ALL ON FUNCTION learnforge.revoke_membership(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION learnforge.revoke_membership(uuid, uuid) TO learnforge_app;
COMMIT;
