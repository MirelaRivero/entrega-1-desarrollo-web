import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from passlib.context import CryptContext
from pymongo import MongoClient

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
client = MongoClient(MONGO_URI)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def restaurar_todo():
    # 1. Restaurar apicola_inventory
    db_inv = client[os.getenv("DB_INVENTORY", "apicola_inventory")]
    db_inv.products.delete_many({})
    db_inv.products.create_index("productId", unique=True)
    productos_iniciales = [
        {"productId": 1, "nombre": "Miel de Ulmo", "categoria": "mieles", "precio": 6500, "descripcion": "Aroma floral pronunciado y textura cremosa única.", "imagen": "img/mieles/miel1.png", "destacado": True, "stock": 30},
        {"productId": 2, "nombre": "Miel de Multifloral", "categoria": "mieles", "precio": 5900, "descripcion": "Proveniente del bosque nativo, suave y balanceada.", "imagen": "img/mieles/miel2.png", "destacado": True, "stock": 45},
        {"productId": 3, "nombre": "Miel de Quillay", "categoria": "mieles", "precio": 6200, "descripcion": "Sabor ambarino intenso, ideal para endulzar infusiones.", "imagen": "img/mieles/miel3.png", "destacado": True, "stock": 25},
        {"productId": 4, "nombre": "Miel de Propóleo", "categoria": "mieles", "precio": 7000, "descripcion": "Concentrado natural con propiedades antibacterianas.", "imagen": "img/mieles/miel4.png", "destacado": True, "stock": 15},
        {"productId": 5, "nombre": "Pack Degustación 3 Mieles", "categoria": "packs", "precio": 15990, "descripcion": "Incluye frascos de Multifloral, Quillay y Propóleo.", "imagen": "img/packs/pack1.png", "destacado": False, "stock": 10},
        {"productId": 6, "nombre": "Propóleo en Gotas 30 ml", "categoria": "derivados", "precio": 4500, "descripcion": "Tintura de propóleo natural para reforzar defensas.", "imagen": "img/derivados/propo1.png", "destacado": False, "stock": 60},
        {"productId": 7, "nombre": "Polen Granulado 250g", "categoria": "derivados", "precio": 5200, "descripcion": "Mezcla de mieles con propiedades antioxidantes y antibacterianas.", "imagen": "img/derivados/polen1.png", "destacado": False, "stock": 40}
    ]
    db_inv.products.insert_many(productos_iniciales)

    # 2. Restaurar usuarios base en apicola_auth
    db_auth = client[os.getenv("DB_AUTH", "apicola_auth")]
    db_auth.clients.create_index("email", unique=True)

    usuarios = [
        {
            "email": "correo2.test@ejemplo.cl",
            "password": pwd_context.hash("123456"),
            "nombre": "Cliente Test",
            "rut": "12345678-9",
            "telefono": "+56912345678",
            "roles": ["user"],
            "createdAt": datetime.now(timezone.utc).isoformat()
        },
        {
            "email": "admin@apicoladorada.cl",
            "password": pwd_context.hash("admin123"),
            "nombre": "Administrador Apicola",
            "rut": "11111111-1",
            "telefono": "+56987654321",
            "roles": ["user", "admin"],
            "createdAt": datetime.now(timezone.utc).isoformat()
        }
    ]
    for u in usuarios:
        db_auth.clients.update_one({"email": u["email"]}, {"$set": u}, upsert=True)

    # 3. Asegurar índices únicos en Orders y Payments
    db_ord = client[os.getenv("DB_ORDERS", "apicola_orders")]
    db_ord.orders.create_index("orderId", unique=True)

    db_pay = client[os.getenv("DB_PAYMENTS", "apicola_payments")]
    db_pay.transactions.create_index("transactionId", unique=True)

    return len(productos_iniciales), len(usuarios)

if __name__ == "__main__":
    p_count, u_count = restaurar_todo()
    print(f"[SEED] Bases restauradas: {p_count} productos en apicola_inventory y {u_count} usuarios en apicola_auth.")