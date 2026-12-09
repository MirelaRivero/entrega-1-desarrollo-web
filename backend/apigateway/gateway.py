import os
import re
import httpx
import uuid
import time
from collections import defaultdict, deque
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from secrets_loader import load_secrets

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
load_secrets("gateway")

CORR_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")
app = FastAPI(title="Local API Gateway - Apícola Dorada")

ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080").split(",") if o.strip()
]

# Configuracion de cors
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Correlation-ID"],
    expose_headers=["X-Correlation-ID"],
)

security = HTTPBearer(auto_error=False)

# urls de microservicios
AUTH_SERVICE_URL = os.getenv("AUTH_SERVICE_URL", "http://127.0.0.1:9001")
INVENTORY_SERVICE_URL = os.getenv("INVENTORY_SERVICE_URL", "http://127.0.0.1:9002")
ORDERS_SERVICE_URL = os.getenv("ORDERS_SERVICE_URL", "http://127.0.0.1:9003")
GRAPHQL_SERVICE_URL = os.getenv("GRAPHQL_SERVICE_URL", "http://127.0.0.1:9004")
PAYMENTS_SERVICE_URL = os.getenv("PAYMENTS_SERVICE_URL", "http://127.0.0.1:9005")

AUTH_INTROSPECTION_SECRET = os.getenv("AUTH_INTROSPECTION_SECRET")
GATEWAY_BACKEND_SECRET = os.getenv("GATEWAY_BACKEND_SECRET")

if not AUTH_INTROSPECTION_SECRET or not GATEWAY_BACKEND_SECRET:
    raise RuntimeError("Faltan AUTH_INTROSPECTION_SECRET o GATEWAY_BACKEND_SECRET en .env")

# Rate limiting simple por IP (60 requests cada 60 segundos)
RATE_LIMIT_MAX = int(os.getenv("RATE_LIMIT_MAX", "60"))
RATE_LIMIT_WINDOW = 60
REQUEST_LOG = defaultdict(deque)

def check_rate_limit(client_ip: str):
    now = time.monotonic()
    ventana = REQUEST_LOG[client_ip]
    while ventana and now - ventana[0] > RATE_LIMIT_WINDOW:
        ventana.popleft()
    if len(ventana) >= RATE_LIMIT_MAX:
        raise HTTPException(status_code=429, detail="Demasiadas solicitudes al API Gateway; intenta en unos segundos.")
    ventana.append(now)

ALLOWED_ROUTES = [
    ("GET", "inventory", re.compile(r"^products$"), "public"),
    ("GET", "inventory", re.compile(r"^products/\d+$"), "public"),
    ("GET", "orders", re.compile(r"orders"), "authenticated"),
    ("POST", "inventory", re.compile(r"^products$"), "admin"),
    ("POST", "auth", re.compile(r"^login$"), "public"),
    ("POST", "auth", re.compile(r"^register$"), "public"),
    ("POST", "auth", re.compile(r"^logout$"), "authenticated"),
    ("POST", "auth", re.compile(r"^admin/users$"), "admin"),
    ("POST", "orders", re.compile(r"^orders$"), "authenticated"),
    ("POST", "orders", re.compile(r"orders/[A-Za-z0-9\-]+/cancel"), "authenticated"),
    ("GET", "orders", re.compile(r"^orders/[A-Za-z0-9\-]+$"), "authenticated"),
    ("PATCH", "orders", re.compile(r"^orders/[A-Za-z0-9\-]+/status$"), "admin"),
    ("GET", "payments", re.compile(r"^transactions/[A-Za-z0-9\-]+$"), "authenticated"),
    ("POST", "graphql", re.compile(r"^graphql$"), "authenticated"),
]



def match_route_policy(method: str, service: str, path: str) -> Optional[str]:
    if ".." in path or path.startswith("/"):
        return None
    for allowed_method, allowed_service, pattern, policy in ALLOWED_ROUTES:
        if method == allowed_method and service == allowed_service and pattern.fullmatch(path):
            return policy
    return None

async def authenticate_client(credentials: Optional[HTTPAuthorizationCredentials]):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Bearer token requerido")

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                f"{AUTH_SERVICE_URL}/introspect",
                json={"token": credentials.credentials},
                headers={"X-Gateway-Auth-Secret": AUTH_INTROSPECTION_SECRET}
            )
    except httpx.RequestError:
        raise HTTPException(status_code=502, detail="Error consultando Authentication Service")

    if response.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Authentication Service respondió HTTP {response.status_code}")

    identity = response.json()
    if not identity.get("active", False):
        raise HTTPException(status_code=401, detail="Token inválido o expirado")

    return {
        "user_id": identity.get("user_id"),
        "username": identity.get("username"),
        "roles": identity.get("roles", ["user"])
    }

@app.get("/")
def read_root():
    return {"status": "OK", "service": "API Gateway (FastAPI)"}

#@app.api_route("/api/v1/{service}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@app.get("/api/v1/{service}/{path:path}")
@app.post("/api/v1/{service}/{path:path}")
@app.put("/api/v1/{service}/{path:path}")
@app.patch("/api/v1/{service}/{path:path}")
@app.delete("/api/v1/{service}/{path:path}")
async def proxy(
    service: str,
    path: str,
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
):
    # Verificar límite de velocidad
    client_ip = request.client.host if request.client else "unknown"
    check_rate_limit(client_ip)

    policy = match_route_policy(request.method, service, path)
    if policy is None:
        raise HTTPException(status_code=403, detail="Ruta o método no permitido por la política del API Gateway")

    if policy == "public":
        auth = {"user_id": "guest", "username": "guest", "roles": ["guest"]}
    else:
        auth = await authenticate_client(credentials)
        if policy == "admin":
            roles = [str(r).lower() for r in auth.get("roles", [])]
            if "admin" not in roles:
                raise HTTPException(status_code=403, detail="Permisos insuficientes: se requiere rol admin")

    service_map = {
        "inventory": INVENTORY_SERVICE_URL,
        "orders": ORDERS_SERVICE_URL,
        "auth": AUTH_SERVICE_URL,
        "graphql": GRAPHQL_SERVICE_URL,
        "payments": PAYMENTS_SERVICE_URL,
    }
    target_url = f"{service_map[service]}/{path}"

    body = await request.body() if request.method not in ["GET", "HEAD"] else None
    roles_str = ",".join(str(r) for r in auth.get("roles", ["user"]))

    # Secretos segmentados por tramo
    headers = {
        "X-Authenticated-User": str(auth.get("username", "guest")),
        "X-Authenticated-Roles": roles_str
    }
    if service == "auth":
        headers["X-Gateway-Auth-Secret"] = AUTH_INTROSPECTION_SECRET
    else:
        headers["X-Gateway-Secret"] = GATEWAY_BACKEND_SECRET

    if request.headers.get("content-type") and body:
        headers["content-type"] = request.headers.get("content-type")
    idem = request.headers.get("idempotency-key")
    if idem:
        headers["Idempotency-Key"] = idem

    corr = request.headers.get("x-correlation-id", "")
    if not CORR_RE.match(corr):
        corr = str(uuid.uuid4())
    headers["X-Correlation-ID"] = corr
    print(f"[GATEWAY] corr={corr} {request.method} {service}/{path} policy={policy}", flush=True)

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.request(
                request.method,
                target_url,
                params=request.query_params,
                content=body,
                headers=headers
            )
    except httpx.RequestError:
        raise HTTPException(status_code=502, detail="Microservicio no disponible")

    return Response(
        content=res.content,
        status_code=res.status_code,
        headers={"content-type": res.headers.get("content-type", "application/json"),
                 "X-Correlation-ID": corr}
    )

if __name__  == "__main__":
    import uvicorn
    port = int(os.getenv("PORT_GATEWAY", 9000))
    uvicorn.run(app, host="0.0.0.0", port=port)

    
