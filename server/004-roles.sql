-- Read-only application access and isolated session administration roles.
-- Provision login roles separately and grant membership only to trusted services.
BEGIN;
CREATE ROLE learnforge_app
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE learnforge_identity_backend
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

GRANT USAGE ON SCHEMA learnforge TO learnforge_app, learnforge_identity_backend;
GRANT SELECT ON learnforge.learners, learnforge.subjects TO learnforge_app;
GRANT EXECUTE ON FUNCTION learnforge.can_access_learner(uuid, uuid) TO learnforge_app;
GRANT EXECUTE ON FUNCTION learnforge.issue_session(text, text, bytea),
    learnforge.revoke_session(bytea) TO learnforge_identity_backend;
COMMIT;
