from fastapi import FastAPI, HTTPException, Header
from pymongo import MongoClient
from pydantic import BaseModel, Field
from typing import Optional
import secrets
import os

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv
from secrets_loader import load_secrets

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
load_secrets("inventory")

app = FastAPI(title="Inventory Service")

# conexion a MongoDB
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_INVENTORY = os.getenv("DB_INVENTORY", "apicola_inventory")
GATEWAY_BACKEND_SECRET = os.getenv("GATEWAY_BACKEND_SECRET")
ORDERS_INTERNAL_SECRET = os.getenv("ORDERS_INTERNAL_SECRET")
GRAPHQL_INTERNAL_SECRET = os.getenv("GRAPHQL_INTERNAL_SECRET")

if not GATEWAY_BACKEND_SECRET or not ORDERS_INTERNAL_SECRET or not GRAPHQL_INTERNAL_SECRET:
    raise RuntimeError("Faltan secretos de entorno en inventory.py")

client = MongoClient(MONGO_URI)
db = client[DB_INVENTORY]

db.products.create_index("productId", unique=True)

def _eq(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))

def verify_gateway_or_internal(x_gateway_secret: str, x_internal_secret: str):
    if not (_eq(x_gateway_secret, GATEWAY_BACKEND_SECRET)
            or _eq(x_internal_secret, ORDERS_INTERNAL_SECRET)
            or _eq(x_internal_secret, GRAPHQL_INTERNAL_SECRET)):
        raise HTTPException(status_code=403, detail="Acceso denegado: Credencial de comunicación inválida")

def verify_internal_only(x_internal_secret: str):
    if not _eq(x_internal_secret, ORDERS_INTERNAL_SECRET):
        raise HTTPException(status_code=403, detail="Acceso denegado: Operación reservada a servicios internos")

def verify_admin_role(x_authenticated_roles: str):
    roles = [r.strip().lower() for r in x_authenticated_roles.split(",") if r.strip()]
    if "admin" not in roles:
        print(f"[INVENTORY BACKEND] BLOQUEADO: Rol insuficiente ({roles}). Se requiere 'admin'.", flush=True)
        raise HTTPException(status_code=403, detail="Permisos insuficientes: se requiere rol admin")
    
class ProductSchema(BaseModel):
    productId: int
    nombre: str
    precio: int = Field(gt=0, description="El precio debe ser mayor a 0")
    stock: int = Field(ge=0, description="El stock no puede ser negativo")
    categoria: str
    destacado: bool = False
    descripcion: Optional[str] = None
    imagen: Optional[str]= None

class StockAdjustSchema(BaseModel):
    cantidad: int = Field(gt=0)

@app.middleware("http")
async def log_inventory(request, call_next):
    corr = request.headers.get("x-correlation-id", "-")
    print(f"[INVENTORY] corr={corr} {request.method} {request.url.path}", flush=True)
    return await call_next(request)

@app.get("/products")
def get_products(
    categoria: Optional[str] = None, 
    destacado: Optional[bool] = None, 
    x_gateway_secret: str = Header(default=""),
    x_internal_secret: str = Header(default="")
):
    verify_gateway_or_internal(x_gateway_secret, x_internal_secret)
    query = {}
    if categoria and categoria != "todos":
        query["categoria"] = categoria
    if destacado is not None:
        query["destacado"] = destacado
        
    products = list(db.products.find(query, {"_id": 0}))
    print(f"[INVENTORY BACKEND] Consulta catálogo -> {len(products)} productos devueltos.", flush=True)
    return {"status": 200, "products": products}

@app.get("/products/{product_id}")
def get_product(product_id: int, x_gateway_secret: str = Header(default=""), x_internal_secret: str = Header(default="")):
    verify_gateway_or_internal(x_gateway_secret, x_internal_secret)
    product = db.products.find_one({"productId": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return {"status": 200, "product": product}

@app.post("/products")
def create_product(
    product: ProductSchema,
    x_gateway_secret: str = Header(default=""),
    x_authenticated_roles: str = Header(default="")
):
    if not x_gateway_secret or not _eq(x_gateway_secret, GATEWAY_BACKEND_SECRET):
        raise HTTPException(status_code=403, detail="Acceso denegado: Secreto de Gateway inválido")
    verify_admin_role(x_authenticated_roles)

    if db.products.find_one({"productId": product.productId}):
        raise HTTPException(status_code=409, detail="El producto ya existe")

    product_dict = product.model_dump()
    db.products.insert_one(product_dict)
    product_dict.pop("_id", None)
    print(f"[INVENTORY BACKEND] Producto creado por admin: {product.nombre}", flush=True)
    return {"status": 201, "message": "Producto creado exitosamente", "product": product_dict}

@app.patch("/products/{product_id}/decrement-stock")
def decrement_stock(
    product_id: int,
    payload: StockAdjustSchema,
    x_internal_secret: str = Header(default="")
):
    # Operación estrictamente interna + actualizacion
    verify_internal_only(x_internal_secret)
    
    result = db.products.update_one(
        {"productId": product_id, "stock": {"$gte": payload.cantidad}},
        {"$inc": {"stock": -payload.cantidad}}
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail=f"Stock insuficiente o producto {product_id} no encontrado")

    prod_actualizado = db.products.find_one({"productId": product_id}, {"_id": 0})
    return {"status": 200, "productId": product_id, "nuevoStock": prod_actualizado["stock"]}

@app.patch("/products/{product_id}/restock")
def restock(
    product_id: int,
    payload: StockAdjustSchema,
    x_internal_secret: str = Header(default="")
):
    verify_internal_only(x_internal_secret)
    result = db.products.update_one(
        {"productId": product_id},
        {"$inc": {"stock": payload.cantidad}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail=f"Producto {product_id} no encontrado")
    prod = db.products.find_one({"productId": product_id}, {"_id": 0})
    return {"status": 200, "productId": product_id, "nuevoStock": prod["stock"]}

# Ejecucion en puerto 9002
if __name__=="__main__":
    import uvicorn
    port = int(os.getenv("PORT_INVENTORY", 9002))
    uvicorn.run(app, host="0.0.0.0", port=port)