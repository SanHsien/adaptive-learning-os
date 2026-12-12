import 'fake-indexeddb/auto';
import test from 'node:test';
import assert from 'node:assert/strict';

const accountA = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const accountB = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';

test('account storage is immutable, isolated from other accounts and existing offline data', async () => {
  const offline = await import('../src/storage.js?offline');
  const a = await import('../src/storage.js?account-a');
  const b = await import('../src/storage.js?account-b');
  await offline.addLearner('Offline learner');
  a.bindStorageAccount(accountA);
  b.bindStorageAccount(accountB);
  const learner = await a.addLearner('Account A learner');
  assert.deepEqual(await b.listLearners(), []);
  assert.equal((await offline.listLearners())[0].name, 'Offline learner');
  assert.equal((await a.getLearner(learner.id)).name, 'Account A learner');
  assert.throws(() => a.bindStorageAccount(accountB), /already bound/);
  assert.throws(() => offline.bindStorageAccount(accountA), /already bound/);
  const reopened = await import('../src/storage.js?account-a-reopened');
  reopened.bindStorageAccount(accountA.toUpperCase());
  assert.equal((await reopened.listLearners())[0].id, learner.id);
  assert.throws(() => reopened.bindStorageAccount('invalid'), /Invalid account/);
});
