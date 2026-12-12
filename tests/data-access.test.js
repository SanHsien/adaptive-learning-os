import test from 'node:test';
import assert from 'node:assert/strict';
import { createDataAccess } from '../server/data-access.js';
import { sessionDigest } from '../server/identity.js';

const token = 'a'.repeat(43);
const epoch = '50000000-0000-0000-0000-000000000005';
function fixture({ active = true, fail = false, rollbackFail = false, visible = true, payload = null, revision = payload === null ? '0' : '1', syncResult = { status: 'ok', revision: 1 }, deleteResult = { status: 'deleted' } } = {}) {
    const queries = [];
    const released = [];
    const client = {
        async query(sql, params) {
            queries.push([sql, params]);
            if (/learnforge\.(create_household|create_learner|create_subject|invite_member|accept_invitation)\(/.test(sql)) {
                if (fail) throw new Error('query failed');
                return { rows: [{ result: 'created' }] };
            }
            if (sql.includes('delete_subject')) {
                if (fail) throw new Error('query failed');
                return { rows: [{ result: deleteResult }] };
            }
            if (sql.includes('sync_scope')) {
                if (fail) throw new Error('query failed');
                return { rows: [{ result: syncResult }] };
            }
            if (sql.includes('import_household')) {
                if (fail) throw new Error('query failed');
                return {rows: [{result: {status: 'created', groups: []}}]};
            }
            if (sql.includes('read_account') || sql.includes('cancel_invitation')) {
                if (fail) throw new Error('query failed');
                return { rows: [{ result: sql.includes('read_account') ? (active ? { households: [], members: [], invitations: [] } : null) : 'cancelled' }] };
            }
            if (sql.includes('set_guardian_assignment')) {
                if (fail) throw new Error('query failed');
                return { rows: [{ result: params[3] ? 'created' : 'revoked' }] };
            }
            if (sql.includes('revoke_membership')) {
                if (fail) throw new Error('query failed');
                return { rows: [{ result: 'revoked' }] };
            }
            if (sql.includes('sync_snapshot')) {
                if (fail) throw new Error('query failed');
                return { rows: [{ result: !active ? { status: 'unauthenticated' } : !visible ? { status: 'not_found' } : { status: 'ok', payload, revision: Number(revision), epoch } }] };
            }
            if (sql.includes('is_session_active')) {
                if (fail) throw new Error('query failed');
                return { rows: [{ active, learners: [], subjects: [] }] };
            }
            if (sql === 'ROLLBACK' && rollbackFail) throw new Error('rollback failed');
            return { rows: [] };
        },
        release(error) { released.push(error); },
    };
    return { queries, released, data: createDataAccess({ async connect() { return client; } }) };
}

test('data access uses read-only transaction, scoped role and parameterized digest', async () => {
    const { queries, released, data } = fixture();
    assert.deepEqual(await data.read(token), { learners: [], subjects: [] });
    assert.equal(queries[0][0], 'BEGIN READ ONLY');
    assert.equal(queries[1][0], 'SET LOCAL ROLE learnforge_app');
    assert.deepEqual(queries[2][1], [sessionDigest(token).toString('hex')]);
    assert.match(queries[3][0], /is_session_active/);
    assert.equal(queries[4][0], 'COMMIT');
    assert.deepEqual(released, [undefined]);
});

test('invalid session returns null; invalid token never connects', async () => {
    const { queries, data } = fixture({ active: false });
    await assert.rejects(data.read('bad'));
    assert.equal(queries.length, 0);
    assert.equal(await data.read(token), null);
});

test('query failures roll back and failed rollback discards the connection', async () => {
    for (const rollbackFail of [false, true]) {
        const { queries, released, data } = fixture({ fail: true, rollbackFail });
        await assert.rejects(data.read(token), /query failed/);
        assert.equal(queries.at(-1)[0], 'ROLLBACK');
        assert.equal(Boolean(released[0]), rollbackFail);
    }
});

test('membership revocation uses a writable transaction, scoped role and bound target IDs', async () => {
    const { queries, data, released } = fixture();
    const household = '20000000-0000-0000-0000-000000000001';
    const account = '10000000-0000-0000-0000-000000000002';
    assert.equal(await data.revokeMembership(token, household, account), 'revoked');
    assert.equal(queries[0][0], 'BEGIN');
    assert.equal(queries[1][0], 'SET LOCAL ROLE learnforge_app');
    assert.deepEqual(queries[2][1], [sessionDigest(token).toString('hex')]);
    assert.match(queries[3][0], /revoke_membership/);
    assert.deepEqual(queries[3][1], [household, account]);
    assert.equal(queries[4][0], 'COMMIT');
    assert.deepEqual(released, [undefined]);
    const failure = fixture({ fail: true });
    await assert.rejects(failure.data.revokeMembership(token, household, account), /query failed/);
    assert.equal(failure.queries.at(-1)[0], 'ROLLBACK');
});

test('household provisioning binds parameters and commits or rolls back with the scoped role', async () => {
    const household = '20000000-0000-0000-0000-000000000001';
    const account = '10000000-0000-0000-0000-000000000002';
    const learner = '30000000-0000-0000-0000-000000000003';
    const invitation = '40000000-0000-0000-0000-000000000004';
    const cases = [
        ['createHousehold', 'create_household', []],
        ['createLearner', 'create_learner', [household]],
        ['createSubject', 'create_subject', [household, learner]],
        ['inviteMember', 'invite_member', [household, account, 'guardian', learner]],
        ['acceptInvitation', 'accept_invitation', [invitation]],
    ];
    for (const [method, sqlFunction, args] of cases) {
        const { data, queries, released } = fixture();
        assert.equal(await data[method](token, ...args), 'created');
        assert.equal(queries[0][0], 'BEGIN');
        assert.equal(queries[1][0], 'SET LOCAL ROLE learnforge_app');
        assert.deepEqual(queries[2][1], [sessionDigest(token).toString('hex')]);
        assert.ok(queries[3][0].includes(`learnforge.${sqlFunction}(`));
        assert.deepEqual(queries[3][1], args);
        assert.equal(queries[4][0], 'COMMIT');
        assert.deepEqual(released, [undefined]);
        const failure = fixture({ fail: true });
        await assert.rejects(failure.data[method](token, ...args), /query failed/);
        assert.equal(failure.queries.at(-1)[0], 'ROLLBACK');
    }
});
test('account discovery and invitation cancellation use scoped transactions', async () => {
    const { data, queries } = fixture();
    const invitation = '40000000-0000-0000-0000-000000000004';
    assert.deepEqual(await data.readAccount(token), { households: [], members: [], invitations: [] });
    assert.equal(queries[0][0], 'BEGIN READ ONLY');
    assert.equal(queries[1][0], 'SET LOCAL ROLE learnforge_app');
    assert.deepEqual(queries[2][1], [sessionDigest(token).toString('hex')]);
    assert.match(queries[3][0], /read_account/);
    assert.equal(queries[4][0], 'COMMIT');
    assert.equal(await data.cancelInvitation(token, invitation), 'cancelled');
    assert.equal(queries[5][0], 'BEGIN');
    assert.match(queries[8][0], /cancel_invitation/);
    assert.deepEqual(queries[8][1], [invitation]);
    assert.equal(queries[9][0], 'COMMIT');
    assert.equal(await fixture({ active: false }).data.readAccount(token), null);
    for (const [method, args] of [['readAccount', []], ['cancelInvitation', [invitation]]]) {
        const failure = fixture({ fail: true });
        await assert.rejects(failure.data[method](token, ...args), /query failed/);
        assert.equal(failure.queries.at(-1)[0], 'ROLLBACK');
    }
});

test('guardian assignment uses scoped transaction and parameterized selectors', async () => {
    const { data, queries } = fixture();
    const ids = ['20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000002', '30000000-0000-0000-0000-000000000001'];
    assert.equal(await data.setGuardianAssignment(token, ...ids, true), 'created');
    assert.equal(await data.setGuardianAssignment(token, ...ids, false), 'revoked');
    assert.deepEqual(queries.filter(([sql]) => sql.includes('set_guardian_assignment')).map(([, args]) => args),
        [[...ids, true], [...ids, false]]);
    await assert.rejects(fixture({ fail: true }).data.setGuardianAssignment(token, ...ids, true), /query failed/);
});


test('household import binds JSON and rolls back failures', async () => {
    const home = '20000000-0000-0000-0000-000000000001';
    const groups = [{learner: {name: 'Synthetic'}, scopes: []}];
    const {data, queries} = fixture();
    assert.deepEqual(await data.importHousehold(token, home, groups), {status: 'created', groups: []});
    assert.equal(queries[0][0], 'BEGIN');
    assert.equal(queries[1][0], 'SET LOCAL ROLE learnforge_app');
    assert.deepEqual(queries[3][1], [home, JSON.stringify(groups)]);
    assert.equal(queries[4][0], 'COMMIT');
    const failure = fixture({fail: true});
    await assert.rejects(failure.data.importHousehold(token, home, groups), /query failed/);
    assert.equal(failure.queries.at(-1)[0], 'ROLLBACK');
});

test('scope snapshot binds three identifiers and permits epoch rotation', async () => {
    const ids = ['10000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000002', '30000000-0000-0000-0000-000000000003'];
    const payload = { attempts: [] };
    const { data, queries } = fixture({ payload, revision: '7' });
    assert.deepEqual(await data.readScope(token, ...ids), { status: 'ok', payload, revision: 7, epoch });
    assert.equal(queries[0][0], 'BEGIN');
    assert.equal(queries[1][0], 'SET LOCAL ROLE learnforge_app');
    assert.deepEqual(queries[3][1], ids);
    assert.match(queries[3][0], /sync_snapshot/);
    assert.equal(queries[4][0], 'COMMIT');
    assert.deepEqual(await fixture().data.readScope(token, ...ids), { status: 'ok', payload: null, revision: 0, epoch });
    await assert.rejects(fixture({ revision: '9007199254740992' }).data.readScope(token, ...ids), /Invalid scope revision/);
    assert.deepEqual(await fixture({ visible: false }).data.readScope(token, ...ids), { status: 'not_found' });
    assert.deepEqual(await fixture({ active: false }).data.readScope(token, ...ids), { status: 'unauthenticated' });
    const failed = fixture({ fail: true });
    await assert.rejects(failed.data.readScope(token, ...ids), /query failed/);
    assert.equal(failed.queries.at(-1)[0], 'ROLLBACK');
});


test('scope synchronization binds identity, revision and JSON in a scoped write transaction', async () => {
    const ids = Array.from({ length: 5 }, (_, i) => `10000000-0000-0000-0000-00000000000${i + 1}`);
    const payload = { subject: { id: ids[2], learnerId: ids[1] }, versions: [], attempts: [] };
    const { data, queries, released } = fixture();
    assert.deepEqual(await data.syncScope(token, ...ids, 0, payload), { status: 'ok', revision: 1 });
    assert.equal(queries[0][0], 'BEGIN');
    assert.equal(queries[1][0], 'SET LOCAL ROLE learnforge_app');
    assert.deepEqual(queries[2][1], [sessionDigest(token).toString('hex')]);
    assert.match(queries[3][0], /sync_scope_epoch/);
    assert.deepEqual(queries[3][1], [...ids, 0, JSON.stringify(payload)]);
    assert.equal(queries[4][0], 'COMMIT');
    assert.deepEqual(released, [undefined]);
    const invalid = fixture();
    await assert.rejects(invalid.data.syncScope(token, ...ids, -1, payload), /Invalid base revision/);
    assert.equal(invalid.queries.length, 0);
    for (const options of [{ fail: true }, { syncResult: { status: 'unknown' } }, { syncResult: { status: 'ok', revision: Number.MAX_SAFE_INTEGER + 1 } }]) {
        const failure = fixture(options);
        await assert.rejects(failure.data.syncScope(token, ...ids, 0, payload));
        assert.equal(failure.queries.at(-1)[0], 'ROLLBACK');
    }
    assert.deepEqual(await fixture({ syncResult: { status: 'resnapshot_required' } }).data.syncScope(token, ...ids, 0, payload), { status: 'resnapshot_required' });
    const conflict = fixture({ syncResult: { status: 'conflict', revision: 2, payload } });
    assert.deepEqual(await conflict.data.syncScope(token, ...ids, 0, payload), { status: 'conflict', revision: 2, payload });
});


test('subject deletion uses scoped transaction and rejects invalid outcomes', async () => {
    const ids = Array.from({ length: 3 }, (_, i) => '10000000-0000-0000-0000-00000000000' + (i + 1));
    const { data, queries } = fixture();
    assert.deepEqual(await data.deleteSubject(token, ...ids, 0), { status: 'deleted' });
    assert.equal(queries[0][0], 'BEGIN');
    assert.equal(queries[1][0], 'SET LOCAL ROLE learnforge_app');
    assert.deepEqual(queries[2][1], [sessionDigest(token).toString('hex')]);
    assert.match(queries[3][0], /delete_subject/);
    assert.deepEqual(queries[3][1], [...ids, 0]);
    assert.equal(queries[4][0], 'COMMIT');
    const invalid = fixture();
    await assert.rejects(invalid.data.deleteSubject(token, ...ids, -1));
    assert.equal(invalid.queries.length, 0);
    for (const options of [{fail: true}, {deleteResult: {status: 'unknown'}}, {deleteResult: {status: 'conflict', revision: -1}}]) {
        const failure = fixture(options);
        await assert.rejects(failure.data.deleteSubject(token, ...ids, 0));
        assert.equal(failure.queries.at(-1)[0], 'ROLLBACK');
    }
});
