-- Owner-authorized subject deletion; retain a minimal identity marker against resurrection.
BEGIN;
CREATE TABLE learnforge.subject_tombstones (
    household_id uuid NOT NULL, learner_id uuid NOT NULL, subject_id uuid NOT NULL,
    deleted_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    deleted_by uuid NOT NULL REFERENCES learnforge.accounts(id),
    PRIMARY KEY (household_id, learner_id, subject_id)
);
ALTER TABLE learnforge.subject_tombstones ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON learnforge.subject_tombstones FROM PUBLIC, learnforge_app;
CREATE FUNCTION learnforge.reject_deleted_subject() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=NEW.household_id FOR UPDATE;
    IF EXISTS (SELECT 1 FROM learnforge.subject_tombstones
        WHERE household_id=NEW.household_id AND learner_id=NEW.learner_id AND subject_id=NEW.id)
    THEN RAISE EXCEPTION 'Deleted subject identity' USING ERRCODE='23514'; END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION learnforge.reject_deleted_subject() FROM PUBLIC;
CREATE TRIGGER reject_deleted_subject BEFORE INSERT OR UPDATE OF household_id, learner_id, id
ON learnforge.subjects FOR EACH ROW EXECUTE FUNCTION learnforge.reject_deleted_subject();
CREATE FUNCTION learnforge.delete_subject(target_household uuid, target_learner uuid, target_subject uuid, expected_revision bigint)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; current_revision bigint;
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL THEN RETURN jsonb_build_object('status','unauthenticated'); END IF;
    IF NOT EXISTS (SELECT 1 FROM learnforge.memberships WHERE household_id=target_household
        AND account_id=actor AND role='owner' AND revoked_at IS NULL)
    THEN RETURN jsonb_build_object('status','not_found'); END IF;
    IF expected_revision IS NULL OR expected_revision < 0 THEN RETURN jsonb_build_object('status','invalid'); END IF;
    IF EXISTS (SELECT 1 FROM learnforge.subject_tombstones WHERE household_id=target_household
        AND learner_id=target_learner AND subject_id=target_subject)
    THEN RETURN jsonb_build_object('status','deleted'); END IF;
    IF NOT EXISTS (SELECT 1 FROM learnforge.subjects WHERE household_id=target_household
        AND learner_id=target_learner AND id=target_subject)
    THEN RETURN jsonb_build_object('status','not_found'); END IF;
    SELECT revision INTO current_revision FROM learnforge.learning_scopes WHERE household_id=target_household
        AND learner_id=target_learner AND subject_id=target_subject;
    current_revision := COALESCE(current_revision,0);
    IF current_revision <> expected_revision THEN
        RETURN jsonb_build_object('status','conflict','revision',current_revision);
    END IF;
    INSERT INTO learnforge.subject_tombstones(household_id,learner_id,subject_id,deleted_by)
        VALUES(target_household,target_learner,target_subject,actor);
    DELETE FROM learnforge.sync_operations WHERE household_id=target_household
        AND learner_id=target_learner AND subject_id=target_subject;
    DELETE FROM learnforge.learning_scopes WHERE household_id=target_household
        AND learner_id=target_learner AND subject_id=target_subject;
    DELETE FROM learnforge.subjects WHERE household_id=target_household
        AND learner_id=target_learner AND id=target_subject;
    RETURN jsonb_build_object('status','deleted');
END;
$$;
REVOKE ALL ON FUNCTION learnforge.delete_subject(uuid,uuid,uuid,bigint) FROM PUBLIC;
COMMIT;
