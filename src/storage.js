import { ensureOwner, newId, scopedKey, validateBackup, validateAttempt, validateMaterial, normalizeName, validateCatalog } from './core.js';

const DB_NAME = 'adaptive-learning-os-v1';
const DB_VERSION = 2;

async function contentHash(content) {
  const bytes = new TextEncoder().encode(content);
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, '0')).join('');
}

function versionRecord(subject, version, material, source, timestamp, hash) {
  return {
    id: `${subject.id}:${version}`, learnerId: subject.learnerId, subjectId: subject.id,
    scope: scopedKey(subject.learnerId, subject.id), version, content: material,
    source: source || null, contentHash: hash, parserStatus: 'confirmed', createdAt: timestamp
  };
}

function openDb() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = event => {
      const db = request.result;
      if (event.oldVersion < 1) {
        db.createObjectStore('learners', { keyPath: 'id' });
        db.createObjectStore('subjects', { keyPath: 'id' }).createIndex('learnerId', 'learnerId');
        db.createObjectStore('attempts', { keyPath: 'id' }).createIndex('scope', 'scope');
      }
      if (!db.objectStoreNames.contains('materials')) db.createObjectStore('materials', {keyPath: 'id'}).createIndex('scope', 'scope');
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function transaction(storeNames, mode, work) {
  const db = await openDb();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(storeNames, mode);
      let result;
      tx.oncomplete = () => resolve(result);
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error || new Error('資料庫交易中止'));
      try { result = work(tx); } catch (error) { tx.abort(); reject(error); }
    });
  } finally { db.close(); }
}

function requestResult(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function read(store, key) {
  const db = await openDb();
  try {
    const tx = db.transaction(store, 'readonly');
    return await requestResult(tx.objectStore(store).get(key));
  } finally { db.close(); }
}

async function all(store, index, key) {
  const db = await openDb();
  try {
    const tx = db.transaction(store, 'readonly');
    const source = index ? tx.objectStore(store).index(index) : tx.objectStore(store);
    return await requestResult(index ? source.getAll(key) : source.getAll());
  } finally { db.close(); }
}

export const listLearners = () => all('learners');
export const listSubjects = learnerId => all('subjects', 'learnerId', learnerId);
export const getLearner = id => read('learners', id);
export const getSubject = id => read('subjects', id);

export async function addLearner(name) {
  const learner = { id: newId(), name: normalizeName(name, '學習者名稱'), createdAt: new Date().toISOString() };
  await transaction(['learners'], 'readwrite', tx => tx.objectStore('learners').add(learner));
  return learner;
}

export async function addSubject(learnerId, name, material = '') {
  if (!await getLearner(learnerId)) throw new Error('學習者不存在');
  const subject = { id: newId(), learnerId, name: normalizeName(name, '科目名稱'), material: validateMaterial(material), materialVersion: material ? 1 : 0, materialSource: null, materialHistoryMigrated: true, createdAt: new Date().toISOString() };
  const hash = material ? await contentHash(material) : null;
  await transaction(['subjects', 'materials'], 'readwrite', tx => {
    tx.objectStore('subjects').add(subject);
    if (material) tx.objectStore('materials').add(versionRecord(subject, 1, material, null, subject.createdAt, hash));
  });
  return subject;
}

export async function saveMaterial(learnerId, subjectId, material, source = null) {
  validateMaterial(material);
  if (source !== null && (!source || typeof source !== 'object' || typeof source.name !== 'string' || source.name.length > 180 || !source.name.trim() || !['text/plain', 'text/markdown', 'text/csv', 'application/x-subrip', 'text/vtt', 'application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'image/png', 'image/jpeg', 'image/webp', 'audio/mpeg', 'audio/wav', 'audio/mp4', 'video/mp4', 'video/webm'].includes(source.type))) {
    throw new Error('教材檔案來源資訊無效');
  }
  ensureOwner(await getSubject(subjectId), learnerId);
  const hash = await contentHash(material);
  await transaction(['subjects', 'materials'], 'readwrite', tx => {
    const store = tx.objectStore('subjects');
    const materials = tx.objectStore('materials');
    const request = store.get(subjectId);
    request.onsuccess = () => {
      try {
        const subject = request.result;
        ensureOwner(subject, learnerId);
        const version = (subject.materialVersion || 0) + 1;
        const timestamp = new Date().toISOString();
        // Legacy records were stored inline; retain their latest snapshot on first edit.
        if (subject.materialVersion > 0 && !subject.materialHistoryMigrated) {
          materials.put(versionRecord(subject, subject.materialVersion, subject.material || '', subject.materialSource || null, subject.materialUpdatedAt || subject.createdAt, null));
        }
        materials.add(versionRecord(subject, version, material, source, timestamp, hash));
        store.put({
          ...subject, material, materialVersion: version, materialHistoryMigrated: true,
          materialSource: source ? {name: source.name, type: source.type} : null,
          materialUpdatedAt: timestamp
        });
      } catch (_error) { tx.abort(); }
    };
  });
}

export async function listMaterialVersions(learnerId, subjectId) {
  const subject = await getSubject(subjectId);
  ensureOwner(subject, learnerId);
  const entries = (await all('materials', 'scope', scopedKey(learnerId, subjectId))).sort((a,b) => a.version - b.version);
  if (subject.materialVersion && !entries.some(a => a.version === subject.materialVersion)) {
    entries.push(versionRecord(subject, subject.materialVersion, subject.material || '', subject.materialSource || null, subject.materialUpdatedAt || subject.createdAt, null));
  }
  return entries.sort((a,b) => a.version - b.version);
}

export async function listAttempts(learnerId, subjectId) {
  const subject = await getSubject(subjectId);
  ensureOwner(subject, learnerId);
  return (await all('attempts', 'scope', scopedKey(learnerId, subjectId))).sort((a,b) => a.createdAt.localeCompare(b.createdAt));
}

async function updateCatalog(learnerId, subjectId, update) {
  ensureOwner(await getSubject(subjectId), learnerId);
  let result;
  await transaction(['subjects'], 'readwrite', tx => {
    const store = tx.objectStore('subjects');
    const request = store.get(subjectId);
    request.onsuccess = () => {
      try {
        const subject = request.result;
        ensureOwner(subject, learnerId);
        const catalog = validateCatalog(subject.concepts, subject.questions);
        result = update(catalog);
        store.put({...subject, ...validateCatalog(catalog.concepts, catalog.questions)});
      } catch (_error) { tx.abort(); }
    };
  });
  return result;
}

export async function addConcept(learnerId, subjectId, name) {
  const concept = {id: newId(), name: normalizeName(name)};
  return updateCatalog(learnerId, subjectId, catalog => {
    catalog.concepts.push(concept);
    return concept;
  });
}

export async function addQuestion(learnerId, subjectId, conceptId, question, kind) {
  const entry = {id: newId(), conceptId, question: String(question).trim(), kind};
  return updateCatalog(learnerId, subjectId, catalog => {
    catalog.questions.push(entry);
    return entry;
  });
}

export async function addAttempt(learnerId, subjectId, values) {
  const subject = await getSubject(subjectId);
  ensureOwner(subject, learnerId);
  const fields = validateAttempt(values);
  if (fields.questionId != null && !(subject.questions || []).some(q => q.id === fields.questionId && q.question === fields.question && q.kind === fields.kind)) {
    throw new Error('Invalid attempt question reference');
  }
  const attempt = { ...fields, id: newId(), learnerId, subjectId, scope: scopedKey(learnerId,subjectId), materialVersion: subject.materialVersion || 0, createdAt: new Date().toISOString() };
  await transaction(['attempts'], 'readwrite', tx => tx.objectStore('attempts').add(attempt));
  return attempt;
}

export async function exportScope(learnerId, subjectId) {
  const learner = await getLearner(learnerId);
  const subject = await getSubject(subjectId);
  if (!learner) throw new Error('學習者不存在');
  ensureOwner(subject, learnerId);
  const attempts = await listAttempts(learnerId, subjectId);
  const versions = await listMaterialVersions(learnerId, subjectId);
  return scopeBackup(learner, subject, attempts, versions);
}

function scopeBackup(learner, subject, attempts, versions) {
  return { schema: 'adaptive-learning-os/v1', exportedAt: new Date().toISOString(), learner: { name: learner.name }, subject: { name: subject.name, material: subject.material, materialVersion: subject.materialVersion || 0, materialSource: subject.materialSource || null, ...validateCatalog(subject.concepts, subject.questions) }, materialVersions: versions.map(({version,content,source,contentHash,parserStatus,createdAt}) => ({version,content,source,contentHash,parserStatus,createdAt})), attempts: attempts.map(({question, answer, result, hints, kind, createdAt, reviewDue, materialVersion, questionId}) => ({question, answer, result, hints, kind, createdAt, reviewDue, materialVersion, ...(questionId != null ? {questionId} : {})})) };
}

async function prepareScope(backup, learner) {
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

const BACKUP_STORES = ['learners', 'subjects', 'attempts', 'materials'];
export const FULL_BACKUP_MAX_BYTES = 32 * 1024 * 1024;
export const FULL_BACKUP_SCHEMA = 'adaptive-learning-os/full-v1';

function writeScopes(tx, groups) {
  for (const {learner, scopes} of groups) {
    tx.objectStore('learners').add(learner);
    for (const {subject, versions, attempts} of scopes) {
      tx.objectStore('subjects').add(subject);
      for (const entry of versions) {
        tx.objectStore('materials').add(versionRecord(subject, entry.version, entry.content, entry.source, entry.createdAt, entry.contentHash));
      }
      for (const attempt of attempts) tx.objectStore('attempts').add(attempt);
    }
  }
}

function importedLearner(name) {
  return { id: newId(), name: normalizeName(name).slice(0, 66) + '（匯入）', createdAt: new Date().toISOString() };
}

export async function importIsolated(backup) {
  const {learnerName} = validateBackup(backup);
  const learner = importedLearner(learnerName);
  const scope = await prepareScope(backup, learner);
  await transaction(BACKUP_STORES, 'readwrite', tx => writeScopes(tx, [{learner, scopes: [scope]}]));
  return {learner, subject: scope.subject};
}

export async function exportFullBackup() {
  // Queue all reads in one readonly transaction for a consistent snapshot.
  const snapshot = await transaction(BACKUP_STORES, 'readonly', tx =>
    Promise.all(BACKUP_STORES.map(store => requestResult(tx.objectStore(store).getAll()))));
  const [learners, subjects, attempts, materials] = snapshot;
  const learnerIds = new Set(learners.map(learner => learner.id));
  const subjectById = new Map(subjects.map(subject => [subject.id, subject]));
  if (subjects.some(subject => !learnerIds.has(subject.learnerId))) throw new Error('科目歸屬無效');
  for (const record of [...attempts, ...materials]) {
    ensureOwner(subjectById.get(record.subjectId), record.learnerId);
    if (record.scope !== scopedKey(record.learnerId, record.subjectId)) throw new Error('紀錄範圍無效');
  }
  const backup = {
    schema: FULL_BACKUP_SCHEMA,
    exportedAt: new Date().toISOString(),
    learners: learners.map(learner => ({
      name: learner.name,
      subjects: subjects.filter(subject => subject.learnerId === learner.id).map(subject => {
        const versions = materials.filter(entry => entry.subjectId === subject.id).sort((a, b) => a.version - b.version);
        if (subject.materialVersion && !versions.some(entry => entry.version === subject.materialVersion)) {
          versions.push(versionRecord(subject, subject.materialVersion, subject.material || '', subject.materialSource || null, subject.materialUpdatedAt || subject.createdAt, null));
        }
        const scoped = scopeBackup(learner, subject, attempts.filter(entry => entry.subjectId === subject.id).sort((a, b) => a.createdAt.localeCompare(b.createdAt)), versions);
        return {subject: scoped.subject, materialVersions: scoped.materialVersions, attempts: scoped.attempts};
      })
    }))
  };
  validateFullShape(backup);
  return backup;
}

function validateFullShape(backup) {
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

export async function importFullBackup(backup) {
  validateFullShape(backup);
  const groups = [];
  for (const group of backup.learners) {
    const learner = importedLearner(group.name);
    const scopes = [];
    for (const scope of group.subjects) {
      scopes.push(await prepareScope({...scope, schema: 'adaptive-learning-os/v1', learner: {name: group.name}}, learner));
    }
    groups.push({learner, scopes});
  }
  await transaction(BACKUP_STORES, 'readwrite', tx => writeScopes(tx, groups));
  return groups.map(({learner, scopes}) => ({learner, subjects: scopes.map(scope => scope.subject)}));
}
