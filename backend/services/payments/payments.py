import os
import uuid
import secrets
from datetime import datetime, timezone
#from typing import Optional
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel, Field
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv
from secrets_loader import load_secrets

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
load_secrets("payments")

app = FastAPI(title="Payments Service - Apícola Dorada")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_PAYMENTS = os.getenv("DB_PAYMENTS", "apicola_payments")
GATEWAY_BACKEND_SECRET = os.getenv("GATEWAY_BACKEND_SECRET")
ORDERS_INTERNAL_SECRET = os.getenv("ORDERS_INTERNAL_SECRET")

if not GATEWAY_BACKEND_SECRET or not ORDERS_INTERNAL_SECRET:
    raise RuntimeError("Faltan secretos de entorno en payments.py")

client = MongoClient(MONGO_URI)
db = client[DB_PAYMENTS]

db.transactions.create_index("transactionId", unique=True)
db.transactions.create_index(
    "orderId",
    unique=True,
    partialFilterExpression={"estado": "Aprobado"}
)

class PaymentProcessRequest(BaseModel):
    orderId: str
    ownerEmail: str
    monto: int = Field(gt=0, description="El monto a cobrar debe ser mayor a 0")
    metodoPago: str = "webpay"
    simularRechazo: bool = False

@app.middleware("http")
async def log_payments(request, call_next):
    corr = request.headers.get("x-correlation-id", "-")
    print(f"[PAYMENTS] corr={corr} {request.method} {request.url.path}", flush=True)
    return await call_next(request)
    
@app.post("/transactions")
def process_payment(
    req: PaymentProcessRequest,
    x_internal_secret: str = Header(default="")
):
    # Solo servicios internos (Orders) pueden registrar cobros
    if not x_internal_secret or not secrets.compare_digest(x_internal_secret.encode("utf-8"), ORDERS_INTERNAL_SECRET.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Acceso denegado: Solo servicios internos pueden procesar pagos")

    tx_existente = db.transactions.find_one({"orderId": req.orderId, "estado": "Aprobado"}, {"_id": 0})
    if tx_existente:
        print(f"[PAYMENTS BACKEND] Idempotencia: devolviendo transacción existente {tx_existente['transactionId']}.", flush=True)
        return {
            "status": 200,
            "message": "Transacción ya procesada previamente (idempotente)",
            "transaction": tx_existente
        }

    tx_id = f"TX-AP-{uuid.uuid4().hex[:12].upper()}"
    ahora = datetime.now(timezone.utc).isoformat()

    if req.simularRechazo:
        tx_doc = {
            "transactionId": tx_id,
            "orderId": req.orderId,
            "ownerEmail": req.ownerEmail,
            "monto": req.monto,
            "metodoPago": req.metodoPago,
            "estado": "Rechazado",
            "motivoRechazo": "Fondos insuficientes o rechazo simulado en pasarela",
            "creadoEn": ahora
        }
        db.transactions.insert_one(tx_doc)
        print(f"[PAYMENTS BACKEND] Transacción {tx_id} RECHAZADA para pedido {req.orderId}.", flush=True)
        raise HTTPException(status_code=402, detail="Pago rechazado por el proveedor de pagos")

    tx_doc = {
        "transactionId": tx_id,
        "orderId": req.orderId,
        "ownerEmail": req.ownerEmail,
        "monto": req.monto,
        "metodoPago": req.metodoPago,
        "estado": "Aprobado",
        "creadoEn": ahora
    }
    try:
        db.transactions.insert_one(tx_doc)
    except DuplicateKeyError:
        existente = db.transactions.find_one(
            {"orderId": req.orderId, "estado": "Aprobado"}, {"_id": 0}
        )
        return {
            "status": 200,
            "message": "Transacción ya procesada previamente (idempotente)",
            "transaction": existente
        }
    tx_doc.pop("_id", None)
    
    return {
        "status": 201,
        "message": "Pago aprobado y registrado en Payments Service",
        "transaction": tx_doc
    }

@app.get("/transactions/{order_id}")
def get_transaction_by_order(
    order_id: str,
    x_gateway_secret: str = Header(default=""),
    x_authenticated_user: str = Header(default=""),
    x_authenticated_roles: str = Header(default="")
):
    if not x_gateway_secret or not secrets.compare_digest(x_gateway_secret, GATEWAY_BACKEND_SECRET):
        raise HTTPException(status_code=403, detail="Acceso denegado: Secreto de Gateway inválido")

    tx = db.transactions.find_one({"orderId": order_id}, {"_id": 0})
    if not tx:
        raise HTTPException(status_code=404, detail="Transacción de pago no encontrada")

    roles = [r.strip().lower() for r in x_authenticated_roles.split(",") if r.strip()]
    if "admin" not in roles and x_authenticated_user != tx.get("ownerEmail"):
        raise HTTPException(status_code=403, detail="Acceso denegado: no puedes consultar pagos de otro usuario")

    return {"status": 200, "transaction": tx}

@app.post("/transactions/{order_id}/void")
def void_payment(
    order_id: str,
    x_internal_secret: str = Header(default="")
):
    # Solo servicios internos (en este caso Orders) puede anular cobros
    if not x_internal_secret or not secrets.compare_digest(x_internal_secret.encode("utf-8"), ORDERS_INTERNAL_SECRET.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Acceso denegado: Solo servicios internos pueden anular pagos")

    result = db.transactions.update_one(
        {"orderId": order_id, "estado": "Aprobado"},
        {"$set": {"estado": "Anulado", "anuladoEn": datetime.now(timezone.utc).isoformat()}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="No hay transacción aprobada para anular")

    print(f"[PAYMENTS BACKEND] Transacción de {order_id} ANULADA por compensación.", flush=True)
    return {"status": 200, "message": "Transacción anulada", "orderId": order_id}

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT_PAYMENTS", 9005))
    uvicorn.run(app, host="0.0.0.0", port=port)