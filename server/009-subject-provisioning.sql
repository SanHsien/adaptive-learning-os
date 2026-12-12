-- Session-bound subject creation for the authorized learner scope.
BEGIN;
CREATE FUNCTION learnforge.create_subject(target_household uuid, target_learner uuid)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; subject_id uuid := gen_random_uuid();
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL OR NOT learnforge.can_access_learner(target_household,target_learner)
       OR NOT EXISTS (SELECT 1 FROM learnforge.learners WHERE household_id=target_household AND id=target_learner)
    THEN RETURN NULL; END IF;
    INSERT INTO learnforge.subjects(household_id,learner_id,id)
    VALUES(target_household,target_learner,subject_id);
    RETURN subject_id;
END;
$$;
REVOKE ALL ON FUNCTION learnforge.create_subject(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION learnforge.create_subject(uuid,uuid) TO learnforge_app;
COMMIT;
