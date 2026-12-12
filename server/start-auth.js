import { createServer } from 'node:http';
import pg from 'pg';
import { createIdentityService } from './identity.js';
import { createAuthHandler } from './auth-http.js';
import { createDataAccess } from './data-access.js';

const required = name => {
    const value = process.env[name];
    if (!value) throw new Error(`Missing ${name}`);
    return value;
};

async function main() {
    const origin = required('LEARNFORGE_ORIGIN');
    const secret = required('LEARNFORGE_CSRF_SECRET');
    if (!/^[0-9a-f]{64}$/i.test(secret)) throw new Error('CSRF secret must be 32 random bytes in hexadecimal');
    const port = Number(process.env.LEARNFORGE_AUTH_PORT ?? 8788);
    if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid auth port');
    const appUrl = required('LEARNFORGE_APP_DATABASE_URL');
    const pool = new pg.Pool({ connectionString: required('LEARNFORGE_IDENTITY_DATABASE_URL'), max: 5, connectionTimeoutMillis: 5000, statement_timeout: 10000 });
    const appPool = new pg.Pool({ connectionString: appUrl, max: 5, connectionTimeoutMillis: 5000, statement_timeout: 10000 });
    appPool.on('error', () => console.error('Application database connection failed'));
    pool.on('error', () => console.error('Identity database connection failed'));
    try {
        const identity = await createIdentityService({
            issuer: required('LEARNFORGE_OIDC_ISSUER'),
            clientId: required('LEARNFORGE_OIDC_CLIENT_ID'),
            clientSecret: required('LEARNFORGE_OIDC_CLIENT_SECRET'),
            redirectUri: new URL('/auth/callback', origin).href,
            pool,
        });
        const handler = createAuthHandler({ identity, data: createDataAccess(appPool), origin, csrfSecret: Buffer.from(secret, 'hex') });
        const server = createServer(handler);
        server.requestTimeout = 15000;
        server.headersTimeout = 10000;
        await new Promise((resolve, reject) => {
            server.once('error', reject);
            server.listen(port, '127.0.0.1', resolve);
        });
        const shutdown = () => server.close(() => { void Promise.all([pool.end(), appPool.end()]); });
        process.once('SIGINT', shutdown);
        process.once('SIGTERM', shutdown);
        console.log(`LearnForge identity service listening on loopback port ${port}`);
    } catch (error) {
        await Promise.all([pool.end(), appPool.end()]);
        throw error;
    }
}

main().catch(() => {
    console.error('LearnForge identity service startup failed; check configuration and provider connectivity');
    process.exitCode = 1;
});
