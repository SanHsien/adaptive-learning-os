import { validateSyncScope, FULL_BACKUP_MAX_BYTES } from './backup-validation.js';

const uuid = value => typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
const revision = value => Number.isSafeInteger(value) && value >= 0;

// One explicitly selected server scope per instance. No persistent cloud cache.
export function createCloudSync({ householdId, learnerId, subjectId }, fetcher = globalThis.fetch, expectedSession = null) {
  if (![householdId, learnerId, subjectId].every(uuid)) throw new Error('Invalid scope identity');
  const path = '/api/households/' + householdId + '/learners/' + learnerId + '/subjects/' + subjectId + '/data';
  let base = null;
  let pending = null;
  let busy = false;
  let sessionToken = null;

  function clear() {
    base = null;
    pending = null;
    sessionToken = null;
  }

  async function exclusive(action) {
    if (busy) throw new Error('Synchronization already in progress');
    busy = true;
    try { return await action(); } finally { busy = false; }
  }

  async function request(url, options = {}) {
    const response = await fetcher(url, { ...options, credentials: 'same-origin', redirect: 'error', cache: 'no-store' });
    if ([401, 403, 404].includes(response.status)) {
      clear();
      return { status: 'access_lost' };
    }
    if (!response.ok && response.status !== 409) throw new Error('Synchronization request failed: ' + response.status);
    return { status: response.status, body: await response.json() };
  }

  async function readSessionToken() {
    const result = await request('/auth/csrf');
    if (result.status === 'access_lost') return null;
    if (result.status !== 200 || typeof result.body?.csrfToken !== 'string' ||
        !/^[A-Za-z0-9_-]{43}$/.test(result.body.csrfToken)) throw new Error('Invalid CSRF token');
    return result.body.csrfToken;
  }

  return {
    snapshot() {
      return exclusive(async () => {
        if (pending) throw new Error('Resolve pending operation before refreshing');
        clear();
        const token = await readSessionToken();
        if (!token || (expectedSession !== null && token !== expectedSession)) return { status: 'access_lost' };
        const result = await request(path);
        if (result.status === 'access_lost') return result;
        const { epoch, revision: current, payload } = result.body;
        if (result.status !== 200 || !uuid(epoch) || !revision(current) || (payload === null && current !== 0)) {
          throw new Error('Invalid server snapshot');
        }
        const data = payload === null ? null : await validateSyncScope(payload, learnerId, subjectId);
        const currentToken = await readSessionToken();
        if (!currentToken) return { status: 'access_lost' };
        if (currentToken !== token) {
          clear();
          return { status: 'access_lost' };
        }
        sessionToken = token;
        base = { epoch, revision: current };
        return { status: 'ok', epoch, revision: current, payload: data };
      });
    },
    prepare(payload) {
      return exclusive(async () => {
        if (!base || pending) throw new Error('Snapshot required or operation already pending');
        const canonical = await validateSyncScope(payload, learnerId, subjectId);
        const body = JSON.stringify({ epoch: base.epoch, baseRevision: base.revision,
          operationId: globalThis.crypto.randomUUID(), payload: canonical });
        if (new TextEncoder().encode(body).length > FULL_BACKUP_MAX_BYTES) throw new Error('Synchronization exceeds size limit');
        pending = body;
        return JSON.parse(body);
      });
    },
    submit() {
      return exclusive(async () => {
        if (!pending) throw new Error('No approved operation');
        const token = await readSessionToken();
        if (!token || token !== sessionToken) {
          clear();
          return { status: 'access_lost' };
        }
        const result = await request(path, { method: 'POST', headers: { 'Content-Type': 'application/json',
          'X-CSRF-Token': sessionToken }, body: pending });
        if (result.status === 'access_lost') return result;
        const currentToken = await readSessionToken();
        if (!currentToken || currentToken !== sessionToken) {
          clear();
          return { status: 'access_lost' };
        }
        const outcome = result.body;
        if (result.status === 200 && outcome.status === 'ok' && revision(outcome.revision)) {
          clear();
          return { status: 'ok', revision: outcome.revision };
        }
        if (result.status === 409 && ['conflict', 'immutable_history', 'operation_mismatch', 'resnapshot_required'].includes(outcome.status)) {
          if (['conflict', 'immutable_history'].includes(outcome.status) && !revision(outcome.revision)) {
            throw new Error('Invalid synchronization revision');
          }
          const proposal = JSON.parse(pending).payload;
          const remote = outcome.status === 'conflict' && outcome.payload !== null
            ? await validateSyncScope(outcome.payload, learnerId, subjectId) : null;
          clear();
          return { status: outcome.status, proposal, remote, revision: outcome.revision };
        }
        throw new Error('Invalid synchronization result');
      });
    },
    discard() {
      if (busy) throw new Error('Synchronization already in progress');
      clear();
    }
  };
}
