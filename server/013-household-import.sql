-- Owner-only, atomic import of prevalidated and remapped learning scopes.
BEGIN;
ALTER TABLE learnforge.learners ADD COLUMN name text CHECK (length(btrim(name)) BETWEEN 1 AND 70);
ALTER TABLE learnforge.subjects ADD COLUMN name text CHECK (length(btrim(name)) BETWEEN 1 AND 70);
CREATE TABLE learnforge.learning_scopes (
    household_id uuid NOT NULL,
    learner_id uuid NOT NULL,
    subject_id uuid NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (household_id, learner_id, subject_id),
    FOREIGN KEY (household_id, learner_id, subject_id)
        REFERENCES learnforge.subjects(household_id, learner_id, id)
);
ALTER TABLE learnforge.learning_scopes ENABLE ROW LEVEL SECURITY;
CREATE POLICY learning_scope_read ON learnforge.learning_scopes FOR SELECT
    USING (learnforge.can_access_learner(household_id, learner_id));
REVOKE ALL ON learnforge.learning_scopes FROM PUBLIC;
GRANT SELECT ON learnforge.learning_scopes TO learnforge_app;

CREATE FUNCTION learnforge.import_household(target_household uuid, groups jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor uuid; entry jsonb; scope jsonb; learner_id uuid; subject_id uuid;
    mapping jsonb := '[]'::jsonb; subject_ids jsonb;
BEGIN
    PERFORM 1 FROM learnforge.households WHERE id=target_household FOR UPDATE;
    actor := learnforge.lock_current_account();
    IF actor IS NULL THEN RETURN jsonb_build_object('status','unauthenticated'); END IF;
    IF NOT EXISTS (SELECT 1 FROM learnforge.memberships WHERE household_id=target_household
        AND account_id=actor AND role='owner' AND revoked_at IS NULL)
    THEN RETURN jsonb_build_object('status','forbidden'); END IF;
    IF jsonb_typeof(groups) IS DISTINCT FROM 'array' OR jsonb_array_length(groups)>1000
    THEN RAISE EXCEPTION 'Invalid import groups' USING ERRCODE='22023'; END IF;
    FOR entry IN SELECT value FROM jsonb_array_elements(groups) LOOP
        learner_id := (entry->'learner'->>'id')::uuid;
        IF entry->'learner'->>'name' IS NULL OR jsonb_typeof(entry->'scopes') IS DISTINCT FROM 'array'
        THEN RAISE EXCEPTION 'Invalid learner group' USING ERRCODE='22023'; END IF;
        INSERT INTO learnforge.learners(household_id,id,name)
            VALUES(target_household,learner_id,entry->'learner'->>'name');
        subject_ids := '[]'::jsonb;
        FOR scope IN SELECT value FROM jsonb_array_elements(entry->'scopes') LOOP
            subject_id := (scope->'subject'->>'id')::uuid;
            IF (scope->'subject'->>'learnerId')::uuid IS DISTINCT FROM learner_id
                OR scope->'subject'->>'name' IS NULL
                OR jsonb_typeof(scope->'versions') IS DISTINCT FROM 'array'
                OR jsonb_typeof(scope->'attempts') IS DISTINCT FROM 'array'
            THEN RAISE EXCEPTION 'Invalid scope' USING ERRCODE='22023'; END IF;
            INSERT INTO learnforge.subjects(household_id,learner_id,id,name)
                VALUES(target_household,learner_id,subject_id,scope->'subject'->>'name');
            INSERT INTO learnforge.learning_scopes(household_id,learner_id,subject_id,payload)
                VALUES(target_household,learner_id,subject_id,scope);
            subject_ids := subject_ids || jsonb_build_array(subject_id);
        END LOOP;
        mapping := mapping || jsonb_build_array(jsonb_build_object('learnerId',learner_id,'subjectIds',subject_ids));
    END LOOP;
    RETURN jsonb_build_object('status','created','groups',mapping);
END;
$$;
REVOKE ALL ON FUNCTION learnforge.import_household(uuid,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION learnforge.import_household(uuid,jsonb) TO learnforge_app;
COMMIT;
