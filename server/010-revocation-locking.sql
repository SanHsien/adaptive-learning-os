-- Revalidate the actor session after acquiring ordered account locks.
BEGIN;
CREATE OR REPLACE FUNCTION learnforge.revoke_membership(target_household uuid, target_account uuid)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    actor uuid;
BEGIN
    -- Match provisioning: household first, then ordered accounts and actor session.
    PERFORM 1 FROM learnforge.households WHERE id = target_household FOR UPDATE;
    actor := learnforge.lock_current_account(target_account);
    IF actor IS NULL THEN RETURN 'unauthenticated'; END IF;
    IF NOT EXISTS (
        SELECT 1 FROM learnforge.memberships m
        WHERE m.household_id = target_household AND m.account_id = actor
          AND m.role = 'owner' AND m.revoked_at IS NULL
    ) THEN RETURN 'forbidden'; END IF;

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
COMMIT;
