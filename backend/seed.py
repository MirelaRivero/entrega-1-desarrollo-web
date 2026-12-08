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
    for email, nombre, roles in [
        ("admin@test.cl", "Admin Prueba", ["admin"]),
        ("cliente1@test.cl", "Cliente Uno", ["user"]),
        ("cliente2@test.cl", "Cliente Dos", ["user"]),
    ]:
        mongo.apicola_auth.clients.insert_one({
            "email": email, "password": pwd.hash("Test1234!"), "nombre": nombre,
            "rut": "", "telefono": "", "roles": roles, "createdAt": ahora})
    mongo.apicola_inventory.products.create_index("productId", unique=True)
    mongo.apicola_inventory.products.insert_many([
        {"productId": i, "nombre": f"Miel de prueba {i}", "categoria": "mieles",
         "precio": 5000 + i * 500, "stock": 10, "destacado": i <= 3,
         "descripcion": "Producto ficticio", "imagen": "img/mieles/miel1.png"}
        for i in range(1, 9)])
    # Un producto con stock 1 para la prueba de límite
    mongo.apicola_inventory.products.update_one({"productId": 8}, {"$set": {"stock": 1}})

if __name__ == "__main__":
    reset()
    print("Estado inicial restaurado.")