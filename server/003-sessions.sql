-- Session issuance is restricted to the trusted identity backend.
BEGIN;
CREATE FUNCTION learnforge.issue_session(identity_issuer text, identity_subject text, digest bytea)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    account uuid;
BEGIN
    IF digest IS NULL OR octet_length(digest) <> 32 THEN
        RAISE EXCEPTION 'Invalid session digest';
    END IF;
    INSERT INTO learnforge.accounts (id, issuer, subject)
    VALUES (gen_random_uuid(), identity_issuer, identity_subject)
    ON CONFLICT (issuer, subject) DO UPDATE SET subject = EXCLUDED.subject
    RETURNING id INTO account;
    INSERT INTO learnforge.sessions (token_digest, account_id, expires_at)
    VALUES (digest, account, statement_timestamp() + interval '8 hours');
    RETURN account;
END;
$$;
REVOKE ALL ON FUNCTION learnforge.issue_session(text, text, bytea) FROM PUBLIC;

CREATE FUNCTION learnforge.revoke_session(digest bytea)
RETURNS void
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
    UPDATE learnforge.sessions
    SET revoked_at = statement_timestamp()
    WHERE token_digest = digest AND revoked_at IS NULL;
$$;
REVOKE ALL ON FUNCTION learnforge.revoke_session(bytea) FROM PUBLIC;
COMMIT;
