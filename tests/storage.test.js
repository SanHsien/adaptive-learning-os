import { encryptBackup, decryptBackup } from '../src/encrypted-backup.js';
import 'fake-indexeddb/auto';
import test from 'node:test';
import assert from 'node:assert/strict';
import { exportSyncScope, addLearner, addSubject, saveMaterial, getSubject, listMaterialVersions, addAttempt, listAttempts, exportScope, importIsolated, listSubjects, addConcept, addQuestion, listLearners, exportFullBackup, importFullBackup, FULL_BACKUP_SCHEMA } from '../src/storage.js';

test('不同家人與科目完全分開查詢、修改與匯出', async () => {
  const parent = await addLearner('甲');
  const child = await addLearner('乙');
  const math = await addSubject(parent.id, '數學', '甲的數學');
  const english = await addSubject(parent.id, '英文', '甲的英文');
  const otherMath = await addSubject(child.id, '數學', '乙的數學');
  await addAttempt(parent.id, math.id, {question:'甲題',answer:'甲答',kind:'recall',hints:0,result:'correct'});
  await addAttempt(parent.id, english.id, {question:'英文題',answer:'英文答',kind:'recall',hints:0,result:'incorrect'});
  await addAttempt(child.id, otherMath.id, {question:'乙題',answer:'乙答',kind:'recall',hints:0,result:'incorrect'});
  assert.deepEqual((await listAttempts(parent.id,math.id)).map(x=>x.question),['甲題']);
  assert.deepEqual((await listAttempts(parent.id,english.id)).map(x=>x.question),['英文題']);
  assert.deepEqual((await listAttempts(child.id,otherMath.id)).map(x=>x.question),['乙題']);
  await assert.rejects(() => listAttempts(child.id,math.id), /不屬於/);
  await assert.rejects(() => saveMaterial(child.id,math.id,'竄改'), /不屬於/);
  assert.equal((await getSubject(math.id)).material,'甲的數學');
  const exportData = await exportScope(parent.id,math.id);
  assert.equal(exportData.attempts.length,1);
  assert.equal(exportData.subject.material,'甲的數學');
  assert.equal(JSON.stringify(exportData).includes('乙題'), false);
  assert.equal(JSON.stringify(exportData).includes('英文題'), false);
});

test('匯入建立獨立副本，不污染原家人的科目', async () => {
  const learner = await addLearner('來源');
  const subject = await addSubject(learner.id,'自然','第一章');
  const backup = await exportScope(learner.id,subject.id);
  const imported = await importIsolated(backup);
  assert.notEqual(imported.learner.id,learner.id);
  assert.notEqual(imported.subject.id,subject.id);
  assert.equal((await listSubjects(learner.id)).length,1);
  assert.equal((await listSubjects(imported.learner.id)).length,1);
  await saveMaterial(imported.learner.id,imported.subject.id,'第二章');
  assert.equal((await getSubject(subject.id)).material,'第一章');
});

test('作答欄位不能偽造或改寫 owner 與 scope', async () => {
  const learner = await addLearner('測試防竄改');
  const subject = await addSubject(learner.id, '自然');
  const attempt = await addAttempt(learner.id, subject.id, {
    question: '水的化學式', answer: 'H2O', kind: 'recall', hints: 0, result: 'correct',
    learnerId: 'forged', subjectId: 'forged', scope: 'forged:forged', id: 'forged', createdAt: '2020-01-01T00:00:00.000Z'
  });
  assert.equal(attempt.learnerId, learner.id);
  assert.equal(attempt.subjectId, subject.id);
  assert.equal(attempt.scope, `${learner.id}:${subject.id}`);
  assert.notEqual(attempt.id, 'forged');
  assert.notEqual(attempt.createdAt, '2020-01-01T00:00:00.000Z');
  assert.deepEqual((await listAttempts(learner.id, subject.id)).map(a => a.question), ['水的化學式']);
});

test('無效作答與超長教材拒絕且不留下資料', async () => {
  const learner = await addLearner('長度檢查');
  const subject = await addSubject(learner.id, '數學', '原教材');
  await assert.rejects(() => saveMaterial(learner.id, subject.id, 'x'.repeat(100001)), /教材/);
  await assert.rejects(() => addAttempt(learner.id, subject.id, {
    question: ' ', answer: '2', kind: 'recall', hints: 0, result: 'correct'
  }), /作答/);
  assert.equal((await getSubject(subject.id)).material, '原教材');
  assert.equal((await listAttempts(learner.id, subject.id)).length, 0);
});

test('匯入畸形備份不能建立部分學習空間', async () => {
  const marker = 'INVALID_IMPORT_MARKER';
  const backup = {
    schema: 'adaptive-learning-os/v1', learner: {name: marker},
    subject: {name: '英文', material: '教材'},
    attempts: [
      {question: 'one', answer: '1', result: 'correct', kind: 'recall', hints: 0},
      {question: 'two', answer: '2', result: 'correct', kind: 'recall', hints: 0, reviewDue: 'not-a-date'}
    ]
  };
  await assert.rejects(() => importIsolated(backup), /日期/);
  const { listLearners } = await import('../src/storage.js');
  assert.equal((await listLearners()).some(l => l.name.includes(marker)), false);
});

test('檔案教材來源與版本僅綁定該學習者科目且可備份', async () => {
  const alpha = await addLearner('教材甲');
  const beta = await addLearner('教材乙');
  const first = await addSubject(alpha.id, '國文');
  const second = await addSubject(beta.id, '國文', '乙的課文');
  await saveMaterial(alpha.id, first.id, '甲的課文', {name:'ch1.md', type:'text/markdown'});
  await assert.rejects(() => saveMaterial(beta.id, first.id, '試圖跨人覆蓋'), /不屬於/);
  assert.equal((await getSubject(first.id)).materialVersion, 1);
  assert.deepEqual((await getSubject(first.id)).materialSource, {name:'ch1.md', type:'text/markdown'});
  assert.equal((await getSubject(second.id)).material, '乙的課文');
  const backup = await exportScope(alpha.id, first.id);
  assert.equal(backup.subject.materialSource.name, 'ch1.md');
  const imported = await importIsolated(backup);
  assert.equal((await getSubject(imported.subject.id)).materialVersion, 1);
  assert.equal((await getSubject(imported.subject.id)).materialSource.name, 'ch1.md');
  await saveMaterial(alpha.id, first.id, '甲的新課文');
  assert.equal((await getSubject(first.id)).materialVersion, 2);
  assert.equal((await getSubject(first.id)).materialSource, null);
  assert.equal((await getSubject(imported.subject.id)).material, '甲的課文');
});

test('並行更新同科教材仍逐次增加版本且跨人寫入拒絕', async () => {
  const owner = await addLearner('並行甲');
  const other = await addLearner('並行乙');
  const subject = await addSubject(owner.id, '理化');
  await Promise.all([
    saveMaterial(owner.id, subject.id, '版本 A'),
    saveMaterial(owner.id, subject.id, '版本 B'),
    saveMaterial(owner.id, subject.id, '版本 C')
  ]);
  assert.equal((await getSubject(subject.id)).materialVersion, 3);
  await assert.rejects(() => saveMaterial(other.id, subject.id, '越權內容'), /資料庫交易中止|不屬於/);
  assert.equal((await getSubject(subject.id)).materialVersion, 3);
});

test('教材版本保留全文、SHA256、作答版本並可隔離式備份還原', async () => {
  const learner = await addLearner('版本歷程甲');
  const other = await addLearner('版本歷程乙');
  const subject = await addSubject(learner.id, '歷史', '初始教材');
  await saveMaterial(learner.id, subject.id, '第二版', {name: 'ch2.md', type: 'text/markdown'});
  const attempt = await addAttempt(learner.id, subject.id, {question:'版本題',answer:'答案',kind:'recall',hints:0,result:'correct'});
  await saveMaterial(learner.id, subject.id, '第三版');
  assert.equal(attempt.materialVersion, 2);
  const versions = await listMaterialVersions(learner.id, subject.id);
  assert.deepEqual(versions.map(x => x.content), ['初始教材', '第二版', '第三版']);
  assert.deepEqual(versions.map(x => x.version), [1, 2, 3]);
  assert.match(versions[1].contentHash, /^[a-f0-9]{64}$/);
  await assert.rejects(() => listMaterialVersions(other.id, subject.id), /不屬於/);
  const backup = await exportScope(learner.id, subject.id);
  assert.equal(backup.attempts[0].materialVersion, 2);
  const restored = await importIsolated(backup);
  assert.deepEqual((await listMaterialVersions(restored.learner.id, restored.subject.id)).map(x => x.content), ['初始教材', '第二版', '第三版']);
  assert.equal((await listAttempts(restored.learner.id, restored.subject.id))[0].materialVersion, 2);
  const invalid = structuredClone(backup);
  invalid.materialVersions[0].contentHash = 'invalid';
  await assert.rejects(() => importIsolated(invalid), /版本歷程/);
});

test('舊版 v1 備份缺少歷程時，匯入仍保留最新教材版本', async () => {
  const old = {schema:'adaptive-learning-os/v1', learner:{name:'舊版'}, subject:{name:'自然',material:'舊教材',materialVersion:4}, attempts:[]};
  const restored = await importIsolated(old);
  assert.equal((await listMaterialVersions(restored.learner.id, restored.subject.id))[0].version, 4);
  await saveMaterial(restored.learner.id, restored.subject.id, '新版教材');
  assert.deepEqual((await listMaterialVersions(restored.learner.id, restored.subject.id)).map(x => x.version), [4, 5]);
});

test('舊版備份作答可引用未保存的早期教材版本，但不可引用未來版本', async () => {
  const old = {schema:'adaptive-learning-os/v1', learner:{name:'舊紀錄'}, subject:{name:'數學',material:'第四版',materialVersion:4}, attempts:[{question:'舊題',answer:'舊答',kind:'recall',result:'correct',hints:0,materialVersion:2}]};
  const restored = await importIsolated(old);
  assert.equal((await listAttempts(restored.learner.id,restored.subject.id))[0].materialVersion, 2);
  assert.deepEqual((await listMaterialVersions(restored.learner.id,restored.subject.id)).map(v => v.version), [4]);
  old.attempts[0].materialVersion = 5;
  await assert.rejects(() => importIsolated(old), /不存在的教材版本/);
});

test('拒絕 SHA 正規格式但內容已被竄改的備份，不留下部分資料', async () => {
  const learner = await addLearner('原始完整性');
  const subject = await addSubject(learner.id, '理化', '原本教材');
  const backup = await exportScope(learner.id, subject.id);
  backup.learner.name = 'HASH_TAMPER_MARKER';
  backup.materialVersions[0].content = '惡意改動教材';
  backup.subject.material = '惡意改動教材';
  await assert.rejects(() => importIsolated(backup), /SHA-256/);
  const {listLearners} = await import('../src/storage.js');
  assert.equal((await listLearners()).some(x => x.name.includes('HASH_TAMPER_MARKER')), false);
});

test('拒絕最新版本不一致及作答引用不存在的版本', async () => {
  const learner = await addLearner('版本參照');
  const subject = await addSubject(learner.id, '國文', '第一版');
  await addAttempt(learner.id, subject.id, {question:'測試',answer:'答案',kind:'recall',hints:0,result:'correct'});
  const backup = await exportScope(learner.id, subject.id);
  const mismatch = structuredClone(backup);
  mismatch.subject.material = '最新版本被換掉';
  await assert.rejects(() => importIsolated(mismatch), /不一致/);
  const missing = structuredClone(backup);
  missing.attempts[0].materialVersion = 99;
  await assert.rejects(() => importIsolated(missing), /不存在的教材版本/);
});

test('P2 catalog isolation and backup remapping', async () => {
  const owner = await addLearner('Synthetic P2');
  const other = await addLearner('Synthetic other');
  const subject = await addSubject(owner.id, 'Math');
  const second = await addSubject(owner.id, 'Science');
  const concept = await addConcept(owner.id, subject.id, 'Addition');
  const question = await addQuestion(owner.id, subject.id, concept.id, '1+1?', 'recall');
  await assert.rejects(() => addQuestion(owner.id, second.id, concept.id, '1+1?', 'recall'));
  await assert.rejects(() => addConcept(other.id, subject.id, 'Foreign'));
  const attempt = {questionId: question.id, question: question.question, answer: '2', kind: 'recall', hints: 0, result: 'correct'};
  await assert.rejects(() => addAttempt(owner.id, second.id, attempt));
  await assert.rejects(() => addAttempt(owner.id, subject.id, {...attempt, question: 'different'}));
  await addAttempt(owner.id, subject.id, attempt);
  const backup = await exportScope(owner.id, subject.id);
  assert.equal(backup.subject.concepts[0].id, concept.id);
  assert.equal(backup.subject.questions[0].conceptId, concept.id);
  assert.equal(backup.attempts[0].questionId, question.id);
  const imported = await importIsolated(backup);
  const restored = await getSubject(imported.subject.id);
  const restoredAttempts = await listAttempts(imported.learner.id, restored.id);
  assert.notEqual(restored.concepts[0].id, concept.id);
  assert.notEqual(restored.questions[0].id, question.id);
  assert.equal(restored.questions[0].conceptId, restored.concepts[0].id);
  assert.equal(restoredAttempts[0].questionId, restored.questions[0].id);
  const forged = structuredClone(backup);
  forged.attempts[0].questionId = 'missing';
  await assert.rejects(() => importIsolated(forged));
  assert.equal((await getSubject(second.id)).questions?.length || 0, 0);
});

test('full backup preserves learner groups, empty learners, versions and catalog references', async () => {
  const alpha = await addLearner('FULL_ALPHA');
  const beta = await addLearner('FULL_BETA');
  await addLearner('FULL_EMPTY');
  const math = await addSubject(alpha.id, 'math', 'v1');
  await saveMaterial(alpha.id, math.id, 'v2');
  await addSubject(alpha.id, 'english', 'words');
  await addSubject(beta.id, 'math', 'other math');
  const concept = await addConcept(alpha.id, math.id, 'addition');
  const question = await addQuestion(alpha.id, math.id, concept.id, '1+1?', 'recall');
  await addAttempt(alpha.id, math.id, {questionId: question.id, question: question.question, answer: '2', kind: 'recall', hints: 0, result: 'correct', reviewDue: '2026-12-12T00:00:00.000Z'});
  const snapshot = await exportFullBackup();
  assert.equal(snapshot.schema, FULL_BACKUP_SCHEMA);
  const backup = {...snapshot, learners: snapshot.learners.filter(group => group.name.startsWith('FULL_'))};
  assert.equal(backup.learners.length, 3);
  const restored = await importFullBackup(JSON.parse(JSON.stringify(backup)));
  const a = restored.find(group => group.learner.name.startsWith('FULL_ALPHA'));
  const b = restored.find(group => group.learner.name.startsWith('FULL_BETA'));
  const empty = restored.find(group => group.learner.name.startsWith('FULL_EMPTY'));
  assert.notEqual(a.learner.id, alpha.id);
  assert.equal(a.subjects.length, 2);
  assert.equal(b.subjects.length, 1);
  assert.equal(empty.subjects.length, 0);
  const restoredMath = a.subjects.find(subject => subject.name === 'math');
  assert.notEqual(restoredMath.id, math.id);
  assert.deepEqual((await listMaterialVersions(a.learner.id, restoredMath.id)).map(v => v.content), ['v1', 'v2']);
  const records = await listAttempts(a.learner.id, restoredMath.id);
  assert.equal(records.length, 1);
  assert.equal(records[0].questionId, restoredMath.questions[0].id);
  assert.notEqual(records[0].questionId, question.id);
  assert.equal(restoredMath.questions[0].conceptId, restoredMath.concepts[0].id);
  assert.equal(records[0].reviewDue, '2026-12-12T00:00:00.000Z');
  assert.equal((await listAttempts(alpha.id, math.id)).length, 1);
  const corrupt = structuredClone(backup);
  const invalid = corrupt.learners.find(group => group.name === 'FULL_ALPHA').subjects.find(subject => subject.subject.name === 'math');
  invalid.materialVersions[0].content = 'tampered';
  const before = await listLearners();
  await assert.rejects(() => importFullBackup(corrupt), /SHA-256/);
  assert.deepEqual(await listLearners(), before);
});


test('legacy historical references survive repeated scoped and full backup restores', async () => {
  const old = {schema:'adaptive-learning-os/v1', learner:{name:'LEGACY_ROUNDTRIP'}, subject:{name:'Math',material:'v4',materialVersion:4}, attempts:[{question:'old question',answer:'old answer',kind:'recall',result:'correct',hints:0,materialVersion:2}]};
  const first = await importIsolated(old);
  await saveMaterial(first.learner.id, first.subject.id, 'v5');
  const scoped = await exportScope(first.learner.id, first.subject.id);
  const second = await importIsolated(scoped);
  assert.equal((await listAttempts(second.learner.id, second.subject.id))[0].materialVersion, 2);
  const snapshot = await exportFullBackup();
  const group = snapshot.learners.find(group => group.name === first.learner.name);
  const [restored] = await importFullBackup({...snapshot, learners:[group]});
  assert.deepEqual((await listMaterialVersions(restored.learner.id, restored.subjects[0].id)).map(v => v.version), [4,5]);
  assert.equal((await listAttempts(restored.learner.id, restored.subjects[0].id))[0].materialVersion, 2);
  const invalid = structuredClone(scoped);
  invalid.attempts[0].materialVersion = 6;
  await assert.rejects(() => importIsolated(invalid), /不存在的教材版本/);
});


test('encrypted full backup restores isolated data and rejects wrong password without writes', async () => {
  const learner = await addLearner('ENCRYPTED_SYNTHETIC');
  const subject = await addSubject(learner.id, 'Synthetic subject', 'Synthetic first version');
  await saveMaterial(learner.id, subject.id, 'Synthetic second version');
  const snapshot = await exportFullBackup();
  const backup = {...snapshot, learners: snapshot.learners.filter(group => group.name === learner.name)};
  const password = 'synthetic-long-password';
  const envelope = await encryptBackup(backup, password);
  const before = await listLearners();
  await assert.rejects(async () => importFullBackup(await decryptBackup(envelope, 'wrong password')), /密碼錯誤/);
  assert.deepEqual(await listLearners(), before);
  const [restored] = await importFullBackup(await decryptBackup(envelope, password));
  assert.notEqual(restored.learner.id, learner.id);
  assert.notEqual(restored.subjects[0].id, subject.id);
  assert.deepEqual((await listMaterialVersions(restored.learner.id, restored.subjects[0].id)).map(v => v.content), ['Synthetic first version', 'Synthetic second version']);
  assert.equal((await listMaterialVersions(learner.id, subject.id)).length, 2);
});

test('synchronization export preserves scoped identities and excludes other subjects', async () => {
  const learner = await addLearner('同步測試');
  const other = await addLearner('其他學習者');
  const subject = await addSubject(learner.id, '數學', '教材一');
  const foreign = await addSubject(other.id, '數學', '其他教材');
  const attempt = await addAttempt(learner.id, subject.id, {question:'一加一',answer:'二',kind:'recall',hints:0,result:'correct'});
  await addAttempt(other.id, foreign.id, {question:'其他題目',answer:'其他答案',kind:'recall',hints:0,result:'correct'});
  await saveMaterial(learner.id, subject.id, '教材二');
  const result = await exportSyncScope(learner.id, subject.id);
  assert.equal(result.subject.id, subject.id);
  assert.equal(result.subject.learnerId, learner.id);
  assert.deepEqual(result.versions.map(entry => entry.version), [1, 2]);
  assert.deepEqual(result.attempts.map(entry => entry.id), [attempt.id]);
  assert.equal(JSON.stringify(result).includes('其他答案'), false);
  await assert.rejects(exportSyncScope(other.id, subject.id));
});

test('remote snapshot restore preserves history and rejects concurrent local edits', async () => {
  const {restoreSyncScope} = await import('../src/storage.js');
  const learner = await addLearner('restore synthetic');
  const subject = await addSubject(learner.id, 'restore', 'first');
  const baseline = await exportSyncScope(learner.id, subject.id);
  const remote = structuredClone(baseline);
  remote.subject.name = 'updated';
  await restoreSyncScope(learner.id, subject.id, remote, baseline);
  assert.equal((await getSubject(subject.id)).name, 'updated');
  await assert.rejects(restoreSyncScope(learner.id, subject.id, remote, baseline), /Local snapshot changed/);
  const current = await exportSyncScope(learner.id, subject.id);
  const destructive = structuredClone(current);
  destructive.subject.material = '';
  destructive.subject.materialVersion = 0;
  destructive.versions = [];
  await assert.rejects(restoreSyncScope(learner.id, subject.id, destructive, current), /discard or rewrite/);
  assert.deepEqual(await exportSyncScope(learner.id, subject.id), current);
});

test('device bootstrap preserves stable IDs, rejects foreign household and rolls back duplicate subject', async () => {
  const {bootstrapSyncScope} = await import('../src/storage.js');
  const household = '10000000-0000-4000-8000-000000000001';
  const foreign = '10000000-0000-4000-8000-000000000002';
  const owner = '10000000-0000-4000-8000-000000000003';
  const course = '10000000-0000-4000-8000-000000000004';
  const second = '10000000-0000-4000-8000-000000000005';
  const seed = await addLearner('bootstrap fixture');
  const source = await addSubject(seed.id, 'bootstrap course', 'material');
  const payload = await exportSyncScope(seed.id, source.id);
  payload.subject.id = course;
  payload.subject.learnerId = owner;
  await bootstrapSyncScope(household, owner, 'Cloud learner', course, payload);
  assert.deepEqual(await exportSyncScope(owner, course), payload);
  await assert.rejects(bootstrapSyncScope(household, owner, 'Cloud learner', course, payload));
  const other = structuredClone(payload);
  other.subject.id = second;
  await assert.rejects(bootstrapSyncScope(foreign, owner, 'Foreign learner', second, other));
  assert.equal(await getSubject(second), undefined);
  await bootstrapSyncScope(household, owner, 'Cloud learner', second, other);
  assert.deepEqual(await exportSyncScope(owner, second), other);
});
