-- Verify role separation and least-privilege grants on a fresh CI database.
\set ON_ERROR_STOP on
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'learnforge_app' AND NOT rolcanlogin
          AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolbypassrls
    ) THEN
        RAISE EXCEPTION 'Application role is not restricted';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'learnforge_identity_backend' AND NOT rolcanlogin
          AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolbypassrls
    ) THEN
        RAISE EXCEPTION 'Identity role is not restricted';
    END IF;

    IF NOT has_table_privilege('learnforge_app', 'learnforge.learners', 'SELECT')
       OR NOT has_table_privilege('learnforge_app', 'learnforge.subjects', 'SELECT')
       OR NOT has_function_privilege('learnforge_app', 'learnforge.can_access_learner(uuid, uuid)', 'EXECUTE') THEN
        RAISE EXCEPTION 'Application read privileges are incomplete';
    END IF;
    IF has_table_privilege('learnforge_app', 'learnforge.accounts', 'SELECT')
       OR has_table_privilege('learnforge_app', 'learnforge.memberships', 'SELECT')
       OR has_table_privilege('learnforge_app', 'learnforge.sessions', 'SELECT') THEN
        RAISE EXCEPTION 'Application can read identity tables';
    END IF;
    IF has_table_privilege('learnforge_app', 'learnforge.learners', 'INSERT')
       OR has_table_privilege('learnforge_app', 'learnforge.learners', 'UPDATE')
       OR has_table_privilege('learnforge_app', 'learnforge.learners', 'DELETE')
       OR has_table_privilege('learnforge_app', 'learnforge.subjects', 'INSERT')
       OR has_table_privilege('learnforge_app', 'learnforge.subjects', 'UPDATE')
       OR has_table_privilege('learnforge_app', 'learnforge.subjects', 'DELETE') THEN
        RAISE EXCEPTION 'Application write privileges were granted prematurely';
    END IF;
    IF has_function_privilege('learnforge_app', 'learnforge.issue_session(text, text, bytea)', 'EXECUTE')
       OR has_function_privilege('learnforge_app', 'learnforge.revoke_session(bytea)', 'EXECUTE') THEN
        RAISE EXCEPTION 'Application can administer sessions';
    END IF;

    IF has_function_privilege('learnforge_identity_backend',
        'learnforge.issue_session(text, text, bytea)', 'EXECUTE')
       OR NOT has_function_privilege('learnforge_identity_backend', 'learnforge.rotate_session(text, text, bytea, bytea)', 'EXECUTE')
       OR has_function_privilege('learnforge_app', 'learnforge.rotate_session(text, text, bytea, bytea)', 'EXECUTE')
       OR NOT has_function_privilege('learnforge_identity_backend',
        'learnforge.revoke_session(bytea)', 'EXECUTE') THEN
        RAISE EXCEPTION 'Identity backend cannot administer sessions';
    END IF;
    IF has_table_privilege('learnforge_identity_backend', 'learnforge.accounts', 'SELECT')
       OR has_table_privilege('learnforge_identity_backend', 'learnforge.sessions', 'SELECT') THEN
        RAISE EXCEPTION 'Identity backend has direct identity-table access';
    END IF;
END
$$;
