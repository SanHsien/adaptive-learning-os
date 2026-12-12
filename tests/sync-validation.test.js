import test from 'node:test';
import assert from 'node:assert/strict';
import { validateSyncScope, contentHash, prepareFullBackup } from '../src/backup-validation.js';

const learnerId = '00000000-0000-4000-8000-000000000001';
const subjectId = '00000000-0000-4000-8000-000000000002';
const attemptId = '00000000-0000-4000-8000-000000000003';
const createdAt = '2026-01-01T00:00:00.000Z';
async function fixture() {
  return {
    subject: { id: subjectId, learnerId, name: 'Math', material: 'Example', materialVersion: 1,
      createdAt, concepts: [], questions: [], untrusted: true },
    versions: [{ version: 1, content: 'Example', source: null, contentHash: await contentHash('Example'),
      parserStatus: 'confirmed', createdAt }],
    attempts: [{ id: attemptId, learnerId, subjectId, scope: `${learnerId}:${subjectId}`,
      createdAt, materialVersion: 1, question: 'One?', answer: 'One', result: 'correct', kind: 'recall', hints: 0 }]
  };
}

test('sync validation preserves stable identities and removes unknown metadata', async () => {
  const payload = await fixture();
  const result = await validateSyncScope(payload, learnerId, subjectId);
  assert.equal(result.subject.id, subjectId);
  assert.equal(result.attempts[0].id, attemptId);
  assert.equal(result.attempts[0].createdAt, createdAt);
  assert.equal(result.versions[0].contentHash, payload.versions[0].contentHash);
  assert.equal(Object.hasOwn(result.subject, 'untrusted'), false);
});

test('sync validation rejects foreign scope, duplicate IDs and corrupt history', async () => {
  for (const mutate of [
    p => { p.subject.learnerId = subjectId; },
    p => { p.attempts[0].scope = `${subjectId}:${learnerId}`; },
    p => { p.attempts.push({...p.attempts[0]}); },
    p => { p.attempts[0].createdAt = 'invalid'; },
    p => { p.attempts[0].materialVersion = 2; },
    p => { p.versions[0].contentHash = '0'.repeat(64); }
  ]) {
    const payload = await fixture();
    mutate(payload);
    await assert.rejects(validateSyncScope(payload, learnerId, subjectId));
  }
});

test('imported backup history is already canonical for synchronization', async () => {
  const payload = await fixture();
  const source = {name: 'lesson.txt', type: 'text/plain', privateMetadata: 'discard'};
  payload.subject.materialSource = source;
  payload.versions[0].source = source;
  payload.versions[0].privateMetadata = 'discard';
  payload.versions[0].createdAt = '2026-01-01T08:00:00+08:00';
  const groups = await prepareFullBackup({schema: 'adaptive-learning-os/full-v1', learners: [{
    name: 'Learner', subjects: [{subject: payload.subject, materialVersions: payload.versions, attempts: payload.attempts}]
  }]});
  const scope = groups[0].scopes[0];
  const canonical = await validateSyncScope(scope, groups[0].learner.id, scope.subject.id);
  assert.deepEqual(scope, canonical);
  assert.deepEqual(scope.versions[0].source, {name: 'lesson.txt', type: 'text/plain'});
  assert.equal(scope.versions[0].createdAt, '2026-01-01T08:00:00+08:00');
});