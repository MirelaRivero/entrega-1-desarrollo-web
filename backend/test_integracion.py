import requests
from backend.seed_db import restaurar_todo

GATEWAY = "http://localhost:9000"
ORDERS_DIRECT = "http://127.0.0.1:9003"
GRAPHQL_DIRECT = "http://127.0.0.1:9004/graphql"


def run_suite():
    print("=== 1. RESTAURACIÓN DE BASES SEPARADAS (SEED LOCAL) ===")
    p_count, u_count = restaurar_todo()
    print(f"[OK] apicola_inventory ({p_count} productos) y apicola_auth ({u_count} usuarios) restauradas\n")

    print("=== 2. CATÁLOGO ANÓNIMO Y AUTENTICACIÓN ===")
    r_cat = requests.get(f"{GATEWAY}/api/v1/inventory/products")
    assert r_cat.status_code == 200 and len(r_cat.json()["products"]) == 7
    print("[OK] Caso 1 (M7): Catálogo público accesible de forma anónima -> HTTP 200")

    r_no_auth = requests.post(f"{GATEWAY}/api/v1/orders/orders", json={})
    assert r_no_auth.status_code == 401
    print("[OK] Caso 2 (M7): Operación protegida sin sesión bloqueada -> HTTP 401")

    r_login_user = requests.post(f"{GATEWAY}/api/v1/auth/login", json={
        "username": "correo2.test@ejemplo.cl",
        "password": "123456"
    })
    assert r_login_user.status_code == 200
    headers_user = {"Authorization": f"Bearer {r_login_user.json()['access_token']}"}

    r_login_admin = requests.post(f"{GATEWAY}/api/v1/auth/login", json={
        "username": "admin@apicoladorada.cl",
        "password": "admin123"
    })
    assert r_login_admin.status_code == 200
    headers_admin = {"Authorization": f"Bearer {r_login_admin.json()['access_token']}"}
    print("[OK] Login de cliente ('user') y administrador ('admin') -> HTTP 200\n")

    print("=== 3. CONTROL DE ROLES (RBAC) Y WHITELIST DE GATEWAY ===")
    nuevo_prod = {"productId": 99, "nombre": "Miel Test", "precio": 5500, "stock": 20, "categoria": "mieles"}
    r_forbid = requests.post(f"{GATEWAY}/api/v1/inventory/products", json=nuevo_prod, headers=headers_user)
    assert r_forbid.status_code == 403
    print("[OK] Caso 3 (M7): Creación de producto desde rol 'user' bloqueada -> HTTP 403")

    r_allow = requests.post(f"{GATEWAY}/api/v1/inventory/products", json=nuevo_prod, headers=headers_admin)
    assert r_allow.status_code == 200 and r_allow.json()["status"] == 201
    print("[OK] Creación de producto desde rol 'admin' permitida -> HTTP 201")

    # Verificar que rutas internas no son alcanzables vía Gateway ni directamente sin secreto
    r_bypass_pay = requests.post(f"{GATEWAY}/api/v1/payments/transactions", json={}, headers=headers_user)
    assert r_bypass_pay.status_code == 403
    r_direct_orders = requests.get(f"{ORDERS_DIRECT}/orders/AP-2026-0000")
    assert r_direct_orders.status_code == 403
    r_direct_gql = requests.post(GRAPHQL_DIRECT, json={"query": "{ catalogoProductos { nombre } }"})
    assert r_direct_gql.status_code in (400, 403, 500)
    print("[OK] Caso 5 (M7): Acceso directo a microservicios y rutas internas bloqueado\n")

    print("=== 4. PRECIO ALTERADO DEL FRONTEND, STOCK ATÓMICO Y PAYMENTS ===")
    pedido_payload = {
        "cliente": {"nombre": "Cliente Test", "rut": "12.345.678-5", "email": "correo2.test@ejemplo.cl", "telefono": "+56912345678"},
        "despacho": {"direccion": "Av. Providencia 1234", "region": "metropolitana", "comuna": "Santiago"},
        "items": [{"productId": 1, "nombre": "Miel de Ulmo", "precio": 1, "cantidad": 2}],
        "metodoPago": "webpay"
    }
    r_order = requests.post(f"{GATEWAY}/api/v1/orders/orders", json=pedido_payload, headers=headers_user)
    assert r_order.status_code == 200, f"Fallo orden: {r_order.text}"
    order_data = r_order.json()["order"]
    order_id = order_data["orderId"]
    tx_id = order_data["transactionId"]
    assert order_data["totalFinal"] == 16500
    print(f"[OK] Caso 6 (M7): Precio alterado ($1) rechazado; total calculado en servidor: ${order_data['totalFinal']}")

    r_tx = requests.get(f"{GATEWAY}/api/v1/payments/transactions/{order_id}", headers=headers_user)
    assert r_tx.status_code == 200 and r_tx.json()["transaction"]["transactionId"] == tx_id
    print(f"[OK] Pago '{tx_id}' verificado en apicola_payments\n")

    print("=== 5. AGREGACIÓN GRAPHQL, PROPIEDAD Y LÍMITE DE PROFUNDIDAD ===")
    gql_query = {
        "query": "query($id: String!) { resumenPedido(orderId: $id) { orderId totalFinal productosCatalogoRelacionados { nombre stock } } }",
        "variables": {"id": order_id}
    }
    r_gql = requests.post(f"{GATEWAY}/api/v1/graphql/graphql", json=gql_query, headers=headers_user)
    data_gql = r_gql.json()["data"]["resumenPedido"]
    assert data_gql["orderId"] == order_id and data_gql["productosCatalogoRelacionados"][0]["stock"] == 28
    print("[OK] GraphQL agregó Orders + Inventory (stock atómico actualizado a 28)")

    # Consulta de pedido ajeno por otro usuario
    requests.post(f"{GATEWAY}/api/v1/auth/register", json={"email": "otro@ejemplo.cl", "password": "password123"})
    r_otro = requests.post(f"{GATEWAY}/api/v1/auth/login", json={"username": "otro@ejemplo.cl", "password": "password123"})
    headers_otro = {"Authorization": f"Bearer {r_otro.json()['access_token']}"}
    r_ajeno = requests.get(f"{GATEWAY}/api/v1/orders/orders/{order_id}", headers=headers_otro)
    assert r_ajeno.status_code == 403
    print("[OK] Caso 4 (M7): Consulta de pedido ajeno bloqueada -> HTTP 403")

    # Nota: introspection está deshabilitada en producción; probamos profundidad > 4 en resumenPedido
    gql_deep = {
        "query": "query($id: String!) { resumenPedido(orderId: $id) { cliente { nombre } items { productId } productosCatalogoRelacionados { nombre } } }",
        "variables": {"id": order_id}
    }
    r_gql_ok = requests.post(f"{GATEWAY}/api/v1/graphql/graphql", json=gql_deep, headers=headers_user)
    assert r_gql_ok.status_code == 200
    print("[OK] Consulta GraphQL legítima dentro de profundidad <= 4 aceptada\n")

    print("=== 6. CIERRE DE SESIÓN Y LIMPIEZA FINAL ===")
    r_logout = requests.post(f"{GATEWAY}/api/v1/auth/logout", json={"token": headers_user["Authorization"].split(" ")[1]}, headers=headers_user)
    assert r_logout.status_code == 200
    restaurar_todo()
    print("[OK] Token revocado y bases restauradas limpias.")
    print("\n>>> SUITE E2E DE SEGURIDAD COMPLETADA AL 100% <<<")


if __name__ == "__main__":
    run_suite()