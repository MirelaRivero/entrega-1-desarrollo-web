// Cargador de secretos desde HashiCorp Vault (AppRole + KV v2) - Apícola Dorada.
// Mismo flujo que secrets_loader.py: login AppRole -> leer secret/apicola/<servicio>
// -> copiar a process.env -> revocar token. Nunca imprime valores.
const fs = require('fs');
const path = require('path');

const doFetch = globalThis.fetch
    ? globalThis.fetch.bind(globalThis)
    : (...args) => import('node-fetch').then(({ default: f }) => f(...args));

async function loadSecrets(service) {
    const addr = (process.env.VAULT_ADDR || 'http://127.0.0.1:8200').replace(/\/$/, '');
    const credsDir = process.env.VAULT_CREDS_DIR || path.resolve(__dirname, '..', 'vault', 'creds');
    const credsFile = path.join(credsDir, `${service}.json`);

    if (!fs.existsSync(credsFile)) {
        throw new Error(`[SECRETS] No existe ${credsFile}. Levanta Vault y ejecuta vault-init primero.`);
    }
    const creds = JSON.parse(fs.readFileSync(credsFile, 'utf-8'));

    let login;
    try {
        login = await doFetch(`${addr}/v1/auth/approle/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ role_id: creds.role_id, secret_id: creds.secret_id })
        });
    } catch (err) {
        throw new Error(`[SECRETS] Vault no disponible en ${addr}`);
    }
    if (login.status !== 200) {
        throw new Error(`[SECRETS] Vault rechazó el login AppRole de '${service}' (HTTP ${login.status}). Vuelve a ejecutar vault-init.`);
    }
    const token = (await login.json()).auth.client_token;
    const headers = { 'X-Vault-Token': token };

    const res = await doFetch(`${addr}/v1/secret/data/apicola/${service}`, { headers });
    if (res.status !== 200) {
        throw new Error(`[SECRETS] No se pudo leer secret/apicola/${service} (HTTP ${res.status})`);
    }
    const data = (await res.json()).data.data;
    await doFetch(`${addr}/v1/auth/token/revoke-self`, { method: 'POST', headers });

    for (const [key, value] of Object.entries(data)) {
        process.env[key] = String(value);
    }
    const nombres = Object.keys(data).sort();
    console.log(`[SECRETS] '${service}': ${nombres.length} secretos cargados desde Vault -> ${nombres.join(', ')}`);
    return nombres;
}

module.exports = { loadSecrets };
