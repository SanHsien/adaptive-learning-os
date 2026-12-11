import test from 'node:test';
import assert from 'node:assert/strict';
import { encryptBackup, decryptBackup } from '../src/encrypted-backup.js';
import { FULL_BACKUP_SCHEMA } from '../src/storage.js';

const sample = { schema: FULL_BACKUP_SCHEMA, learners: [{ name: '合成學習者', subjects: [] }] };

test('encrypted backup authenticates payload and header, randomizes each export', async () => {
  const password = 'synthetic-passphrase';
  const first = await encryptBackup(sample, password);
  const second = await encryptBackup(sample, password);
  assert.notEqual(first.salt, second.salt);
  assert.notEqual(first.nonce, second.nonce);
  assert.deepEqual(await decryptBackup(first, password), sample);
  assert.ok(!JSON.stringify(first).includes('合成學習者'));
  await assert.rejects(decryptBackup(first, 'wrong'), /密碼錯誤/);
  await assert.rejects(decryptBackup({ ...first, iterations: 999999999 }, password));
  await assert.rejects(decryptBackup({ ...first, ciphertext: first.ciphertext.slice(0, -4) }, password));
  await assert.rejects(decryptBackup({ ...first, nonce: second.nonce }, password), /密碼錯誤/);
  await assert.rejects(decryptBackup({ ...first, ciphertext: (first.ciphertext[0] === 'A' ? 'B' : 'A') + first.ciphertext.slice(1) }, password));
  await assert.rejects(encryptBackup(sample, ''));
});
