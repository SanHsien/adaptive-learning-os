-- Bound maintenance transactions; synchronize with every household writer.
BEGIN;
CREATE INDEX sync_epochs_expiry_idx ON learnforge.sync_epochs(expires_at, household_id);
CREATE FUNCTION learnforge.purge_expired_sync_epochs(batch_size integer DEFAULT 100)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE candidate uuid; cutoff timestamptz := clock_timestamp(); purged integer := 0;
BEGIN
    IF batch_size IS NULL OR batch_size NOT BETWEEN 1 AND 1000 THEN
        RAISE EXCEPTION 'batch_size must be between 1 and 1000';
    END IF;
    FOR candidate IN
        SELECT h.id FROM learnforge.sync_epochs e
        JOIN learnforge.households h ON h.id=e.household_id
        WHERE e.expires_at <= cutoff
        ORDER BY e.expires_at,h.id
        LIMIT batch_size
        FOR UPDATE OF h SKIP LOCKED
    LOOP
        -- Recheck after acquiring the same lock used by synchronization.
        IF EXISTS (SELECT 1 FROM learnforge.sync_epochs
            WHERE household_id=candidate AND expires_at <= cutoff) THEN
            DELETE FROM learnforge.sync_operations WHERE household_id=candidate;
            DELETE FROM learnforge.sync_epochs WHERE household_id=candidate;
            purged := purged + 1;
        END IF;
    END LOOP;
    RETURN purged;
END;
$$;
REVOKE ALL ON FUNCTION learnforge.purge_expired_sync_epochs(integer)
    FROM PUBLIC, learnforge_app, learnforge_identity_backend;
COMMIT;
