\set ON_ERROR_STOP on
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname='learnforge_epoch_maintenance'
        AND NOT rolcanlogin AND NOT rolsuper AND NOT rolcreatedb
        AND NOT rolcreaterole AND NOT rolbypassrls
    ) THEN
        RAISE EXCEPTION 'Maintenance role is not restricted';
    END IF;
    IF NOT has_schema_privilege('learnforge_epoch_maintenance','learnforge','USAGE')
       OR has_schema_privilege('learnforge_epoch_maintenance','learnforge','CREATE')
       OR NOT has_function_privilege('learnforge_epoch_maintenance',
           'learnforge.purge_expired_sync_epochs(integer)','EXECUTE') THEN
        RAISE EXCEPTION 'Unexpected maintenance schema or function privileges';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='learnforge' AND c.relkind IN ('r','p','v','m','f')
        AND has_table_privilege('learnforge_epoch_maintenance',c.oid,
            'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
    ) THEN
        RAISE EXCEPTION 'Maintenance role has direct table privileges';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='learnforge'
        AND p.oid <> 'learnforge.purge_expired_sync_epochs(integer)'::regprocedure
        AND has_function_privilege('learnforge_epoch_maintenance',p.oid,'EXECUTE')
    ) THEN
        RAISE EXCEPTION 'Maintenance role has unrelated function privileges';
    END IF;
    IF has_function_privilege('learnforge_app',
        'learnforge.purge_expired_sync_epochs(integer)','EXECUTE')
       OR has_function_privilege('learnforge_identity_backend',
        'learnforge.purge_expired_sync_epochs(integer)','EXECUTE') THEN
        RAISE EXCEPTION 'Application role can execute maintenance';
    END IF;
END
$$;
BEGIN;
SET LOCAL ROLE learnforge_epoch_maintenance;
SELECT learnforge.purge_expired_sync_epochs(1);
ROLLBACK;
