import * as oidc from 'openid-client';
import { createHash, randomBytes } from 'node:crypto';

export function sessionDigest(token) {
    if (typeof token !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
        throw new TypeError('Invalid session token');
    }
    return createHash('sha256').update(token).digest();
}

export async function createIdentityService({ issuer, clientId, clientSecret, redirectUri, pool, fetcher }) {
    const provider = new URL(issuer);
    const callback = new URL(redirectUri);
    if (provider.protocol !== 'https:' || callback.protocol !== 'https:' || callback.search || callback.hash) {
        throw new Error('HTTPS issuer and callback are required');
    }
    const config = await oidc.discovery(provider, clientId, clientSecret, undefined, fetcher ? { [oidc.customFetch]: fetcher } : undefined);
    oidc.enableNonRepudiationChecks(config);
    return {
        async begin() {
            const verifier = oidc.randomPKCECodeVerifier();
            const state = oidc.randomState();
            const nonce = oidc.randomNonce();
            const url = oidc.buildAuthorizationUrl(config, {
                redirect_uri: callback.href,
                scope: 'openid',
                code_challenge: await oidc.calculatePKCECodeChallenge(verifier),
                code_challenge_method: 'S256',
                state,
                nonce,
            });
            return { url, transaction: { verifier, state, nonce } };
        },
        async finish(currentUrl, transaction, previousSession = null) {
            const actual = new URL(currentUrl);
            if (actual.origin !== callback.origin || actual.pathname !== callback.pathname || actual.hash) {
                throw new Error('Invalid callback URL');
            }
            if (!transaction?.verifier || !transaction.state || !transaction.nonce) {
                throw new Error('Missing login transaction');
            }
            const tokens = await oidc.authorizationCodeGrant(config, actual, {
                pkceCodeVerifier: transaction.verifier,
                expectedState: transaction.state,
                expectedNonce: transaction.nonce,
                idTokenExpected: true,
            });
            const claims = tokens.claims();
            if (!claims?.sub || claims.iss !== config.serverMetadata().issuer) {
                throw new Error('Invalid identity');
            }
            const token = randomBytes(32).toString('base64url');
            await pool.query('SELECT learnforge.rotate_session($1, $2, $3, $4)', [claims.iss, claims.sub, sessionDigest(token), previousSession === null ? null : sessionDigest(previousSession)]);
            return token;
        },
        async revoke(token) {
            await pool.query('SELECT learnforge.revoke_session($1)', [sessionDigest(token)]);
        },
    };
}
