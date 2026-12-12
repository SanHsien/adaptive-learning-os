import { newId, scopedKey, validateBackup, validateAttempt, normalizeName, validateCatalog } from './core.js';

export const FULL_BACKUP_MAX_BYTES = 32 * 1024 * 1024;
export const FULL_BACKUP_SCHEMA = 'adaptive-learning-os/full-v1';

export async function contentHash(content) {
  const bytes = new TextEncoder().encode(content);
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, '0')).join('');
}

export async function prepareScope(backup, learner) {
  const { subjectName } = validateBackup(backup);
  // Check content integrity before opening a write transaction. Legacy hashes may be null.
  if (backup.materialVersions) {
    const latest = backup.materialVersions.find(entry => entry.version === (backup.subject.materialVersion || 0));
    if (latest && latest.content !== (backup.subject.material ?? '')) throw new Error('教材最新版本與備份內容不一致');
    for (const entry of backup.materialVersions) {
      if (entry.contentHash !== null && entry.contentHash !== await contentHash(entry.content)) {
        throw new Error('教材版本 SHA-256 驗證失敗，拒絕匯入');
      }
    }
  }
  const allowedVersions = new Set((backup.materialVersions || []).map(entry => entry.version));
  if (!backup.materialVersions && (backup.subject.materialVersion || backup.subject.material)) {
    allowedVersions.add(backup.subject.materialVersion || 1);
  }
  // A null hash on the oldest retained version identifies a migrated legacy snapshot.
  // Only references predating that snapshot can lack historical content.
  const oldest = (backup.materialVersions || []).reduce((first, entry) =>
    !first || entry.version < first.version ? entry : first, null);
  for (const attempt of backup.attempts) {
    const legacyHistoricalReference = attempt.materialVersion > 0 && (
      (!backup.materialVersions && attempt.materialVersion <= (backup.subject.materialVersion || 0)) ||
      (oldest?.contentHash === null && attempt.materialVersion < oldest.version));
    if (attempt.materialVersion != null && attempt.materialVersion !== 0 &&
        !allowedVersions.has(attempt.materialVersion) && !legacyHistoricalReference) {
      throw new Error('作答引用不存在的教材版本');
    }
  }
  const subject = { id: newId(), learnerId: learner.id, name: subjectName, material: backup.subject.material ?? '', materialVersion: backup.subject.materialVersion || (backup.subject.material ? 1 : 0), materialSource: backup.subject.materialSource || null, createdAt: new Date().toISOString() };
  const catalog = validateCatalog(backup.subject.concepts, backup.subject.questions);
  const conceptIds = new Map(catalog.concepts.map(c => [c.id, newId()]));
  const questionIds = new Map(catalog.questions.map(q => [q.id, newId()]));
  subject.concepts = catalog.concepts.map(c => ({...c, id: conceptIds.get(c.id)}));
  subject.questions = catalog.questions.map(q => ({...q, id: questionIds.get(q.id), conceptId: conceptIds.get(q.conceptId)}));
  const versions = backup.materialVersions || (subject.materialVersion ? [{version: subject.materialVersion, content: subject.material, source: subject.materialSource, contentHash: null, parserStatus:'confirmed', createdAt: subject.createdAt}] : []);
  const attempts = backup.attempts.map(a => {
    const fields = validateAttempt(a);
    if (fields.questionId != null) fields.questionId = questionIds.get(fields.questionId);
    return {
      ...fields, id: newId(), learnerId: learner.id, subjectId: subject.id, scope: scopedKey(learner.id, subject.id),
      createdAt: typeof a.createdAt === 'string' ? a.createdAt : new Date().toISOString(),
      materialVersion: a.materialVersion ?? subject.materialVersion
    };
  });
  return { subject: {...subject, materialHistoryMigrated: true}, versions, attempts };
}

export function validateFullShape(backup) {
  if (!backup || backup.schema !== FULL_BACKUP_SCHEMA || !Array.isArray(backup.learners) || backup.learners.length > 1000) {
    throw new Error('完整備份格式無效');
  }
  if (new TextEncoder().encode(JSON.stringify(backup)).length > FULL_BACKUP_MAX_BYTES) throw new Error('完整備份上限為 32 MB');
  let subjectCount = 0;
  let attemptCount = 0;
  for (const group of backup.learners) {
    if (!group || typeof group.name !== 'string' || !Array.isArray(group.subjects)) throw new Error('完整備份學習者格式無效');
    normalizeName(group.name);
    subjectCount += group.subjects.length;
    if (subjectCount > 1000) throw new Error('完整備份科目上限為 1,000');
    for (const scope of group.subjects) {
      if (!scope || !Array.isArray(scope.materialVersions) || !Array.isArray(scope.attempts)) throw new Error('完整備份科目格式無效');
      attemptCount += scope.attempts.length;
      if (attemptCount > 100000) throw new Error('完整備份作答上限為 100,000');
      validateBackup({...scope, schema: 'adaptive-learning-os/v1', learner: {name: group.name}});
    }
  }
}

export async function prepareFullBackup(backup, makeLearner = name => ({ id: newId(), name: normalizeName(name), createdAt: new Date().toISOString() })) {
  validateFullShape(backup);
  const groups = [];
  for (const group of backup.learners) {
    const learner = makeLearner(group.name);
    const scopes = [];
    for (const scope of group.subjects) {
      scopes.push(await prepareScope({...scope, schema: 'adaptive-learning-os/v1', learner: {name: group.name}}, learner));
    }
    groups.push({learner, scopes});
  }
  return groups;
}
