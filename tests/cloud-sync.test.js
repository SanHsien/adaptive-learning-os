import test from 'node:test';
import assert from 'node:assert/strict';
import { createCloudSync } from '../src/cloud-sync.js';
import { contentHash } from '../src/backup-validation.js';

const householdId = '00000000-0000-4000-8000-000000000001';
const learnerId = '00000000-0000-4000-8000-000000000002';
const subjectId = '00000000-0000-4000-8000-000000000003';
const epoch = '00000000-0000-4000-8000-000000000004';
const scope = { householdId, learnerId, subjectId };
const createdAt = '2026-01-01T00:00:00.000Z';
const response = (status, body) => ({ status, ok: status >= 200 && status < 300, json: async () => body });
async function payload() {
  return { subject: { id: subjectId, learnerId, name: 'Math', material: 'Example', materialVersion: 1, createdAt, concepts: [], questions: [] },
    versions: [{ version: 1, content: 'Example', source: null, contentHash: await contentHash('Example'), parserStatus: 'confirmed', createdAt }],
    attempts: [] };
}

test('explicit prepare and submit preserve request bytes after uncertain transport failure', async () => {
  const bodies = [];
  const client = createCloudSync(scope, async (path, options) => {
    assert.equal(options.credentials, 'same-origin');
    assert.equal(options.redirect, 'error');
    if (path === '/auth/csrf') return response(200, {csrfToken: 'a'.repeat(43)});
    if (!options.method) return response(200, {epoch, revision: 0, payload: null});
    bodies.push(options.body);
    if (bodies.length === 1) throw new Error('network interrupted');
    return response(200, {status: 'ok', revision: 1});
  });
  await assert.rejects(client.submit(), /No approved/);
  await client.snapshot();
  const proposal = await client.prepare(await payload());
  proposal.payload.subject.name = 'Changed preview';
  await assert.rejects(client.submit(), /network interrupted/);
  await assert.rejects(client.snapshot(), /pending/);
  assert.deepEqual(await client.submit(), {status: 'ok', revision: 1});
  assert.equal(bodies[0], bodies[1]);
  assert.equal(JSON.parse(bodies[0]).payload.subject.name, 'Math');
  await assert.rejects(client.prepare(await payload()), /Snapshot required/);
});

test('epoch rejection preserves proposal and requires a fresh snapshot', async () => {
  const client = createCloudSync(scope, async (path, options) => {
    if (path === '/auth/csrf') return response(200, {csrfToken: 'a'.repeat(43)});
    if (!options.method) return response(200, {epoch, revision: 0, payload: null});
    return response(409, {status: 'resnapshot_required'});
  });
  await client.snapshot();
  await client.prepare(await payload());
  const result = await client.submit();
  assert.equal(result.status, 'resnapshot_required');
  assert.equal(result.proposal.subject.id, subjectId);
  await assert.rejects(client.submit(), /No approved/);
  await assert.rejects(client.prepare(await payload()), /Snapshot required/);
});

test('scope mismatch and access loss prevent subsequent upload', async () => {
  const client = createCloudSync(scope, async (path, options) => {
    if (path === '/auth/csrf') return response(401);
    assert.equal(options.method, undefined);
    return response(200, {epoch, revision: 0, payload: null});
  });
  await client.snapshot();
  const foreign = await payload();
  foreign.subject.learnerId = householdId;
  await assert.rejects(client.prepare(foreign));
  await client.prepare(await payload());
  assert.deepEqual(await client.submit(), {status: 'access_lost'});
  await assert.rejects(client.submit(), /No approved/);
});
