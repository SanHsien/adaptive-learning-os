-- Dedicated least-privilege role for scheduled epoch maintenance.
BEGIN;
CREATE ROLE learnforge_epoch_maintenance
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA learnforge TO learnforge_epoch_maintenance;
GRANT EXECUTE ON FUNCTION learnforge.purge_expired_sync_epochs(integer)
    TO learnforge_epoch_maintenance;
COMMIT;
