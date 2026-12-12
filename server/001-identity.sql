-- P4 relational foundation. Apply only to a fresh development database
-- through a privileged migration connection. No application grants yet.
BEGIN;
CREATE SCHEMA learnforge;
CREATE TABLE learnforge.accounts (
    id uuid PRIMARY KEY,
    issuer text NOT NULL CHECK (length(issuer) > 0),
    subject text NOT NULL CHECK (length(subject) > 0),
    UNIQUE (issuer, subject)
);
CREATE TABLE learnforge.households (
    id uuid PRIMARY KEY
);
CREATE TABLE learnforge.memberships (
    household_id uuid NOT NULL REFERENCES learnforge.households(id),
    account_id uuid NOT NULL REFERENCES learnforge.accounts(id),
    role text NOT NULL CHECK (role IN ('owner', 'guardian', 'learner')),
    revoked_at timestamptz,
    PRIMARY KEY (household_id, account_id)
);
CREATE TABLE learnforge.learners (
    household_id uuid NOT NULL REFERENCES learnforge.households(id),
    id uuid NOT NULL,
    PRIMARY KEY (household_id, id)
);
CREATE TABLE learnforge.learner_assignments (
    household_id uuid NOT NULL,
    account_id uuid NOT NULL,
    learner_id uuid NOT NULL,
    PRIMARY KEY (household_id, account_id, learner_id),
    FOREIGN KEY (household_id, account_id)
        REFERENCES learnforge.memberships(household_id, account_id),
    FOREIGN KEY (household_id, learner_id)
        REFERENCES learnforge.learners(household_id, id)
);
CREATE TABLE learnforge.subjects (
    household_id uuid NOT NULL,
    learner_id uuid NOT NULL,
    id uuid NOT NULL,
    PRIMARY KEY (household_id, learner_id, id),
    FOREIGN KEY (household_id, learner_id)
        REFERENCES learnforge.learners(household_id, id)
);
CREATE TABLE learnforge.sessions (
    token_digest bytea PRIMARY KEY CHECK (octet_length(token_digest) = 32),
    account_id uuid NOT NULL REFERENCES learnforge.accounts(id),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz
);
-- Deny ordinary database roles until session-bound policies are installed.
ALTER TABLE learnforge.accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE learnforge.households ENABLE ROW LEVEL SECURITY;
ALTER TABLE learnforge.memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE learnforge.learners ENABLE ROW LEVEL SECURITY;
ALTER TABLE learnforge.learner_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE learnforge.subjects ENABLE ROW LEVEL SECURITY;
ALTER TABLE learnforge.sessions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON SCHEMA learnforge FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA learnforge FROM PUBLIC;
COMMIT;
