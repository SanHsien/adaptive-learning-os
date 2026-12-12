import { sessionDigest } from './identity.js';

export function createDataAccess(pool) {
    async function transaction(session, begin, operation) {
        const digest = sessionDigest(session).toString('hex');
        const client = await pool.connect();
        let discard;
        try {
            await client.query(begin);
            await client.query('SET LOCAL ROLE learnforge_app');
            await client.query("SELECT set_config('learnforge.session_digest', $1, true)", [digest]);
            const result = await operation(client);
            await client.query('COMMIT');
            return result;
        } catch (error) {
            try { await client.query('ROLLBACK'); } catch (rollbackError) { discard = rollbackError; }
            throw error;
        } finally {
            client.release(discard);
        }
    }
    async function write(session, sql, args) {
        return transaction(session, 'BEGIN', async client => {
            const { rows: [row] } = await client.query(sql, args);
            return row.result;
        });
    }
    return {
        async importHousehold(session, householdId, groups) {
            return write(session, 'SELECT learnforge.import_household($1::uuid, $2::jsonb) AS result',
                [householdId, JSON.stringify(groups)]);
        },
        async readAccount(session) {
            return transaction(session, 'BEGIN READ ONLY', async client => {
                const { rows: [row] } = await client.query('SELECT learnforge.read_account() AS result');
                return row.result;
            });
        },
        async setGuardianAssignment(session, householdId, accountId, learnerId, grantAccess) {
            return write(session, 'SELECT learnforge.set_guardian_assignment($1::uuid, $2::uuid, $3::uuid, $4::boolean) AS result',
                [householdId, accountId, learnerId, grantAccess]);
        },
        async cancelInvitation(session, invitationId) {
            return write(session, 'SELECT learnforge.cancel_invitation($1::uuid) AS result', [invitationId]);
        },
        async createHousehold(session) {
            return write(session, 'SELECT learnforge.create_household() AS result', []);
        },
        async createSubject(session, householdId, learnerId) {
            return write(session, 'SELECT learnforge.create_subject($1::uuid, $2::uuid) AS result', [householdId, learnerId]);
        },
        async createLearner(session, householdId) {
            return write(session, 'SELECT learnforge.create_learner($1::uuid) AS result', [householdId]);
        },
        async inviteMember(session, householdId, accountId, role, learnerId) {
            return write(session, 'SELECT learnforge.invite_member($1::uuid, $2::uuid, $3::text, $4::uuid) AS result',
                [householdId, accountId, role, learnerId]);
        },
        async acceptInvitation(session, invitationId) {
            return write(session, 'SELECT learnforge.accept_invitation($1::uuid) AS result', [invitationId]);
        },
        async revokeMembership(session, householdId, accountId) {
            return transaction(session, 'BEGIN', async client => {
                const { rows: [row] } = await client.query(
                    'SELECT learnforge.revoke_membership($1::uuid, $2::uuid) AS result',
                    [householdId, accountId]
                );
                return row.result;
            });
        },
        async deleteSubject(session, householdId, learnerId, subjectId, revision) {
            if (!Number.isSafeInteger(revision) || revision < 0) throw new Error('Invalid deletion revision');
            return transaction(session, 'BEGIN', async client => {
                const { rows: [row] } = await client.query(
                    'SELECT learnforge.delete_subject($1::uuid, $2::uuid, $3::uuid, $4::bigint) AS result',
                    [householdId, learnerId, subjectId, revision]
                );
                const result = row.result;
                if (!['deleted', 'not_found', 'unauthenticated', 'invalid', 'conflict'].includes(result?.status))
                    throw new Error('Invalid deletion result');
                if (result.status === 'conflict' && (!Number.isSafeInteger(result.revision) || result.revision < 0))
                    throw new Error('Invalid deletion revision');
                return result;
            });
        },
        async syncScope(session, householdId, learnerId, subjectId, operationId, baseRevision, payload) {
            if (!Number.isSafeInteger(baseRevision) || baseRevision < 0) throw new Error('Invalid base revision');
            return transaction(session, 'BEGIN', async client => {
                const { rows: [row] } = await client.query(
                    'SELECT learnforge.sync_scope($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::bigint, $6::jsonb) AS result',
                    [householdId, learnerId, subjectId, operationId, baseRevision, JSON.stringify(payload)]
                );
                const result = row.result;
                if (!['unauthenticated', 'not_found', 'invalid', 'operation_mismatch', 'conflict', 'immutable_history', 'ok'].includes(result?.status)) {
                    throw new Error('Invalid sync result');
                }
                if (['conflict', 'immutable_history', 'ok'].includes(result.status) &&
                    (!Number.isSafeInteger(result.revision) || result.revision < 0)) {
                    throw new Error('Invalid sync revision');
                }
                return result;
            });
        },
        async readScope(session, householdId, learnerId, subjectId) {
            return transaction(session, 'BEGIN READ ONLY', async client => {
                const { rows: [result] } = await client.query(`
                    SELECT learnforge.is_session_active() AS active,
                        EXISTS (SELECT 1 FROM learnforge.subjects
                            WHERE household_id=$1::uuid AND learner_id=$2::uuid AND id=$3::uuid) AS visible,
                        (SELECT payload FROM learnforge.learning_scopes
                            WHERE household_id=$1::uuid AND learner_id=$2::uuid AND subject_id=$3::uuid) AS payload,
                        COALESCE((SELECT revision FROM learnforge.learning_scopes
                            WHERE household_id=$1::uuid AND learner_id=$2::uuid AND subject_id=$3::uuid), 0)::text AS revision
                `, [householdId, learnerId, subjectId]);
                if (!result.active) return { status: 'unauthenticated' };
                if (!result.visible) return { status: 'not_found' };
                const revision = Number(result.revision);
                if (!Number.isSafeInteger(revision) || revision < 0) throw new Error('Invalid scope revision');
                return { status: 'ok', payload: result.payload, revision };
            });
        },
        async read(session) {
            return transaction(session, 'BEGIN READ ONLY', async client => {
                const { rows: [result] } = await client.query(`
                    SELECT learnforge.is_session_active() AS active,
                        COALESCE((SELECT jsonb_agg(to_jsonb(l) ORDER BY l.household_id, l.id) FROM learnforge.learners l), '[]'::jsonb) AS learners,
                        COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.household_id, s.learner_id, s.id) FROM learnforge.subjects s), '[]'::jsonb) AS subjects
                `);
                return result.active ? { learners: result.learners, subjects: result.subjects } : null;
            });
        },
    };
}
