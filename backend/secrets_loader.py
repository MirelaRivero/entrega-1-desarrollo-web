import os, json
from pathlib import Path
import httpx

def load_secrets(service: str) -> list[str]:
    addr = os.getenv("VAULT_ADDR", "http://127.0.0.1:8200").rstrip("/")
    creds_dir = Path(os.getenv("VAULT_CREDS_DIR",
                Path(__file__).resolve().parent.parent / "vault" / "creds"))
    creds_file = creds_dir / f"{service}.json"
    if not creds_file.exists():
        raise RuntimeError(f"[SECRETS] No existe {creds_file}. Levanta Vault y ejecuta vault-init.")
    creds = json.loads(creds_file.read_text())
    try:
        login = httpx.post(f"{addr}/v1/auth/approle/login", timeout=5,
                           json={"role_id": creds["role_id"], "secret_id": creds["secret_id"]})
    except httpx.RequestError:
        raise RuntimeError(f"[SECRETS] Vault no disponible en {addr}")
    if login.status_code != 200:
        raise RuntimeError(f"[SECRETS] Login AppRole de '{service}' rechazado (HTTP {login.status_code})")
    headers = {"X-Vault-Token": login.json()["auth"]["client_token"]}
    res = httpx.get(f"{addr}/v1/secret/data/apicola/{service}", headers=headers, timeout=5)
    if res.status_code != 200:
        raise RuntimeError(f"[SECRETS] No se pudo leer apicola/{service} (HTTP {res.status_code})")
    data = res.json()["data"]["data"]
    httpx.post(f"{addr}/v1/auth/token/revoke-self", headers=headers, timeout=5)
    for k, v in data.items():
        os.environ[k] = str(v)
    nombres = sorted(data)
    print(f"[SECRETS] '{service}': {len(nombres)} secretos cargados -> {', '.join(nombres)}", flush=True)
    return nombres