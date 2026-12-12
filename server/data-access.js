import { sessionDigest } from './identity.js';

export function createDataAccess(pool) {
    return {
        async read(session) {
            const digest = sessionDigest(session).toString('hex');
            const client = await pool.connect();
            let discard;
            try {
                await client.query('BEGIN READ ONLY');
                await client.query('SET LOCAL ROLE learnforge_app');
                await client.query("SELECT set_config('learnforge.session_digest', $1, true)", [digest]);
                const { rows: [result] } = await client.query(`
                    SELECT learnforge.is_session_active() AS active,
                        COALESCE((SELECT jsonb_agg(to_jsonb(l) ORDER BY l.household_id, l.id) FROM learnforge.learners l), '[]'::jsonb) AS learners,
                        COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.household_id, s.learner_id, s.id) FROM learnforge.subjects s), '[]'::jsonb) AS subjects
                `);
                await client.query('COMMIT');
                return result.active ? { learners: result.learners, subjects: result.subjects } : null;
            } catch (error) {
                try { await client.query('ROLLBACK'); } catch (rollbackError) { discard = rollbackError; }
                throw error;
            } finally {
                client.release(discard);
            }
        },
    };
}
