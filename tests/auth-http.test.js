import test from 'node:test';
import assert from 'node:assert/strict';
import { createAuthHandler } from '../server/auth-http.js';

const origin = 'https://learnforge.example';
const session = 'a'.repeat(43);
const fresh = 'b'.repeat(43);
const sessionCookie = `__Host-learnforge-session=${session}`;

function fixture() {
    const revoked = [];
    const identity = {
        async begin() { return { url: new URL('https://issuer.example/authorize'), transaction: {} }; },
        async finish(url, transaction, previousSession) {
            if (!new URL(url).searchParams.has('code')) throw new Error('Invalid callback');
            if (previousSession) revoked.push(previousSession);
            return fresh;
        },
        async revoke(value) { revoked.push(value); },
    };
    const handler = createAuthHandler({ identity, data: { async read(value) { return [session, fresh].includes(value) && !revoked.includes(value) ? { learners: [], subjects: [] } : null; } }, origin, csrfSecret: Buffer.alloc(32, 1) });
    async function request(url, headers = {}, method = 'GET') {
        const response = { headers: {}, setHeader(name, value) { this.headers[name] = value; }, end(body) { this.body = body; } };
        await handler({ url, headers, method }, response);
        return response;
    }
    return { request, revoked };
}

test('failed login preserves existing session and consumes transaction', async () => {
    const { request, revoked } = fixture();
    const start = await request('/auth/login', { cookie: sessionCookie });
    assert.equal(start.statusCode, 303);
    const login = start.headers['Set-Cookie'].split(';')[0];
    const headers = { cookie: `${sessionCookie}; ${login}` };
    assert.equal((await request('/auth/callback', headers)).statusCode, 400);
    assert.deepEqual(revoked, []);
    assert.equal((await request('/auth/callback?code=valid', headers)).statusCode, 400);
});

test('successful login rotates session and logout requires origin and CSRF', async () => {
    const { request, revoked } = fixture();
    const start = await request('/auth/login', { cookie: sessionCookie });
    assert.match(start.headers['Set-Cookie'], /Secure; HttpOnly; SameSite=Lax/);
    const login = start.headers['Set-Cookie'].split(';')[0];
    const callback = await request('/auth/callback?code=valid', { cookie: `${sessionCookie}; ${login}` });
    assert.equal(callback.statusCode, 303);
    assert.deepEqual(revoked, [session]);
    const cookie = callback.headers['Set-Cookie'][1].split(';')[0];
    assert.match(cookie, new RegExp(fresh));
    const csrf = JSON.parse((await request('/auth/csrf', { cookie })).body).csrfToken;
    assert.equal((await request('/auth/logout', { cookie, origin: 'https://evil.example', 'x-csrf-token': csrf }, 'POST')).statusCode, 403);
    assert.equal((await request('/auth/logout', { cookie, origin }, 'POST')).statusCode, 403);
    assert.equal((await request('/auth/logout', { cookie, origin, 'x-csrf-token': csrf }, 'POST')).statusCode, 204);
    assert.deepEqual(revoked, [session, fresh]);
});

test('learning scope and CSRF reject unknown, revoked and duplicate sessions', async () => {
    const { request, revoked } = fixture();
    const valid = await request('/api/learning-scope', { cookie: sessionCookie });
    assert.equal(valid.statusCode, 200);
    assert.equal(valid.headers['Cache-Control'], 'no-store');
    assert.deepEqual(JSON.parse(valid.body), { learners: [], subjects: [] });
    for (const cookie of ['', `__Host-learnforge-session=${'x'.repeat(43)}`, `${sessionCookie}; ${sessionCookie}`]) {
        for (const path of ['/api/learning-scope', '/auth/csrf']) {
            assert.equal((await request(path, { cookie })).statusCode, 401);
        }
    }
    revoked.push(session);
    assert.equal((await request('/api/learning-scope', { cookie: sessionCookie })).statusCode, 401);
    assert.equal((await request('/auth/csrf', { cookie: sessionCookie })).statusCode, 401);
});

test('revoked cookie permits a new login but changed cookies reject callbacks', async () => {
    const { request, revoked } = fixture();
    revoked.push(session);
    const start = await request('/auth/login', { cookie: sessionCookie });
    const login = start.headers['Set-Cookie'].split(';')[0];
    const callback = await request('/auth/callback?code=valid', { cookie: login + '; ' + sessionCookie });
    assert.equal(callback.statusCode, 303);
    assert.deepEqual(revoked, [session]);
    const next = await request('/auth/login', { cookie: sessionCookie });
    const nextLogin = next.headers['Set-Cookie'].split(';')[0];
    assert.equal((await request('/auth/callback?code=valid', { cookie: nextLogin })).statusCode, 400);
});
