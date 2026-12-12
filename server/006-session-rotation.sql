-- Replace a session and revoke its predecessor in one transaction.
BEGIN;
CREATE FUNCTION learnforge.rotate_session(identity_issuer text, identity_subject text, fresh_digest bytea, previous_digest bytea)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
BEGIN
    IF previous_digest IS NOT NULL THEN
        IF octet_length(previous_digest) <> 32 OR previous_digest = fresh_digest THEN
            RAISE EXCEPTION 'Invalid previous session digest';
        END IF;
        UPDATE learnforge.sessions
        SET revoked_at = statement_timestamp()
        WHERE token_digest = previous_digest AND revoked_at IS NULL;
        IF NOT FOUND AND EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = previous_digest AND revoked_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Previous session was revoked';
        END IF;
    END IF;
    RETURN learnforge.issue_session(identity_issuer, identity_subject, fresh_digest);
END;
$$;
REVOKE ALL ON FUNCTION learnforge.rotate_session(text, text, bytea, bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION learnforge.rotate_session(text, text, bytea, bytea) TO learnforge_identity_backend;
REVOKE EXECUTE ON FUNCTION learnforge.issue_session(text, text, bytea) FROM learnforge_identity_backend;
COMMIT;
