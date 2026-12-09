from fastapi import FastAPI, HTTPException, Header, Query
from pymongo import MongoClient
from pydantic import BaseModel, Field
import hashlib
import re
from pymongo.errors import DuplicateKeyError
import httpx
from typing import List, Optional
from enum import Enum
import secrets
from datetime import datetime, timezone
import uuid
import os

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv
from secrets_loader import load_secrets

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
load_secrets("orders")

app = FastAPI(title="Orders Service")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_ORDERS = os.getenv("DB_ORDERS", "apicola_orders")
GATEWAY_BACKEND_SECRET = os.getenv("GATEWAY_BACKEND_SECRET")
GRAPHQL_INTERNAL_SECRET = os.getenv("GRAPHQL_INTERNAL_SECRET")
ORDERS_INTERNAL_SECRET = os.getenv("ORDERS_INTERNAL_SECRET")
INVENTORY_SERVICE_URL = os.getenv("INVENTORY_SERVICE_URL", "http://127.0.0.1:9002")
PAYMENTS_SERVICE_URL = os.getenv("PAYMENTS_SERVICE_URL", "http://127.0.0.1:9005")
SANDBOX_MODE = os.getenv("SANDBOX_MODE", "false").lower() == "true"

if not GATEWAY_BACKEND_SECRET or not ORDERS_INTERNAL_SECRET or not GRAPHQL_INTERNAL_SECRET:
    raise RuntimeError("Faltan secretos de entorno en orders.py")

client = MongoClient(MONGO_URI)
db = client[DB_ORDERS]

MESH_HEADERS = {"X-Internal-Secret": ORDERS_INTERNAL_SECRET}
IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")

db.orders.create_index("orderId", unique=True)
db.orders.create_index(
    [("ownerEmail", 1), ("idempotencyKey", 1)],
    unique=True,
    partialFilterExpression={"idempotencyKey": {"$type": "string"}}
)

def _detalle(res: httpx.Response, defecto: str) -> str:
    try:
        return res.json().get("detail", defecto)
    except ValueError:
        return defecto

async def _restock(http_client: httpx.AsyncClient, reservados: list):
    for product_id, cantidad in reservados:
        try:
            res = await http_client.patch(
                f"{INVENTORY_SERVICE_URL}/products/{product_id}/restock",
                json={"cantidad": cantidad},
                headers=MESH_HEADERS
            )
            if res.status_code != 200:
                print(f"[ORDERS BACKEND] ALERTA: no se pudo reponer producto {product_id} (HTTP {res.status_code}).", flush=True)
        except httpx.RequestError:
            print(f"[ORDERS BACKEND] ALERTA: Inventory no disponible al reponer producto {product_id}.", flush=True)

async def _void_payment(http_client: httpx.AsyncClient, order_id: str):
    try:
        res = await http_client.post(
            f"{PAYMENTS_SERVICE_URL}/transactions/{order_id}/void",
            headers=MESH_HEADERS
        )
        if res.status_code not in (200, 404):
            print(f"[ORDERS BACKEND] ALERTA: no se pudo anular pago de {order_id} (HTTP {res.status_code}).", flush=True)
    except httpx.RequestError:
        print(f"[ORDERS BACKEND] ALERTA: Payments no disponible al anular {order_id}.", flush=True)

def verify_gateway_secret(x_gateway_secret: str):
    if not x_gateway_secret or not secrets.compare_digest(x_gateway_secret.encode("utf-8"), GATEWAY_BACKEND_SECRET.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Acceso denegado: Secreto de Gateway inválido")
class ItemSchema(BaseModel):
    productId: int
    nombre: Optional[str] = None
    precio: Optional[int] = None
    cantidad: int = Field(gt=0, description="La cantidad debe ser mayor a 0")

class ClienteSchema(BaseModel):
    nombre: str
    rut: str
    email: str
    telefono: str

class DespachoSchema(BaseModel):
    direccion: str
    region: str
    comuna: str

class OrderCreateSchema(BaseModel):
    cliente: ClienteSchema
    despacho: DespachoSchema
    items: List[ItemSchema]
    metodoPago: Optional[str] = "webpay"
    simularRechazoPago: bool = False
class EstadoPedidoEnum(str, Enum):
    pendiente = "Pendiente"
    pagado = "Pagado"
    enProceso = "En Proceso"
    enviado = "Enviado"
    entregado = "Entregado"
    cancelado = "Cancelado"

TRANSICIONES = {
    "Pendiente": {"Pagado"},
    "Pagado": {"En Proceso"},
    "En Proceso": {"Enviado"},
    "Enviado": {"Entregado"},
    "Entregado": set(),
    "Cancelado": set(),
}

@app.middleware("http")
async def log_orders(request, call_next):
    corr = request.headers.get("x-correlation-id", "-")
    print(f"[ORDERS] corr={corr} {request.method} {request.url.path}", flush=True)
    return await call_next(request)

# S06 Crear pedido desde Checkout con calculo del servidor
@app.post("/orders")
async def create_order(
    order_data: OrderCreateSchema,
    x_gateway_secret: str = Header(default=""),
    x_authenticated_user: str = Header(default="desconocido"),
    idempotency_key: str = Header(default="")
):
    verify_gateway_secret(x_gateway_secret)

    if not order_data.items:
        raise HTTPException(status_code=400, detail="El pedido debe contener al menos un producto")

    if idempotency_key:
        if not IDEMPOTENCY_RE.match(idempotency_key):
            raise HTTPException(status_code=400, detail="Idempotency-Key inválida (8-64 caracteres alfanuméricos o guiones)")
        existente = db.orders.find_one(
            {"ownerEmail": x_authenticated_user, "idempotencyKey": idempotency_key},
            {"_id": 0, "idempotencyKey": 0}
        )
        if existente:
            return {"status": 200, "message": "Pedido ya creado previamente (idempotente)", "order": existente}
        digest = hashlib.sha256(f"{x_authenticated_user}:{idempotency_key}".encode()).hexdigest()
        order_id = f"AP-2026-{digest[:12].upper()}"
    else:
        order_id = f"AP-2026-{uuid.uuid4().hex.upper()}"

    cantidades_por_id = {}
    for item in order_data.items:
        cantidades_por_id[item.productId] = cantidades_por_id.get(item.productId, 0) + item.cantidad

    subtotal = 0
    items_procesados = []
    reservados = []  

    async with httpx.AsyncClient(timeout=6.0) as http_client:
        # 1. Validar precios  y stock 
        for prod_id, cant_total in cantidades_por_id.items():
            try:
                res_prod = await http_client.get(
                    f"{INVENTORY_SERVICE_URL}/products/{prod_id}",
                    headers=MESH_HEADERS
                )
            except httpx.RequestError:
                raise HTTPException(status_code=502, detail="Inventory Service no disponible")

            if res_prod.status_code == 404:
                raise HTTPException(status_code=404, detail=f"Producto ID {prod_id} no existe")
            if res_prod.status_code != 200:
                raise HTTPException(status_code=502, detail="Error consultando Inventory Service")

            prod_oficial = res_prod.json()["product"]
            if int(prod_oficial.get("stock", 0)) < cant_total:
                raise HTTPException(status_code=409, detail=f"Stock insuficiente para '{prod_oficial['nombre']}'")

            precio_oficial = int(prod_oficial["precio"])
            subtotal += precio_oficial * cant_total
            items_procesados.append({
                "productId": prod_id,
                "nombre": prod_oficial["nombre"],
                "precio": precio_oficial,
                "cantidad": cant_total
            })

        costo_envio = 3500
        total_final = subtotal + costo_envio

        # 2. Reservar stock
        for item in items_procesados:
            try:
                res_stock = await http_client.patch(
                    f"{INVENTORY_SERVICE_URL}/products/{item['productId']}/decrement-stock",
                    json={"cantidad": item["cantidad"]},
                    headers=MESH_HEADERS
                )
            except httpx.RequestError:
                await _restock(http_client, reservados)
                raise HTTPException(status_code=502, detail="Inventory Service no disponible")

            if res_stock.status_code != 200:
                await _restock(http_client, reservados)
                raise HTTPException(status_code=409, detail="Stock insuficiente al confirmar el pedido")
            reservados.append((item["productId"], item["cantidad"]))

        # 3. Cobrar en Payments Service
        try:
            res_pay = await http_client.post(
                f"{PAYMENTS_SERVICE_URL}/transactions",
                json={
                    "orderId": order_id,
                    "ownerEmail": x_authenticated_user,
                    "monto": total_final,
                    "metodoPago": order_data.metodoPago or "webpay",
                    "simularRechazo": order_data.simularRechazoPago and SANDBOX_MODE
                },
                headers=MESH_HEADERS
            )
        except httpx.RequestError:
            # Puede haber cobrado y no habernos respondido: anular por seguridad
            await _void_payment(http_client, order_id)
            await _restock(http_client, reservados)
            raise HTTPException(status_code=502, detail="Payments Service no disponible")

        if res_pay.status_code not in (200, 201):
            await _restock(http_client, reservados)
            raise HTTPException(
                status_code=res_pay.status_code,
                detail=_detalle(res_pay, "Pago rechazado por Payments Service")
            )

        try:
            tx_info = res_pay.json()["transaction"]
        except (ValueError, KeyError):
            await _void_payment(http_client, order_id)
            await _restock(http_client, reservados)
            raise HTTPException(status_code=502, detail="Respuesta inválida de Payments Service")

        # 4. Persistir el pedido
        ahora = datetime.now(timezone.utc).isoformat()
        order_doc = {
            "orderId": order_id,
            "ownerEmail": x_authenticated_user,
            "cliente": order_data.cliente.model_dump(),
            "despacho": order_data.despacho.model_dump(),
            "items": items_procesados,
            "metodoPago": order_data.metodoPago,
            "transactionId": tx_info["transactionId"],
            "estadoPago": tx_info["estado"],
            "subtotal": subtotal,
            "costoEnvio": costo_envio,
            "totalFinal": total_final,
            "estadoPedido": EstadoPedidoEnum.pagado.value,
            "creadoEn": ahora,
            "actualizadoEn": ahora
        }
        if idempotency_key:
            order_doc["idempotencyKey"] = idempotency_key

        try:
            db.orders.insert_one(order_doc)
        except DuplicateKeyError:
            await _restock(http_client, reservados)
            ganador = db.orders.find_one({"orderId": order_id, "ownerEmail": x_authenticated_user}, {"_id": 0, "idempotencyKey": 0})
            if ganador:
                return {"status": 200, "message": "Pedido ya creado previamente (idempotente)", "order": ganador}
            raise HTTPException(status_code=409, detail="Conflicto al registrar el pedido; reintenta")
        except Exception:
            print(f"[ORDERS BACKEND] ERROR guardando {order_id}; compensando pago y stock.", flush=True)
            await _void_payment(http_client, order_id)
            await _restock(http_client, reservados)
            raise HTTPException(status_code=500, detail="No se pudo registrar el pedido; el cobro fue revertido")

    order_doc.pop("_id", None)
    order_doc.pop("idempotencyKey", None)
    print(f"[ORDERS BACKEND] Pedido {order_id} guardado | Pago {tx_info['transactionId']}.", flush=True)

    return {
        "status": 201,
        "message": "Pedido creado y pago confirmado en sandbox",
        "order": order_doc
    }

@app.get("/orders")
def list_orders(
    x_gateway_secret: str = Header(default=""),
    x_authenticated_user: str = Header(default=""),
    x_authenticated_roles: str = Header(default=""),
    limit: int = Query(20, ge=1, le=100),
    skip: int = Query(0, ge=0)
):
    verify_gateway_secret(x_gateway_secret)
    if not x_authenticated_user or x_authenticated_user == "guest":
        raise HTTPException(status_code=403, detail="Se requiere sesión")
    roles = [r.strip().lower() for r in x_authenticated_roles.split(",") if r.strip()]
    filtro = {} if "admin" in roles else {"ownerEmail": x_authenticated_user}
    pedidos = list(
        db.orders.find(filtro, {"_id": 0, "idempotencyKey": 0})
        .sort("creadoEn", -1).skip(skip).limit(limit)
    )
    return {"status": 200, "orders": pedidos}

@app.get("/orders/{order_id}")
def get_order(
    order_id: str, 
    x_gateway_secret: str = Header(default=""),
    x_authenticated_user: str = Header(default=""),
    x_authenticated_roles: str = Header(default=""),
    x_internal_secret: str = Header(default=""),
    x_internal_caller: str = Header(default="")
):
    ok_gw = bool(x_gateway_secret) and secrets.compare_digest(x_gateway_secret, GATEWAY_BACKEND_SECRET)
    ok_int = (
        bool(x_internal_secret)
        and secrets.compare_digest(x_internal_secret, GRAPHQL_INTERNAL_SECRET)
        and x_internal_caller == "graphql-gateway"
    )
    if not (ok_gw or ok_int):
        raise HTTPException(status_code=403, detail="Acceso denegado: Credencial de comunicación inválida")

    order = db.orders.find_one({"orderId": order_id}, {"_id": 0, "idempotencyKey": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")

    roles = [r.strip().lower() for r in x_authenticated_roles.split(",") if r.strip()]
    owner = order.get("ownerEmail") or order.get("cliente", {}).get("email", "")

    if "admin" not in roles and x_authenticated_user != owner:
        print(f"[ORDERS BACKEND] BLOQUEADO: '{x_authenticated_user}' intentó leer pedido ajeno '{order_id}' (dueño: '{owner}').", flush=True)
        raise HTTPException(status_code=403, detail="Acceso denegado: no tienes permiso para consultar este pedido")

    return {"status": 200, "order": order}

@app.patch("/orders/{order_id}/status")
def update_order_status(
    order_id: str,
    nuevo_estado: EstadoPedidoEnum,
    x_gateway_secret: str = Header(default=""),
    x_authenticated_roles: str = Header(default="")
):
    verify_gateway_secret(x_gateway_secret)
    roles = [r.strip().lower() for r in x_authenticated_roles.split(",") if r.strip()]
    if "admin" not in roles:
        raise HTTPException(status_code=403, detail="Permisos insuficientes: se requiere rol admin")

    order = db.orders.find_one({"orderId": order_id})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")

    if nuevo_estado == EstadoPedidoEnum.cancelado:
        raise HTTPException(status_code=400, detail="Para cancelar usa POST /orders/{id}/cancel")

    actual = order["estadoPedido"]
    if nuevo_estado.value not in TRANSICIONES.get(actual, set()):
        raise HTTPException(status_code=409, detail=f"Transición no permitida: {actual} -> {nuevo_estado.value}")

    res = db.orders.update_one(
        {"orderId": order_id, "estadoPedido": actual},
        {"$set": {"estadoPedido": nuevo_estado.value, "actualizadoEn": datetime.now(timezone.utc).isoformat()}}
    )
    if res.modified_count == 0:
        raise HTTPException(status_code=409, detail="El estado cambió mientras se procesaba; reintenta")
    return {"status": 200, "message": f"Estado del pedido actualizado a {nuevo_estado.value}"}

@app.post("/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    x_gateway_secret: str = Header(default=""),
    x_authenticated_user: str = Header(default=""),
    x_authenticated_roles: str = Header(default="")
):
    verify_gateway_secret(x_gateway_secret)
    roles = [r.strip().lower() for r in x_authenticated_roles.split(",") if r.strip()]
    es_admin = "admin" in roles

    order = db.orders.find_one({"orderId": order_id})
    if not order:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    if not es_admin and order.get("ownerEmail") != x_authenticated_user:
        raise HTTPException(status_code=403, detail="Acceso denegado: no tienes permiso sobre este pedido")

    permitidos = ["Pagado", "En Proceso"] if es_admin else ["Pagado"]
    res = db.orders.update_one(
        {"orderId": order_id, "estadoPedido": {"$in": permitidos}},
        {"$set": {"estadoPedido": "Cancelado", "actualizadoEn": datetime.now(timezone.utc).isoformat()}}
    )
    if res.modified_count == 0:
        raise HTTPException(status_code=409, detail="El pedido no puede cancelarse en su estado actual")

    async with httpx.AsyncClient(timeout=6.0) as http_client:
        await _void_payment(http_client, order_id)
        await _restock(http_client, [(i["productId"], i["cantidad"]) for i in order["items"]])
    db.orders.update_one({"orderId": order_id}, {"$set": {"estadoPago": "Anulado"}})
    return {"status": 200, "message": "Pedido cancelado, pago anulado y stock repuesto", "orderId": order_id}

if __name__=="__main__":
    import uvicorn 
    port = int(os.getenv("PORT_ORDERS", 9003))
    uvicorn.run(app, host="0.0.0.0", port=port)
