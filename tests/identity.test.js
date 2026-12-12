import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash, generateKeyPairSync, sign } from 'node:crypto';
import { createIdentityService, sessionDigest } from '../server/identity.js';

const issuer = 'https://issuer.example';
const clientId = 'learnforge-test';
const redirectUri = 'https://learnforge.example/auth/callback';
const keys = generateKeyPairSync('rsa', { modulusLength: 2048 });
const wrongKeys = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...keys.publicKey.export({ format: 'jwk' }), kid: 'test-key', alg: 'RS256', use: 'sig' };
const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');
const json = value => new Response(JSON.stringify(value), { headers: { 'content-type': 'application/json' } });

async function fixture() {
    const queries = [];
    let authorization;
    let consumed = false;
    let changes = {};
    let signingKey = keys.privateKey;
    const fetcher = async (input, options) => {
        const url = new URL(input);
        assert.equal(url.origin, issuer);
        if (url.pathname === '/.well-known/openid-configuration') {
            return json({
                issuer, authorization_endpoint: issuer + '/authorize',
                token_endpoint: issuer + '/token', jwks_uri: issuer + '/jwks',
                response_types_supported: ['code'], subject_types_supported: ['public'],
                id_token_signing_alg_values_supported: ['RS256'],
                token_endpoint_auth_methods_supported: ['client_secret_post'],
                code_challenge_methods_supported: ['S256'],
            });
        }
        if (url.pathname === '/jwks') return json({ keys: [jwk] });
        assert.equal(url.pathname, '/token');
        const form = new URLSearchParams(options.body);
        const challenge = createHash('sha256').update(form.get('code_verifier') ?? '').digest('base64url');
        if (consumed || form.get('code') !== 'test-code' || form.get('redirect_uri') !== redirectUri || challenge !== authorization.url.searchParams.get('code_challenge')) {
            return new Response(JSON.stringify({ error: 'invalid_grant' }), { status: 400, headers: { 'content-type': 'application/json' } });
        }
        consumed = true;
        const now = Math.floor(Date.now() / 1000);
        const payload = { iss: issuer, sub: 'synthetic-account', aud: clientId, iat: now, exp: now + 300, nonce: authorization.transaction.nonce, ...changes };
        const unsigned = encode({ alg: 'RS256', kid: jwk.kid }) + '.' + encode(payload);
        const jwt = unsigned + '.' + sign('RSA-SHA256', Buffer.from(unsigned), signingKey).toString('base64url');
        return json({ access_token: 'synthetic-access', token_type: 'Bearer', id_token: jwt });
    };
    const service = await createIdentityService({ issuer, clientId, clientSecret: 'synthetic-secret', redirectUri, pool: { async query(...args) { queries.push(args); } }, fetcher });
    authorization = await service.begin();
    const callback = redirectUri + '?code=test-code&state=' + encodeURIComponent(authorization.transaction.state);
    return { service, authorization, callback, queries, change(value) { changes = value; }, wrongSignature() { signingKey = wrongKeys.privateKey; } };
}

test('OIDC signed identity issues only an opaque session digest and rejects a reused authorization code', async () => {
    const { service, authorization, callback, queries } = await fixture();
    assert.equal(authorization.url.searchParams.get('code_challenge_method'), 'S256');
    assert.equal(authorization.url.searchParams.get('nonce'), authorization.transaction.nonce);
    const token = await service.finish(callback, authorization.transaction);
    assert.match(token, /^[A-Za-z0-9_-]{43}$/);
    assert.deepEqual(queries, [['SELECT learnforge.rotate_session($1, $2, $3, $4)', [issuer, 'synthetic-account', sessionDigest(token), null]]]);
    await assert.rejects(service.finish(callback, authorization.transaction));
    assert.equal(queries.length, 1);
});

test('OIDC rejects forged signature and incorrect issuer, audience, nonce or expiry', async () => {
    for (const change of [{ iss: 'https://other.example' }, { aud: 'wrong-client' }, { nonce: 'wrong-nonce' }, { exp: 1 }, null]) {
        const f = await fixture();
        if (change) f.change(change); else f.wrongSignature();
        await assert.rejects(f.service.finish(f.callback, f.authorization.transaction));
        assert.deepEqual(f.queries, []);
    }
});

test('OIDC rejects wrong state, PKCE verifier and callback origin', async () => {
    for (const kind of ['state', 'verifier', 'origin']) {
        const f = await fixture();
        let callback = f.callback;
        const transaction = { ...f.authorization.transaction };
        if (kind === 'state') transaction.state = 'incorrect';
        if (kind === 'verifier') transaction.verifier = 'x'.repeat(43);
        if (kind === 'origin') callback = callback.replace('learnforge.example', 'other.example');
        await assert.rejects(f.service.finish(callback, transaction));
        assert.deepEqual(f.queries, []);
    }
});
