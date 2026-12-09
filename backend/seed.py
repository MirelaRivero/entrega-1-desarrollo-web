import os
from datetime import datetime, timezone
from pymongo import MongoClient
from passlib.context import CryptContext

pwd = CryptContext(schemes=["bcrypt"])
mongo = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017/"))
ahora = datetime.now(timezone.utc).isoformat()

def reset():
    for db in ("apicola_auth", "apicola_inventory", "apicola_orders", "apicola_payments"):
        mongo.drop_database(db)
    # Cuentas ficticias
    mongo.apicola_auth.clients.create_index("email", unique=True)
    for email, nombre, rut, telefono, roles in [
        ("admin@test.cl", "Admin Prueba", "12.345.678-5", "+56912345678", ["admin"]),
        ("cliente1@test.cl", "Cliente Uno", "11.111.111-1", "+56987654321", ["user"]),
        ("cliente2@test.cl", "Cliente Dos", "22.222.222-2", "+56911111111", ["user"]),
    ]:
        mongo.apicola_auth.clients.insert_one({
            "email": email,
            "password": pwd.hash("Test1234!"),
            "nombre": nombre,
            "rut": rut, 
            "telefono": telefono, 
            "roles": roles, 
            "createdAt": ahora})
        
    # Catálogo original de Apícola Dorada
    mongo.apicola_inventory.products.create_index("productId", unique=True)
    productos_iniciales = [
        {"productId": 1, "nombre": "Miel de Ulmo", "categoria": "mieles", "precio": 6500, "descripcion": "Aroma floral pronunciado y textura cremosa única.", "imagen": "img/mieles/miel1.png", "destacado": True, "stock": 30},
        {"productId": 2, "nombre": "Miel de Multifloral", "categoria": "mieles", "precio": 5900, "descripcion": "Proveniente del bosque nativo, suave y balanceada.", "imagen": "img/mieles/miel2.png", "destacado": True, "stock": 45},
        {"productId": 3, "nombre": "Miel de Quillay", "categoria": "mieles", "precio": 6200, "descripcion": "Sabor ambarino intenso, ideal para endulzar infusiones.", "imagen": "img/mieles/miel3.png", "destacado": True, "stock": 25},
        {"productId": 4, "nombre": "Miel de Propóleo", "categoria": "mieles", "precio": 7000, "descripcion": "Concentrado natural con propiedades antibacterianas.", "imagen": "img/mieles/miel4.png", "destacado": True, "stock": 15},
        {"productId": 5, "nombre": "Pack Degustación 3 Mieles", "categoria": "packs", "precio": 15990, "descripcion": "Incluye frascos de Multifloral, Quillay y Propóleo.", "imagen": "img/packs/pack1.png", "destacado": False, "stock": 10},
        {"productId": 6, "nombre": "Propóleo en Gotas 30 ml", "categoria": "derivados", "precio": 4500, "descripcion": "Tintura de propóleo natural para reforzar defensas.", "imagen": "img/derivados/propo1.png", "destacado": False, "stock": 60},
        {"productId": 7, "nombre": "Polen Granulado 250g", "categoria": "derivados", "precio": 5200, "descripcion": "Mezcla de mieles con propiedades antioxidantes y antibacterianas.", "imagen": "img/derivados/polen1.png", "destacado": False, "stock": 40},
        {"productId": 8, "nombre": "Miel Edición Limitada Reserva", "categoria": "mieles", "precio": 8500, "descripcion": "Cosecha limitada de alta montaña (stock único para prueba).", "imagen": "img/mieles/miel1.png", "destacado": False, "stock": 1}
    ]
    mongo.apicola_inventory.products.insert_many(productos_iniciales)

if __name__ == "__main__":
    reset()
    print("Estado inicial restaurado.")