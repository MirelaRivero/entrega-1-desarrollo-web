# Especificación de Contratos de Interfaz — Apícola Dorada

**Versión:** `v1.0.0-eval3`  
**Equipo:** XP10 – Sección 2 (Mirela Rivero)  
**Punto de entrada único (Frontend / Clientes):** `http://localhost:9000` (API Gateway)

---

## 1. Cabeceras Transversales y Políticas de Frontera

Todas las comunicaciones hacia y entre los servicios se rigen por las siguientes cabeceras HTTP:

| Cabecera | Dirección | Obligatoria | Descripción y Regla de Validación |
| :--- | :--- | :--- | :--- |
| `Authorization` | Cliente $\rightarrow$ Gateway | Según política | `Bearer <access_token>` emitido por `Auth Service`. Requerido en rutas `authenticated` y `admin`. |
| `X-Correlation-ID` | Cliente $\leftrightarrow$ Gateway $\rightarrow$ Servicios | Opcional (autogenerada) | Formato `^[A-Za-z0-9\-]{8,64}$`. Si el cliente no la envía o es inválida, el Gateway genera un UUID v4 y lo devuelve en la respuesta. |
| `Idempotency-Key` | Cliente $\rightarrow$ Gateway $\rightarrow$ Orders | Opcional (recomendada en `POST /orders`) | Formato `^[A-Za-z0-9\-]{8,64}$`. Garantiza que reintentos de creación de pedido devuelvan el recurso original sin duplicar cobros ni descuentos de stock. |
| `X-Gateway-Auth-Secret` | Gateway $\rightarrow$ Auth | Interna | Secreto segmentado desde Vault (`secret/apicola/gateway_auth`) para validar llamadas exclusivas del Gateway hacia `Auth`. |
| `X-Gateway-Secret` | Gateway $\rightarrow$ Backend / GraphQL | Interna | Secreto segmentado desde Vault (`secret/apicola/gateway_backend`) para aislar `Inventory`, `Orders`, `Payments` y `GraphQL`. |
| `X-Internal-Secret` | Orders / GraphQL $\rightarrow$ Privados | Interna | Secreto de malla interna (`ORDERS_INTERNAL_SECRET` o `GRAPHQL_INTERNAL_SECRET`) para operaciones entre microservicios. |
| `X-Authenticated-User` | Gateway $\rightarrow$ Servicios | Interna | Identificador (`email`) del usuario autenticado resuelto mediante `/introspect`. |
| `X-Authenticated-Roles` | Gateway $\rightarrow$ Servicios | Interna | Lista separada por comas de roles activos (`user`, `admin`, `guest`). |

---

## 2. Matriz de Enrutamiento del API Gateway (`:9000`)

El API Gateway aplica una lista blanca estricta (`ALLOWED_ROUTES`), bloqueo de *path traversal* (`..`) y *Rate Limiting* de **60 solicitudes por minuto por IP** (`HTTP 429`).

| Verbo | Ruta Pública en Gateway | Servicio Destino | Ruta Interna | Política de Acceso |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/` | API Gateway | `/` | `public` (Healthcheck) |
| `POST` | `/api/v1/auth/register` | Auth (`:9001`) | `/register` | `public` |
| `POST` | `/api/v1/auth/login` | Auth (`:9001`) | `/login` | `public` |
| `POST` | `/api/v1/auth/logout` | Auth (`:9001`) | `/logout` | `authenticated` |
| `POST` | `/api/v1/auth/admin/users` | Auth (`:9001`) | `/admin/users` | `admin` |
| `GET` | `/api/v1/inventory/products` | Inventory (`:9002`) | `/products` | `public` |
| `GET` | `/api/v1/inventory/products/{productId}` | Inventory (`:9002`) | `/products/{productId}` | `public` |
| `POST` | `/api/v1/inventory/products` | Inventory (`:9002`) | `/products` | `admin` |
| `POST` | `/api/v1/orders/orders` | Orders (`:9003`) | `/orders` | `authenticated` |
| `GET` | `/api/v1/orders/orders` | Orders (`:9003`) | `/orders` | `authenticated` |
| `GET` | `/api/v1/orders/orders/{orderId}` | Orders (`:9003`) | `/orders/{orderId}` | `authenticated` |
| `POST` | `/api/v1/orders/orders/{orderId}/cancel` | Orders (`:9003`) | `/orders/{orderId}/cancel` | `authenticated` |
| `PATCH` | `/api/v1/orders/orders/{orderId}/status` | Orders (`:9003`) | `/orders/{orderId}/status` | `admin` |
| `GET` | `/api/v1/payments/transactions/{orderId}` | Payments (`:9005`) | `/transactions/{orderId}` | `authenticated` |
| `POST` | `/api/v1/graphql/graphql` | GraphQL (`:9004`) | `/graphql` | `authenticated` |

---

## 3. Contratos por Microservicio

### 3.1 Auth & Clients Service (`:9001`)

#### `POST /api/v1/auth/register` (`public`)
Registra un nuevo cliente con rol `user` por defecto.
* **Request Body (`RegisterRequest`):**
  ```json
  {
    "email": "cliente@ejemplo.cl",
    "password": "Password123!",
    "nombre": "Nombre Apellido",
    "rut": "12.345.678-5",
    "telefono": "+56912345678"
  }
  ```
  *Validaciones Pydantic:* `email` válido (`EmailStr`), `password` $\ge 6$ caracteres, `rut` validado con dígito verificador módulo 11 (opcional si viene vacío), `telefono` con formato `^\+?56\s?9\s?\d{8}$` (opcional si viene vacío).
* **Respuestas:**
  * `200 / 201`: `{"status": 201, "message": "Cliente registrado exitosamente", "client": {"id": "...", "email": "...", "nombre": "...", "roles": ["user"]}}`
  * `409 Conflict`: Correo electrónico duplicado.
  * `422 Unprocessable Entity`: Error de formato en email, RUT o teléfono.

#### `POST /api/v1/auth/login` (`public`)
Autentica credenciales y genera un token opaco en memoria con TTL (`TOKEN_LIFETIME_MINUTES = 30`). Incluye bloqueo temporal tras 5 intentos fallidos (`HTTP 429`).
* **Request Body (`LoginRequest`):**
  ```json
  {
    "username": "cliente1@test.cl",
    "password": "Test1234!"
  }
  ```
* **Respuestas:**
  * `200 OK`: `{"access_token": "<token>", "token_type": "bearer", "expires_in": 1800, "user": {"email": "...", "nombre": "...", "rut": "...", "telefono": "...", "roles": ["user"]}}`
  * `401 Unauthorized`: Credenciales inválidas.
  * `429 Too Many Requests`: Cuenta bloqueada temporalmente por intentos fallidos.

#### `POST /api/v1/auth/logout` (`authenticated`)
Revoca el token de sesión activo en memoria.
* **Request Body:** `{"token": "<access_token>"}`
* **Respuestas:** `200 OK` `{"status": 200, "message": "Sesión finalizada correctamente"}` | `401 Unauthorized` si el token ya no es válido.

#### `POST /api/v1/auth/admin/users` (`admin`)
Permite a un administrador crear cuentas con asignación explícita de roles (`["user"]` o `["admin"]`).
* **Request Body (`AdminCreateUserRequest`):** Extiende `RegisterRequest` agregando `"roles": ["admin"]`.
* **Respuestas:** `200 / 201` usuario creado | `403 Forbidden` si el solicitante no posee rol `admin` | `409 Conflict` si el email existe.

#### `POST /introspect` *(Contrato estrictamente interno Gateway $\rightarrow$ Auth)*
* **Request Body:** `{"token": "<access_token>"}`
* **Response `200 OK`:** `{"active": true, "user_id": "...", "username": "...", "roles": ["..."], "expires_at": "ISO-8601"}` o `{"active": false}`.

---

### 3.2 Inventory Service (`:9002`)

#### `GET /api/v1/inventory/products` (`public`)
Lista productos del catálogo. Soporta parámetros opcionales de consulta `?categoria=<str>&destacado=<bool>`.
* **Response `200 OK`:**
  ```json
  {
    "status": 200,
    "products": [
      {
        "productId": 1,
        "nombre": "Miel de Ulmo",
        "categoria": "mieles",
        "precio": 6500,
        "stock": 30,
        "destacado": true,
        "descripcion": "Aroma floral pronunciado y textura cremosa única.",
        "imagen": "img/mieles/miel1.png"
      }
    ]
  }
  ```

#### `GET /api/v1/inventory/products/{productId}` (`public`)
Obtiene el detalle de un producto por su identificador entero `productId`.
* **Respuestas:** `200 OK` `{"status": 200, "product": {...}}` | `404 Not Found`.

#### `POST /api/v1/inventory/products` (`admin`)
Crea un nuevo producto en `apicola_inventory.products`.
* **Request Body (`ProductSchema`):**
  ```json
  {
    "productId": 9,
    "nombre": "Miel de Azahar",
    "precio": 7200,
    "stock": 20,
    "categoria": "mieles",
    "destacado": false,
    "descripcion": "Cosecha primaveral",
    "imagen": "img/mieles/miel1.png"
  }
  ```
* **Respuestas:** `200 / 201` producto creado | `403 Forbidden` (no admin) | `409 Conflict` (`productId` duplicado) | `422 Unprocessable Entity` (`precio <= 0` o `stock < 0`).

#### `PATCH /products/{productId}/decrement-stock` y `PATCH /products/{productId}/restock` *(Internos)*
Exigen `X-Internal-Secret` (`ORDERS_INTERNAL_SECRET`). Cuerpo: `{"cantidad": 1}`.
* `decrement-stock` ejecuta actualización atómica condicional (`stock >= cantidad`) y retorna `409 Conflict` si no hay disponibilidad suficiente.

---

### 3.3 Orders Service (`:9003`)

#### `POST /api/v1/orders/orders` (`authenticated`)
Orquesta el flujo de compra completo: consulta precios oficiales y disponibilidad en `Inventory`, descuenta stock, procesa el cobro en `Payments` y persiste el pedido. Ejecuta compensación automática (`_restock` / `_void_payment`) ante cualquier fallo.
* **Request Body (`OrderCreateSchema`):**
  ```json
  {
    "cliente": {
      "nombre": "Cliente Uno",
      "rut": "11.111.111-1",
      "email": "cliente1@test.cl",
      "telefono": "+56987654321"
    },
    "despacho": {
      "direccion": "Av. Providencia 1234",
      "region": "Región Metropolitana",
      "comuna": "Santiago"
    },
    "items": [
      { "productId": 1, "cantidad": 2 }
    ],
    "metodoPago": "webpay",
    "simularRechazoPago": false
  }
  ```
* **Respuestas:**
  * `201 Created`: `{"status": 201, "message": "Pedido creado y pago confirmado en sandbox", "order": {"orderId": "AP-2026-...", "estadoPedido": "Pagado", "estadoPago": "Aprobado", "subtotal": 13000, "costoEnvio": 3500, "totalFinal": 16500, ...}}`
  * `200 OK`: Pedido recuperado por coincidencia de `Idempotency-Key`.
  * `400 Bad Request`: Carrito vacío o `Idempotency-Key` con formato inválido.
  * `402 Payment Required`: Pago rechazado por `Payments Service` (stock revertido).
  * `409 Conflict`: Stock insuficiente en `Inventory Service`.
  * `502 Bad Gateway`: `Inventory` o `Payments` no disponibles (compensación ejecutada).

#### `GET /api/v1/orders/orders` (`authenticated`)
Lista pedidos paginados (`?limit=20&skip=0`). Filtra automáticamente por `ownerEmail` para clientes y retorna la colección completa para `admin`.

#### `GET /api/v1/orders/orders/{orderId}` (`authenticated`)
Retorna el detalle de un pedido específico. Aplica control de propiedad (`ownerEmail == X-Authenticated-User` o rol `admin`), respondiendo `403 Forbidden` ante intentos de lectura de pedidos ajenos.

#### `POST /api/v1/orders/orders/{orderId}/cancel` (`authenticated`)
Cancela un pedido permitido (`Pagado` para cliente dueño; `Pagado` o `En Proceso` para `admin`), anula la transacción en `Payments` (`void`) y repone el stock en `Inventory` (`restock`).
* **Respuestas:** `200 OK` `{"status": 200, "message": "Pedido cancelado, pago anulado y stock repuesto", "orderId": "..."}` | `403 Forbidden` | `404 Not Found` | `409 Conflict` (estado no cancelable).

#### `PATCH /api/v1/orders/orders/{orderId}/status?nuevo_estado=<Estado>` (`admin`)
Avanza el estado logístico siguiendo la máquina de estados finitos: `Pendiente` $\rightarrow$ `Pagado` $\rightarrow$ `En Proceso` $\rightarrow$ `Enviado` $\rightarrow$ `Entregado`.

---

### 3.4 Payments Service — Sandbox (`:9005`)

#### `GET /api/v1/payments/transactions/{orderId}` (`authenticated`)
Consulta el comprobante de transacción asociado a un `orderId`, restringido al dueño (`ownerEmail`) o a un rol `admin`.
* **Response `200 OK`:**
  ```json
  {
    "status": 200,
    "transaction": {
      "transactionId": "TX-AP-B149A214E7D3",
      "orderId": "AP-2026-98A9F0F7D822",
      "ownerEmail": "cliente1@test.cl",
      "monto": 16500,
      "metodoPago": "webpay",
      "estado": "Aprobado",
      "creadoEn": "2026-12-08T21:19:19.111960+00:00"
    }
  }
  ```

#### `POST /transactions` y `POST /transactions/{orderId}/void` *(Internos)*
Exigen `X-Internal-Secret` (`ORDERS_INTERNAL_SECRET`). Garantizan unicidad por `orderId` mediante índice parcial en MongoDB y soportan simulación controlada de rechazo (`simularRechazo: true` $\rightarrow$ `HTTP 402`).

---

### 3.5 GraphQL Gateway (`:9004`)

* **Endpoint:** `POST /api/v1/graphql/graphql` (`authenticated`)
* **Esquema SDL completo:** Ver [`contracts/schema.graphql`](./schema.graphql).
* **Ejemplo de operación (`resumenPedido`):**
  ```graphql
  query ResumenPedido($orderId: String!) {
    resumenPedido(orderId: $orderId) {
      orderId
      estadoPedido
      estadoPago
      totalFinal
      inventarioDisponible
      cliente { nombre email }
      despacho { direccion comuna region }
      items { productId nombre cantidad precio }
      productosCatalogoRelacionados { productId nombre stock }
    }
  }
  ```