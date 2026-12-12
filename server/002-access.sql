-- Application connections must use a dedicated non-owner, non-BYPASSRLS
-- role. The trusted backend supplies the digest of a verified opaque session
-- as a transaction-local parameter; never accept this setting from clients.
BEGIN;
CREATE FUNCTION learnforge.can_access_learner(target_household uuid, target_learner uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM learnforge.sessions s
        JOIN learnforge.memberships m ON m.account_id = s.account_id
        WHERE encode(s.token_digest, 'hex') = current_setting('learnforge.session_digest', true)
          AND s.revoked_at IS NULL
          AND s.expires_at > statement_timestamp()
          AND m.household_id = target_household
          AND m.revoked_at IS NULL
          AND (
              m.role = 'owner'
              OR EXISTS (
                  SELECT 1 FROM learnforge.learner_assignments a
                  WHERE a.household_id = m.household_id
                    AND a.account_id = m.account_id
                    AND a.learner_id = target_learner
              )
          )
    );
$$;
REVOKE ALL ON FUNCTION learnforge.can_access_learner(uuid, uuid) FROM PUBLIC;

CREATE POLICY learner_read ON learnforge.learners
    FOR SELECT USING (learnforge.can_access_learner(household_id, id));
CREATE POLICY subject_read ON learnforge.subjects
    FOR SELECT USING (learnforge.can_access_learner(household_id, learner_id));

-- No write policies or application grants in this migration. Provisioning
-- and session issuance must use a separate trusted administrative path.
COMMIT;
