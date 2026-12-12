-- Synthetic identities only; leave no persistent fixtures.
\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    account uuid;
    other uuid;
    first_digest bytea := decode(repeat('a1', 32), 'hex');
    second_digest bytea := decode(repeat('a2', 32), 'hex');
BEGIN
    account := learnforge.issue_session('synthetic-issuer', 'synthetic-user', first_digest);
    IF learnforge.issue_session('synthetic-issuer', 'synthetic-user', second_digest) <> account THEN
        RAISE EXCEPTION 'Identity mapping changed';
    END IF;
    other := learnforge.issue_session('other-issuer', 'synthetic-user', decode(repeat('a3', 32), 'hex'));
    IF other = account THEN RAISE EXCEPTION 'Issuer isolation failed'; END IF;
    IF NOT EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = first_digest
        AND account_id = account AND revoked_at IS NULL
        AND expires_at > statement_timestamp()
        AND expires_at <= statement_timestamp() + interval '8 hours') THEN
        RAISE EXCEPTION 'Session was not issued';
    END IF;
    BEGIN
        PERFORM learnforge.issue_session('invalid-issuer', 'invalid-digest', decode('a1', 'hex'));
        RAISE EXCEPTION 'Invalid session digest was accepted';
    EXCEPTION WHEN OTHERS THEN
        IF SQLERRM <> 'Invalid session digest' THEN RAISE; END IF;
    END;
    BEGIN
        PERFORM learnforge.issue_session('collision-issuer', 'collision-user', first_digest);
        RAISE EXCEPTION 'Duplicate session digest was accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    IF EXISTS (SELECT 1 FROM learnforge.accounts
        WHERE issuer = 'collision-issuer' AND subject = 'collision-user') THEN
        RAISE EXCEPTION 'Failed issuance left an orphan account';
    END IF;
    PERFORM learnforge.revoke_session(first_digest);
    PERFORM learnforge.revoke_session(first_digest);
    IF NOT EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = first_digest AND revoked_at IS NOT NULL)
        OR NOT EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = second_digest AND revoked_at IS NULL) THEN
        RAISE EXCEPTION 'Revocation scope incorrect';
    END IF;
END
$$;
DO $$
DECLARE
    old_digest bytea := decode(repeat('b1',32),'hex');
    new_digest bytea := decode(repeat('b2',32),'hex');
    account uuid;
BEGIN
    account := learnforge.rotate_session('rotation-issuer','rotation-user',old_digest,NULL);
    PERFORM learnforge.rotate_session('rotation-issuer','rotation-user',new_digest,NULL);
    BEGIN
        PERFORM learnforge.rotate_session('rotation-issuer','rotation-user',new_digest,old_digest);
        RAISE EXCEPTION 'Duplicate successor accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    IF NOT EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = old_digest AND revoked_at IS NULL) THEN
        RAISE EXCEPTION 'Rotation rollback failed';
    END IF;
    new_digest := decode(repeat('b3',32),'hex');
    IF learnforge.rotate_session('rotation-issuer','rotation-user',new_digest,old_digest) <> account THEN
        RAISE EXCEPTION 'Rotation changed account';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = old_digest AND revoked_at IS NOT NULL)
       OR NOT EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = new_digest AND revoked_at IS NULL) THEN
        RAISE EXCEPTION 'Rotation state incorrect';
    END IF;
    BEGIN
        PERFORM learnforge.rotate_session('rotation-issuer','rotation-user',decode(repeat('b4',32),'hex'),old_digest);
        RAISE EXCEPTION 'Replay accepted';
    EXCEPTION WHEN OTHERS THEN
        IF SQLERRM <> 'Previous session was revoked' THEN RAISE; END IF;
    END;
    IF EXISTS (SELECT 1 FROM learnforge.sessions WHERE token_digest = decode(repeat('b4',32),'hex')) THEN
        RAISE EXCEPTION 'Replay left a successor';
    END IF;
END
$$;
CREATE ROLE learnforge_test_session_reader NOLOGIN NOSUPERUSER NOBYPASSRLS;
GRANT USAGE ON SCHEMA learnforge TO learnforge_test_session_reader;
SET LOCAL ROLE learnforge_test_session_reader;
DO $$
BEGIN
    BEGIN
        PERFORM learnforge.issue_session('synthetic-issuer', 'forged-user', decode(repeat('a4',32),'hex'));
        RAISE EXCEPTION 'Untrusted issuance allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        PERFORM learnforge.revoke_session(decode(repeat('a2',32),'hex'));
        RAISE EXCEPTION 'Untrusted revocation allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END
$$;
RESET ROLE;
ROLLBACK;
