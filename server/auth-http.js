import { prepareFullBackup, FULL_BACKUP_MAX_BYTES, validateSyncScope } from '../src/backup-validation.js';
import { randomBytes, createHmac, timingSafeEqual } from 'node:crypto';
import { sessionDigest } from './identity.js';

const SESSION = '__Host-learnforge-session';
const LOGIN = '__Host-learnforge-login';
const TTL = 300;
const cookie = (name, value, age) => `${name}=${value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=${age}`;
const token = () => randomBytes(32).toString('base64url');
function readCookie(req, name) {
    const matches = (req.headers.cookie ?? '').split(';').map(x => x.trim()).filter(x => x.startsWith(`${name}=`));
    const value = matches.length === 1 ? matches[0].slice(name.length + 1) : '';
    return /^[A-Za-z0-9_-]{43}$/.test(value) ? value : null;
}

export function createAuthHandler({ identity, data, origin, csrfSecret, maxPending = 1000 }) {
    if (new URL(origin).origin !== origin || !origin.startsWith('https://') || !Buffer.isBuffer(csrfSecret) || csrfSecret.length < 32) {
        throw new Error('HTTPS origin and a 32-byte CSRF secret are required');
    }
    const pending = new Map();
    const csrf = session => createHmac('sha256', csrfSecret).update(session).digest('base64url');
    const send = (res, status, body = '') => { res.statusCode = status; res.end(body); };
    return async (req, res) => {
        res.setHeader('Cache-Control', 'no-store');
        res.setHeader('Referrer-Policy', 'no-referrer');
        res.setHeader('X-Content-Type-Options', 'nosniff');
        try {
            const url = new URL(req.url, origin);
            if (url.origin !== origin) return send(res, 400);
            const session = readCookie(req, SESSION);
            if (req.method === 'GET' && url.pathname === '/auth/login') {
                for (const [id, entry] of pending) if (entry.expires <= Date.now()) pending.delete(id);
                if (pending.size >= maxPending) return send(res, 503);
                let predecessor = session;
                if (session) {
                    try { if (!await data.read(session)) predecessor = null; }
                    catch { return send(res, 503); }
                }
                if (pending.size >= maxPending) return send(res, 503);
                const id = token();
                const previous = readCookie(req, LOGIN);
                if (previous) pending.delete(previous);
                const entry = { expires: Date.now() + TTL * 1000, predecessor, browserSession: session };
                pending.set(id, entry);
                try { Object.assign(entry, await identity.begin()); } catch (error) { pending.delete(id); throw error; }
                res.setHeader('Set-Cookie', cookie(LOGIN, id, TTL));
                res.setHeader('Location', entry.url.href);
                return send(res, 303);
            }
            if (req.method === 'GET' && url.pathname === '/auth/callback') {
                const id = readCookie(req, LOGIN);
                const entry = pending.get(id);
                pending.delete(id);
                res.setHeader('Set-Cookie', cookie(LOGIN, '', 0));
                if (!entry?.transaction || entry.expires <= Date.now()) return send(res, 400);
                if (session !== entry.browserSession) return send(res, 400);
                const fresh = await identity.finish(url.href, entry.transaction, entry.predecessor);
                sessionDigest(fresh);
                res.setHeader('Set-Cookie', [cookie(LOGIN, '', 0), cookie(SESSION, fresh, 28800)]);
                res.setHeader('Location', '/?mode=cloud');
                return send(res, 303);
            }
            if (req.method === 'GET' && url.pathname === '/api/learning-scope') {
                if (!session) return send(res, 401);
                let scope;
                try { scope = await data.read(session); } catch { return send(res, 503); }
                if (!scope) return send(res, 401);
                res.setHeader('Content-Type', 'application/json');
                return send(res, 200, JSON.stringify(scope));
            }
            if (req.method === 'GET' && url.pathname === '/api/account') {
                if (!session) return send(res, 401);
                if (url.search) return send(res, 400);
                let account;
                try { account = await data.readAccount(session); } catch { return send(res, 503); }
                if (!account) return send(res, 401);
                res.setHeader('Content-Type', 'application/json');
                return send(res, 200, JSON.stringify(account));
            }
            if (req.method === 'GET' && url.pathname === '/auth/csrf') {
                if (!session) return send(res, 401);
                try { if (!await data.read(session)) return send(res, 401); } catch { return send(res, 503); }
                if (!session) return send(res, 401);
                res.setHeader('Content-Type', 'application/json');
                return send(res, 200, JSON.stringify({ csrfToken: csrf(session) }));
            }
            const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
            const scopePath = /^\/api\/households\/([^/]+)\/learners\/([^/]+)\/subjects\/([^/]+)\/data$/.exec(url.pathname);
            if (req.method === 'GET' && scopePath) {
                if (!session) return send(res, 401);
                if (url.search || !scopePath.slice(1).every(id => uuid.test(id))) return send(res, 400);
                let result;
                try { result = await data.readScope(session, ...scopePath.slice(1)); }
                catch { return send(res, 503); }
                if (result?.status === 'unauthenticated') return send(res, 401);
                if (result?.status === 'not_found') return send(res, 404);
                if (result?.status !== 'ok') return send(res, 503);
                res.setHeader('Content-Type', 'application/json');
                return send(res, 200, JSON.stringify({ payload: result.payload, revision: result.revision, epoch: result.epoch }));
            }
            if (req.method === 'DELETE' && scopePath) {
                if (!session) return send(res, 401);
                const supplied = req.headers['x-csrf-token'];
                if (req.headers.origin !== origin || typeof supplied !== 'string' ||
                    !/^[A-Za-z0-9_-]{43}$/.test(supplied) ||
                    !timingSafeEqual(Buffer.from(supplied), Buffer.from(csrf(session)))) return send(res, 403);
                if (url.search || !scopePath.slice(1).every(id => uuid.test(id))) return send(res, 400);
                if (req.headers['content-type']?.split(';')[0].trim().toLowerCase() !== 'application/json') return send(res, 415);
                const chunks = [];
                let size = 0;
                for await (const chunk of req) {
                    size += Buffer.byteLength(chunk);
                    if (size > 1024) return send(res, 413);
                    chunks.push(Buffer.from(chunk));
                }
                let body;
                try {
                    body = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks)));
                    if (!body || typeof body !== 'object' || Array.isArray(body) ||
                        Object.keys(body).length !== 1 || !Number.isSafeInteger(body.expectedRevision) ||
                        body.expectedRevision < 0) return send(res, 400);
                } catch { return send(res, 400); }
                let result;
                try {
                    result = await data.deleteSubject(session, ...scopePath.slice(1).map(id => id.toLowerCase()), body.expectedRevision);
                } catch { return send(res, 503); }
                if (result?.status === 'unauthenticated') return send(res, 401);
                if (result?.status === 'not_found') return send(res, 404);
                if (result?.status === 'invalid') return send(res, 400);
                if (result?.status === 'deleted') return send(res, 204);
                if (result?.status !== 'conflict' || !Number.isSafeInteger(result.revision) || result.revision < 0)
                    return send(res, 503);
                res.setHeader('Content-Type', 'application/json');
                return send(res, 409, JSON.stringify({ status: 'conflict', revision: result.revision }));
            }
            if (req.method === 'POST' && scopePath) {
                if (!session) return send(res, 401);
                const supplied = req.headers['x-csrf-token'];
                if (req.headers.origin !== origin || typeof supplied !== 'string' ||
                    !/^[A-Za-z0-9_-]{43}$/.test(supplied) ||
                    !timingSafeEqual(Buffer.from(supplied), Buffer.from(csrf(session)))) return send(res, 403);
                if (url.search || !scopePath.slice(1).every(id => uuid.test(id))) return send(res, 400);
                if (req.headers['content-type']?.split(';')[0].trim().toLowerCase() !== 'application/json') return send(res, 415);
                const ids = scopePath.slice(1).map(id => id.toLowerCase());
                try {
                    const scope = await data.readScope(session, ...ids);
                    if (scope?.status === 'unauthenticated') return send(res, 401);
                    if (scope?.status === 'not_found') return send(res, 404);
                    if (scope?.status !== 'ok') return send(res, 503);
                } catch { return send(res, 503); }
                const chunks = [];
                let size = 0;
                for await (const chunk of req) {
                    size += Buffer.byteLength(chunk);
                    if (size > FULL_BACKUP_MAX_BYTES) return send(res, 413);
                    chunks.push(Buffer.from(chunk));
                }
                let body, payload;
                try {
                    body = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks)));
                    if (!body || typeof body !== 'object' || Array.isArray(body) ||
                        Object.keys(body).length !== 4 || typeof body.epoch !== 'string' || !uuid.test(body.epoch) ||
                        typeof body.operationId !== 'string' ||
                        !uuid.test(body.operationId) || !Number.isSafeInteger(body.baseRevision) || body.baseRevision < 0) return send(res, 400);
                    payload = await validateSyncScope(body.payload, ids[1], ids[2]);
                } catch { return send(res, 400); }
                let result;
                try { result = await data.syncScope(session, ...ids, body.epoch.toLowerCase(), body.operationId.toLowerCase(), body.baseRevision, payload); }
                catch { return send(res, 503); }
                if (result?.status === 'unauthenticated') return send(res, 401);
                if (result?.status === 'not_found') return send(res, 404);
                if (result?.status === 'invalid') return send(res, 400);
                const status = result?.status === 'ok' ? 200 :
                    ['conflict', 'immutable_history', 'operation_mismatch', 'resnapshot_required'].includes(result?.status) ? 409 : 503;
                if (status === 503) return send(res, status);
                res.setHeader('Content-Type', 'application/json');
                return send(res, status, JSON.stringify(result));
            }
            const learnerPath = /^\/api\/households\/([^/]+)\/learners$/.exec(url.pathname);
            const subjectPath = /^\/api\/households\/([^/]+)\/learners\/([^/]+)\/subjects$/.exec(url.pathname);
            const importPath = /^\/api\/households\/([^/]+)\/import$/.exec(url.pathname);
            const invitePath = /^\/api\/households\/([^/]+)\/invitations$/.exec(url.pathname);
            const acceptPath = /^\/api\/invitations\/([^/]+)\/accept$/.exec(url.pathname);
            const cancelPath = /^\/api\/invitations\/([^/]+)\/cancel$/.exec(url.pathname);
            const assignmentPath = /^\/api\/households\/([^/]+)\/members\/([^/]+)\/learners\/([^/]+)\/(assign|unassign)$/.exec(url.pathname);
            if (req.method === 'POST' && (url.pathname === '/api/households' || learnerPath || subjectPath || invitePath || acceptPath || cancelPath || assignmentPath || importPath)) {
                if (!session) return send(res, 401);
                const supplied = req.headers['x-csrf-token'];
                if (req.headers.origin !== origin || typeof supplied !== 'string' ||
                    !/^[A-Za-z0-9_-]{43}$/.test(supplied) ||
                    !timingSafeEqual(Buffer.from(supplied), Buffer.from(csrf(session)))) return send(res, 403);
                const selector = learnerPath || subjectPath || invitePath || acceptPath || cancelPath || assignmentPath || importPath;
                if (url.search || (selector && !uuid.test(selector[1])) || (subjectPath && !uuid.test(subjectPath[2])) || (assignmentPath && (!uuid.test(assignmentPath[2]) || !uuid.test(assignmentPath[3])))) return send(res, 400);
                if (importPath) {
                    if (req.headers['content-type']?.split(';')[0].trim() !== 'application/json') return send(res, 415);
                    try {
                        const account = await data.readAccount(session);
                        if (!account) return send(res, 401);
                        if (!account.households.some(home => home.id === importPath[1].toLowerCase() && home.role === 'owner')) return send(res, 403);
                    } catch { return send(res, 503); }
                    const chunks = [];
                    let size = 0;
                    for await (const chunk of req) {
                        size += Buffer.byteLength(chunk);
                        if (size > FULL_BACKUP_MAX_BYTES) return send(res, 413);
                        chunks.push(Buffer.from(chunk));
                    }
                    let groups;
                    try { groups = await prepareFullBackup(JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(Buffer.concat(chunks)))); }
                    catch { return send(res, 400); }
                    let result;
                    try { result = await data.importHousehold(session, importPath[1], groups); }
                    catch { return send(res, 503); }
                    if (result?.status === 'unauthenticated') return send(res, 401);
                    if (result?.status === 'forbidden') return send(res, 403);
                    if (result?.status !== 'created' || !Array.isArray(result.groups)) return send(res, 503);
                    res.setHeader('Content-Type', 'application/json');
                    return send(res, 201, JSON.stringify({groups: result.groups}));
                }
                let body;
                if (invitePath) {
                    if (req.headers['content-type']?.split(';')[0].trim() !== 'application/json') return send(res, 415);
                    const chunks = [];
                    let size = 0;
                    for await (const chunk of req) {
                        size += Buffer.byteLength(chunk);
                        if (size > 4096) return send(res, 413);
                        chunks.push(Buffer.from(chunk));
                    }
                    try { body = JSON.parse(Buffer.concat(chunks).toString('utf8')); }
                    catch { return send(res, 400); }
                    if (!body || typeof body !== 'object' || Array.isArray(body) ||
                        Object.keys(body).length !== 3 || typeof body.accountId !== 'string' ||
                        typeof body.learnerId !== 'string' || !uuid.test(body.accountId) || !uuid.test(body.learnerId) ||
                        !['guardian', 'learner'].includes(body.role)) return send(res, 400);
                }
                let result;
                try {
                    if (!await data.read(session)) return send(res, 401);
                    if (learnerPath) result = await data.createLearner(session, learnerPath[1]);
                    else if (subjectPath) result = await data.createSubject(session, subjectPath[1], subjectPath[2]);
                    else if (invitePath) result = await data.inviteMember(session, invitePath[1], body.accountId, body.role, body.learnerId);
                    else if (acceptPath) result = await data.acceptInvitation(session, acceptPath[1]);
                    else if (assignmentPath) result = await data.setGuardianAssignment(session, assignmentPath[1],
                        assignmentPath[2], assignmentPath[3], assignmentPath[4] === 'assign');
                    else if (cancelPath) result = await data.cancelInvitation(session, cancelPath[1]);
                    else result = await data.createHousehold(session);
                } catch { return send(res, 503); }
                if (result === 'unauthenticated') return send(res, 401);
                if (!result || result === 'forbidden') return send(res, 403);
                if (acceptPath) return result === 'created' ? send(res, 204) : send(res, 503);
                if (assignmentPath) return result === (assignmentPath[4] === 'assign' ? 'created' : 'revoked') ? send(res, 204) : send(res, 503);
                if (cancelPath) return result === 'cancelled' ? send(res, 204) : send(res, 503);
                if (typeof result !== 'string' || !uuid.test(result)) return send(res, 503);
                res.setHeader('Content-Type', 'application/json');
                return send(res, 201, JSON.stringify({ id: result }));
            }
            // IDs are target selectors only; the database derives the actor from the session.
            const revokePath = /^\/api\/households\/([0-9a-f-]{36})\/members\/([0-9a-f-]{36})\/revoke$/i.exec(url.pathname);
            if (req.method === 'POST' && revokePath) {
                if (!session) return send(res, 401);
                const supplied = req.headers['x-csrf-token'];
                const expected = csrf(session);
                if (req.headers.origin !== origin || typeof supplied !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(supplied) || !timingSafeEqual(Buffer.from(supplied), Buffer.from(expected))) return send(res, 403);
                const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
                if (url.search || !uuid.test(revokePath[1]) || !uuid.test(revokePath[2])) return send(res, 400);
                let result;
                try { result = await data.revokeMembership(session, revokePath[1], revokePath[2]); }
                catch { return send(res, 503); }
                if (result === 'revoked') return send(res, 204);
                if (result === 'unauthenticated') return send(res, 401);
                if (result === 'forbidden') return send(res, 403);
                return send(res, 503);
            }
            if (req.method === 'POST' && url.pathname === '/auth/logout') {
                if (!session) return send(res, 401);
                const supplied = req.headers['x-csrf-token'];
                const expected = csrf(session);
                if (req.headers.origin !== origin || typeof supplied !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(supplied) || !timingSafeEqual(Buffer.from(supplied), Buffer.from(expected))) return send(res, 403);
                await identity.revoke(session);
                res.setHeader('Set-Cookie', cookie(SESSION, '', 0));
                return send(res, 204);
            }
            return send(res, 404);
        } catch {
            return send(res, 400);
        }
    };
}
