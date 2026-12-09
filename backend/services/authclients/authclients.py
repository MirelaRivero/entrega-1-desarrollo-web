from typing import Optional
from enum import Enum
from datetime import datetime, timedelta, timezone
import secrets
import os
import re
from fastapi import FastAPI, HTTPException, Header
from pymongo import MongoClient
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field, field_validator

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv
from secrets_loader import load_secrets

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
load_secrets("auth")

app = FastAPI(title="Auth & Clients Service")

# Conexion a MongoDB
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_AUTH = os.getenv("DB_AUTH", "apicola_auth")
AUTH_INTROSPECTION_SECRET = os.getenv("AUTH_INTROSPECTION_SECRET")

if not AUTH_INTROSPECTION_SECRET:
    raise RuntimeError("AUTH_INTROSPECTION_SECRET no configurado en .env")

client = MongoClient(MONGO_URI)
db = client[DB_AUTH]
from pymongo.errors import DuplicateKeyError

db.clients.create_index("email", unique=True)

# Configuracion de seguridad
pwd_context = CryptContext(schemes=["bcrypt"],  deprecated="auto")
TOKEN_LIFETIMEMINUTES = int(os.getenv("TOKEN_LIFETIME_MINUTES", "30"))

SESSIONS = {}
FAILED_LOGINS = {}
MAX_ATTEMPTS = 5
LOCK_SECONDS = 300

def _check_lock(key):
    entry = FAILED_LOGINS.get(key)
    if entry and entry["count"] >= MAX_ATTEMPTS:
        if datetime.now(timezone.utc) < entry["until"]:
            raise HTTPException(status_code=429, detail="Demasiados intentos fallidos; intenta más tarde")
        FAILED_LOGINS.pop(key, None)

def _register_failure(key):
    entry = FAILED_LOGINS.setdefault(key, {"count": 0, "until": None})
    entry["count"] += 1
    if entry["count"] >= MAX_ATTEMPTS:
        entry["until"] = datetime.now(timezone.utc) + timedelta(seconds=LOCK_SECONDS)

TEL_RE = re.compile(r"^\+?56\s?9\s?\d{8}$")

def _validar_rut_chileno(rut: str) -> str:
    limpio = rut.strip().replace(".", "").replace("-", "").upper()
    if len(limpio) < 8 or len(limpio) > 9 or not limpio[:-1].isdigit():
        raise ValueError("Formato de RUT inválido (ej. 12.345.678-5)")
    cuerpo, dv = limpio[:-1], limpio[-1]
    suma, mult = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * mult
        mult = 2 if mult == 7 else mult + 1
    resto = 11 - (suma % 11)
    dv_esperado = "0" if resto == 11 else ("K" if resto == 10 else str(resto))
    if dv != dv_esperado:
        raise ValueError("Dígito verificador de RUT inválido")
    return f"{int(cuerpo):,}".replace(",", ".") + f"-{dv}"
class RoleEnum(str, Enum):
    USER = "user"
    ADMIN = "admin"

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    nombre: Optional[str] = None
    rut: Optional[str] = None
    telefono: Optional[str] = None

    @field_validator("rut")
    @classmethod
    def check_rut(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return ""
        return _validar_rut_chileno(v)

    @field_validator("telefono")
    @classmethod
    def check_telefono(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return ""
        tel = v.strip()
        if not TEL_RE.match(tel):
            raise ValueError("Teléfono inválido (debe tener formato +56912345678)")
        return tel

class AdminCreateUserRequest(RegisterRequest):
    roles: list[RoleEnum] = [RoleEnum.USER]

class LoginRequest(BaseModel):
    username: str
    password: str

class IntrospectionRequest(BaseModel):
    token: str

def verify_gateway_secret(x_gateway_auth_secret: str):
    if not x_gateway_auth_secret or not secrets.compare_digest(x_gateway_auth_secret.encode("utf-8"), AUTH_INTROSPECTION_SECRET.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Gateway no autorizado")

def verify_admin_role(x_authenticated_roles: str):
    roles = [r.strip().lower() for r in x_authenticated_roles.split(",") if r.strip()]
    if "admin" not in roles:
        raise HTTPException(status_code=403, detail="Permisos insuficientes: se requiere rol admin")

@app.middleware("http")
async def log_auth(request, call_next):
    corr = request.headers.get("x-correlation-id", "-")
    print(f"[AUTH SERVICE] corr={corr} {request.method} {request.url.path}", flush=True)
    return await call_next(request)

@app.post("/login")
def login(
    request: LoginRequest,
    x_gateway_auth_secret: str = Header(default="")
):
    print(f"\n[AUTH SERVICE] Solicitud de LOGIN recibida para: {request.username}", flush=True)
    verify_gateway_secret(x_gateway_auth_secret)

    identificador = request.username.strip().lower()
    _check_lock(identificador)
    # Busqueda en MongoDB por email o username
    user = db.clients.find_one({"$or": [{"email": identificador}, {"username": identificador}]})
    if user is None or not pwd_context.verify(request.password, user["password"]):
        print(f"[AUTH SERVICE] Fallo de autenticación para: {request.username}", flush=True)
        _register_failure(identificador)
        raise HTTPException(status_code=401, detail="Credenciales inválidas")
    FAILED_LOGINS.pop(identificador, None)

    roles = user.get("roles", [RoleEnum.USER.value])
    # Generacion de token aleatorio seguro
    access_token = secrets.token_urlsafe(32)
    expiration = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_LIFETIMEMINUTES)

    SESSIONS[access_token] = {
        "user_id": str(user["_id"]),
        "username": user["email"],
        "nombre": user.get("nombre", user["email"]),
        "roles": roles,
        "expires_at": expiration 
    }

    print(f"[AUTH SERVICE] Usuario autenticado: {request.username} | Roles: {roles}", flush=True)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": TOKEN_LIFETIMEMINUTES * 60,
        "user": {
            "email": user["email"],
            "nombre": user.get("nombre", ""),
            "rut": user.get("rut", ""),
            "telefono": user.get("telefono", ""),
            "roles": roles
        }
    }

# Endpoint de introspeccion del token
@app.post("/introspect")
def introspect(
    request: IntrospectionRequest,
    x_gateway_auth_secret: str = Header(default="")
):
    print("\n[AUTH SERVICE] Petición de INTROSPECCIÓN (validación de sesión) recibida.", flush=True)
    verify_gateway_secret(x_gateway_auth_secret)

    session = SESSIONS.get(request.token)
    if session is None:
        print("[AUTH SERVICE] Token no encontrado en sesiones activas (active=False).", flush=True)
        return {"active": False}

    expires_at = session.get("expires_at")
    if expires_at and datetime.now(timezone.utc) > expires_at:
        SESSIONS.pop(request.token, None)
        print("[AUTH SERVICE] Token expirado (active=False).", flush=True)
        return {"active": False}

    print(f"[AUTH SERVICE] AUTORIZACIÓN CONCEDIDA: Token activo para usuario '{session['username']}' con roles {session['roles']}", flush=True)
    return {
        "active": True,
        "user_id": session["user_id"],
        "username": session["username"],
        "roles": session["roles"],
        "expires_at": session["expires_at"].isoformat()

    }

@app.post("/logout")
def logout(
    request: IntrospectionRequest,
    x_gateway_auth_secret: str = Header(default="")
):
    verify_gateway_secret(x_gateway_auth_secret)
    removed = SESSIONS.pop(request.token, None)
    print(f"[AUTH SERVICE] Sesión cerrada (token revocado: {removed is not None}).", flush=True)
    return {"status": 200, "message": "Sesión finalizada correctamente"}

@app.post("/register")
def register(
    request: RegisterRequest,
    x_gateway_auth_secret: str = Header(default="")
):
    verify_gateway_secret(x_gateway_auth_secret)
    email_norm = request.email.strip().lower()
    if db.clients.find_one({"email": email_norm}):
        raise HTTPException(status_code=409, detail="El correo electrónico ya se encuentra registrado")

    new_user = {
        "email": email_norm,
        "password": pwd_context.hash(request.password),
        "nombre": request.nombre or email_norm.split("@")[0],
        "rut": request.rut or "",
        "telefono": request.telefono or "",
        "roles": [RoleEnum.USER.value],
        "createdAt": datetime.now(timezone.utc).isoformat()
    }
    try:
        result = db.clients.insert_one(new_user)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="El correo electrónico ya se encuentra registrado")

    print(f"[AUTH SERVICE] Nuevo cliente registrado en MongoDB: {email_norm}", flush=True)
    return {
        "status": 201,
        "message": "Cliente registrado exitosamente",
        "client": {
            "id": str(result.inserted_id),
            "email": email_norm,
            "nombre": new_user["nombre"],
            "roles": new_user["roles"]
            }
    }

@app.post("/admin/users")
def create_user_as_admin(
    request: AdminCreateUserRequest,
    x_gateway_auth_secret: str = Header(default=""),
    x_authenticated_roles: str = Header(default="")
):
    verify_gateway_secret(x_gateway_auth_secret)
    verify_admin_role(x_authenticated_roles)

    email_norm = request.email.strip().lower()
    if db.clients.find_one({"email": email_norm}):
        raise HTTPException(status_code=409, detail="El correo electrónico ya se encuentra registrado")

    new_user = {
        "email": email_norm,
        "password": pwd_context.hash(request.password),
        "nombre": request.nombre or email_norm.split("@")[0],
        "rut": request.rut or "",
        "telefono": request.telefono or "",
        "roles": [r.value for r in request.roles],
        "createdAt": datetime.now(timezone.utc).isoformat()
    }

    try:
        result = db.clients.insert_one(new_user)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="El correo electrónico ya se encuentra registrado")
    
    return {
        "status": 201,
        "message": "Usuario creado por administrador",
        "client": {"id": str(result.inserted_id), "email": email_norm, "roles": new_user["roles"]}
    }

'''@app.get("/health")
def health(x_gateway_auth_secret: str = Header(default="demo-instrospection-secret")):
    verify_gateway_secret(x_gateway_auth_secret)
    return {
        "status": "OK",
        "service": "Authentication & Clients Service"
    }'''

if __name__=="__main__":
    import uvicorn
    port = int(os.getenv("PORT_AUTH", 9001))
    uvicorn.run(app, host="0.0.0.0", port=port)