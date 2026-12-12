import { contentHash, prepareScope, prepareFullBackup, validateFullShape, FULL_BACKUP_SCHEMA, validateSyncScope } from './backup-validation.js';
export { FULL_BACKUP_MAX_BYTES, FULL_BACKUP_SCHEMA } from './backup-validation.js';
import { ensureOwner, newId, scopedKey, validateBackup, validateAttempt, validateMaterial, normalizeName, validateCatalog } from './core.js';

const DB_NAME = 'adaptive-learning-os-v1';
let selectedDb;

// Bind this module instance to one identity before opening its database.
// Changing accounts requires a fresh page so outstanding operations cannot cross databases.
export function bindStorageAccount(accountId = null) {
  if (accountId !== null && (typeof accountId !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(accountId))) {
    throw new Error('Invalid account identifier');
  }
  const name = accountId === null ? DB_NAME : `${DB_NAME}-account-${accountId.toLowerCase()}`;
  if (selectedDb !== undefined && selectedDb !== name) throw new Error('Storage account already bound');
  selectedDb = name;
}
const DB_VERSION = 2;

function versionRecord(subject, version, material, source, timestamp, hash) {
  return {
    id: `${subject.id}:${version}`, learnerId: subject.learnerId, subjectId: subject.id,
    scope: scopedKey(subject.learnerId, subject.id), version, content: material,
    source: source || null, contentHash: hash, parserStatus: 'confirmed', createdAt: timestamp
  };
}

function openDb() {
  return new Promise((resolve, reject) => {
    if (selectedDb === undefined) bindStorageAccount();
    const request = indexedDB.open(selectedDb, DB_VERSION);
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

const BACKUP_STORES = ['learners', 'subjects', 'attempts', 'materials'];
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

export async function importFullBackup(backup) {
  const groups = await prepareFullBackup(backup, importedLearner);
  await transaction(BACKUP_STORES, 'readwrite', tx => writeScopes(tx, groups));
  return groups.map(({learner, scopes}) => ({learner, subjects: scopes.map(scope => scope.subject)}));
}

// Read one coherent local subject snapshot and preserve stable identifiers for synchronization.
export async function exportSyncScope(learnerId, subjectId) {
  const db = await openDb();
  let subject, versions, attempts;
  try {
    const tx = db.transaction(['learners', 'subjects', 'materials', 'attempts'], 'readonly');
    const scope = scopedKey(learnerId, subjectId);
    const [learner, current, history, records] = await Promise.all([
      requestResult(tx.objectStore('learners').get(learnerId)),
      requestResult(tx.objectStore('subjects').get(subjectId)),
      requestResult(tx.objectStore('materials').index('scope').getAll(scope)),
      requestResult(tx.objectStore('attempts').index('scope').getAll(scope))
    ]);
    if (!learner) throw new Error('學習者不存在');
    ensureOwner(current, learnerId);
    subject = current;
    versions = history;
    attempts = records;
  } finally {
    db.close();
  }
  if (subject.materialVersion && !versions.some(entry => entry.version === subject.materialVersion)) {
    versions.push(versionRecord(subject, subject.materialVersion, subject.material || '', subject.materialSource || null,
      subject.materialUpdatedAt || subject.createdAt, null));
  }
  return validateSyncScope({
    subject,
    versions: versions.sort((a, b) => a.version - b.version),
    attempts: attempts.sort((a, b) => a.createdAt.localeCompare(b.createdAt))
  }, learnerId, subjectId);
}

// Apply an explicitly reviewed snapshot only if local data still matches the review.
export async function restoreSyncScope(learnerId, subjectId, remote, expectedLocal) {
  const incoming = await validateSyncScope(remote, learnerId, subjectId);
  const expected = await validateSyncScope(expectedLocal, learnerId, subjectId);
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const byVersion = entries => new Map(entries.map(entry => [entry.version, entry]));
  const byId = entries => new Map(entries.map(entry => [entry.id, entry]));
  const remoteVersions = byVersion(incoming.versions);
  const remoteAttempts = byId(incoming.attempts);
  if (expected.versions.some(entry => !same(remoteVersions.get(entry.version), entry)) ||
      expected.attempts.some(entry => !same(remoteAttempts.get(entry.id), entry))) {
    throw new Error('Remote snapshot would discard or rewrite local history');
  }
  // Compare raw records inside the write transaction with a coherent reviewed baseline.
  const db = await openDb();
  try {
    await new Promise((resolve, reject) => {
      const tx = db.transaction(BACKUP_STORES, 'readwrite');
      let failure;
      tx.oncomplete = resolve;
      tx.onabort = () => reject(failure || tx.error || new Error('Snapshot restore aborted'));
      const subjects = tx.objectStore('subjects');
      const materials = tx.objectStore('materials');
      const attempts = tx.objectStore('attempts');
      const scope = scopedKey(learnerId, subjectId);
      const requests = [tx.objectStore('learners').get(learnerId), subjects.get(subjectId),
        materials.index('scope').getAll(scope), attempts.index('scope').getAll(scope)];
      let remaining = requests.length;
      for (const request of requests) request.onsuccess = () => {
        if (--remaining) return;
        try {
          const [learner, subject, history, records] = requests.map(item => item.result);
          if (!learner) throw new Error('Local learner missing');
          ensureOwner(subject, learnerId);
          const catalog = validateCatalog(subject.concepts, subject.questions);
          const current = {id: subject.id, learnerId, name: subject.name, material: subject.material,
            materialVersion: subject.materialVersion || 0, materialSource: subject.materialSource || null,
            createdAt: subject.createdAt, ...catalog, materialHistoryMigrated: true};
          const versions = history.map(({version, content, source, contentHash, parserStatus, createdAt}) =>
            ({version, content, source, contentHash, parserStatus, createdAt}));
          if (current.materialVersion && !versions.some(entry => entry.version === current.materialVersion)) {
            versions.push({version: current.materialVersion, content: current.material, source: current.materialSource,
              contentHash: null, parserStatus: 'confirmed', createdAt: subject.materialUpdatedAt || subject.createdAt});
          }
          const currentAttempts = records.map(entry => ({...validateAttempt(entry), id: entry.id,
            learnerId: entry.learnerId, subjectId: entry.subjectId, scope: entry.scope,
            createdAt: entry.createdAt, materialVersion: entry.materialVersion}));
          const equalMap = (a, b) => a.size === b.size && [...a].every(([key, value]) => same(value, b.get(key)));
          if (!same(current, expected.subject) || !equalMap(byVersion(versions), byVersion(expected.versions)) ||
              !equalMap(byId(currentAttempts), byId(expected.attempts))) throw new Error('Local snapshot changed; review again');
          subjects.put(incoming.subject);
          const existingVersions = byVersion(history);
          const existingAttempts = byId(records);
          for (const entry of incoming.versions) if (!existingVersions.has(entry.version)) {
            materials.add(versionRecord(incoming.subject, entry.version, entry.content, entry.source, entry.createdAt, entry.contentHash));
          }
          for (const entry of incoming.attempts) if (!existingAttempts.has(entry.id)) attempts.add(entry);
        } catch (error) { failure = error; tx.abort(); }
      };
    });
  } finally { db.close(); }
}

// Import a reviewed cloud scope without merging identities from unrelated households.
export async function bootstrapSyncScope(householdId, learnerId, learnerName, subjectId, payload) {
  if (typeof householdId !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(householdId)) {
    throw new Error('Invalid household identity');
  }
  const incoming = await validateSyncScope(payload, learnerId, subjectId);
  const name = normalizeName(learnerName, '學習者名稱');
  await transaction(BACKUP_STORES, 'readwrite', tx => {
    const learners = tx.objectStore('learners');
    const request = learners.get(learnerId);
    request.onsuccess = () => {
      const existing = request.result;
      if (existing && existing.cloudHouseholdId !== householdId) {
        tx.abort();
        return;
      }
      if (!existing) learners.add({id: learnerId, name, createdAt: new Date().toISOString(), cloudHouseholdId: householdId});
      const latest = incoming.versions.find(entry => entry.version === incoming.subject.materialVersion);
      tx.objectStore('subjects').add({...incoming.subject, ...(latest ? {materialUpdatedAt: latest.createdAt} : {})});
      for (const entry of incoming.versions) {
        tx.objectStore('materials').add(versionRecord(incoming.subject, entry.version, entry.content, entry.source, entry.createdAt, entry.contentHash));
      }
      for (const attempt of incoming.attempts) tx.objectStore('attempts').add(attempt);
    };
  });
}
