BEGIN;
CREATE FUNCTION learnforge.is_session_active()
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
    SELECT EXISTS (
        SELECT 1 FROM learnforge.sessions s
        WHERE encode(s.token_digest, 'hex') = current_setting('learnforge.session_digest', true)
          AND s.revoked_at IS NULL
          AND s.expires_at > statement_timestamp()
    );
$$;
REVOKE ALL ON FUNCTION learnforge.is_session_active() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION learnforge.is_session_active() TO learnforge_app;
COMMIT;
