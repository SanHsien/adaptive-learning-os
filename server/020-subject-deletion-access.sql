-- Expose only the owner-checked deletion transaction to the application role.
BEGIN;
GRANT EXECUTE ON FUNCTION learnforge.delete_subject(uuid,uuid,uuid,bigint) TO learnforge_app;
COMMIT;
