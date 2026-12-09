# Apícola Dorada — Plataforma E-Commerce & Arquitectura de Microservicios

**Evaluación Unidad 3 — Integración Frontend-Backend y Validación Basada en Evidencias**  
**Equipo:** XP10 – Sección 2 (Mirela Rivero)  
**Versión evaluada:** `v1.0-eval3` **Rama:** `main` · **Commit (`HEAD`):** `<0f4d856ec378e98d9f6dd8ae491f5b7c482964d8>`

---

## 1. Descripción General y Arquitectura

**Apícola Dorada** es una aplicación web de comercio electrónico orientada a la comercialización de mieles y productos apícolas. El sistema implementa una arquitectura distribuida compuesta por un frontend estático responsivo desacoplado de un backend basado en microservicios, protegido mediante un API Gateway perimetral, gestión centralizada de secretos con HashiCorp Vault y agregación de datos vía GraphQL.

### Componentes del Sistema

| Componente | Tecnología | Puerto | Rol y Clasificación |
| :--- | :--- | :---: | :--- |
| **Frontend Web** | HTML5, JavaScript (ES6+), Bootstrap 5.3.8 | `8080` | **Real.** Interfaz responsiva (catálogo, carrito, checkout, modales de sesión y seguimiento). |
| **API Gateway** | Python 3.13, FastAPI, Uvicorn | `9000` | **Real.** Frontera perimetral: CORS, Rate Limiting, listas blancas de rutas, introspección de tokens, RBAC y `X-Correlation-ID`. |
| **Auth & Clients** | Python, FastAPI, `passlib[bcrypt]`, MongoDB | `9001` | **Real.** Registro con validación Pydantic (RUT/teléfono), login, revocación de sesión e introspección interna. |
| **Inventory Service** | Python, FastAPI, MongoDB | `9002` | **Real.** Gestión de catálogo, consulta pública y reserva/reposición transaccional de stock. |
| **Orders Service** | Python, FastAPI, MongoDB | `9003` | **Real.** Orquestación de compra (Saga), recálculo oficial de precios en servidor, idempotencia y cancelación con rollback. |
| **GraphQL Gateway** | Node.js, Express, Apollo Server 3 | `9004` | **Real.** Agregación de consultas (`resumenPedido`), preservación de permisos, degradación elegante y límites de profundidad/complejidad. |
| **Payments Service** | Python, FastAPI, MongoDB | `9005` | **Doble de prueba (Sandbox).** Simulación de pasarela de pago con idempotencia, aprobación, rechazo controlado y anulación (`void`). |
| **HashiCorp Vault** | `hashicorp/vault:1.17` (Docker, modo dev) | `8200` | **Real (entorno dev).** Entrega dinámica de secretos segmentados por microservicio mediante autenticación **AppRole** y auditoría. |
| **MongoDB** | MongoDB Community Local | `27017` | **Real (local).** Persistencia aislada por dominio (`apicola_auth`, `apicola_inventory`, `apicola_orders`, `apicola_payments`). |

### Decisiones de Arquitectura y Alcance (Componentes Condicionales)
* **gRPC y Analítica (ADR-001):** Se mantiene la decisión de no incorporar servicios de analítica ni canales de streaming gRPC. El dominio transaccional se resuelve íntegramente mediante contratos REST/JSON síncronos y consultas agregadas GraphQL sobre HTTP.
* **Pasarela de Pagos:** `Payments Service` opera como un microservicio real con persistencia en MongoDB, pero actúa como **doble de prueba (Sandbox)** mediante el parámetro `simularRechazoPago` para validar flujos de error y compensación sin conexión a un adquirente bancario externo.

---

## 2. Estructura del Repositorio

```text
entrega-1-desarrollo-web/
├── apicola-dorada.dsl               # Modelo arquitectónico (Structurizr DSL)
├── README.md                        # Guía de despliegue, configuración y reproducibilidad
├── frontend/                        # Aplicación cliente (HTML / CSS / JS)
│   ├── index.html                   # Portada y productos destacados
│   ├── productos.html               # Catálogo filtrable por categoría
│   ├── detalle-producto.html        # Ficha de producto y control de stock
│   ├── checkout.html                # Flujo de compra, idempotencia y simulación sandbox
│   ├── contacto.html / empresa.html / tiendas.html
│   ├── estilos/estilos.css
│   └── js/
│       ├── app-integracion.js       # Auth, RBAC admin y consultas GraphQL (con escape XSS)
│       ├── carrito.js               # Gestión de carrito local y validación de stock máximo
│       ├── productos.js             # Consumo de catálogo desde API Gateway
│       └── validaciones.js          # Validación preventiva de RUT y teléfono en cliente
└── backend/
    ├── .env.example                 # Plantilla de configuración sin secretos
    ├── docker-compose.vault.yml     # Despliegue de HashiCorp Vault + contenedor vault-init
    ├── secrets_loader.py            # Cliente AppRole para inyección de secretos en memoria
    ├── seed.py                      # Script de inicialización y restauración de estado
    ├── apigateway/
    │   ├── gateway.py               # API Gateway (:9000)
    │   └── requirements.txt
    ├── graphql-gateway/
    │   ├── index.js                 # Apollo Server (:9004)
    │   ├── vaultSecrets.js          # Carga de credenciales AppRole en Node.js
    │   └── package.json
    ├── services/
    │   ├── authclients/             # Auth Service (:9001)
    │   ├── inventory/               # Inventory Service (:9002)
    │   ├── orders/                  # Orders Service (:9003)
    │   └── payments/                # Payments Service (:9005)
    └── vault/
        ├── root.env.example         # Plantilla de token raíz de desarrollo
        ├── init/                    # Scripts de aprovisionamiento de políticas y AppRoles
        └── policies/                # Políticas HCL de mínimo privilegio por servicio
```

---

## 3. Requisitos Previos e Instalación

### Software Requerido
* **Python:** `3.11+` (probado en Python `3.13`)
* **Node.js:** `18+` (con `npm`)
* **MongoDB Community Server:** ejecutándose localmente en `mongodb://localhost:27017`
* **Docker Desktop / Docker Compose:** operativo para levantar HashiCorp Vault

### Instalación de Dependencias

1. **Dependencias de los servicios Python** (desde la carpeta `backend/`):
   ```bash
   pip install -r apigateway/requirements.txt
   pip install -r services/authclients/requirements.txt
   pip install -r services/inventory/requirements.txt
   pip install -r services/orders/requirements.txt
   pip install -r services/payments/requirements.txt
   pip install python-dotenv email-validator
   ```

2. **Dependencias del GraphQL Gateway** (desde `backend/graphql-gateway/`):
   ```bash
   npm install
   ```

---

## 4. Configuración Sin Secretos y Arranque del Entorno

El repositorio **no contiene credenciales reales ni secretos embebidos**. Todas las claves internas (`AUTH_INTROSPECTION_SECRET`, `GATEWAY_BACKEND_SECRET`, `ORDERS_INTERNAL_SECRET`, `GRAPHQL_INTERNAL_SECRET`) se generan dinámicamente en **HashiCorp Vault** y son leídas en memoria al iniciar cada servicio.

### Paso 1: Preparar archivos de entorno locales
Desde la carpeta `backend/`:
```bash
cp .env.example .env
cp vault/root.env.example vault/root.env
```
Edita `backend/vault/root.env` y asigna un token ficticio de desarrollo local (por ejemplo, `VAULT_DEV_ROOT_TOKEN_ID=root-dev-apicola`).

### Paso 2: Levantar HashiCorp Vault y generar credenciales AppRole
Desde `backend/`:
```bash
docker compose -f docker-compose.vault.yml up -d
docker compose -f docker-compose.vault.yml logs vault-init
```
*Verificación:* El log de `vault-init` debe confirmar la creación de las políticas HCL, secretos KV v2 y archivos de credenciales AppRole en `backend/vault/creds/*.json` (excluidos de Git), sin imprimir valores secretos en consola.  
*(Nota: Las credenciales AppRole tienen un TTL de 24 horas; si expiran o si se reinicia el contenedor de Vault, se debe volver a ejecutar `vault-init` y reiniciar los servicios).*

### Paso 3: Cargar datos ficticios iniciales (`seed.py`)
Desde `backend/`:
```bash
python seed.py
```
Este script limpia las bases de datos de prueba e inserta el catálogo inicial de **8 productos** (IDs `1` al `8`, donde el ID `8` posee `stock: 1` para pruebas de límite) y las **3 cuentas de prueba** por rol.

### Paso 4: Iniciar los microservicios en orden
Abrir una terminal independiente por cada servicio (todos los comandos relativos a `backend/`):

1. **Auth & Clients (`:9001`):**
   ```bash
   python services/authclients/authclients.py
   ```
2. **Inventory Service (`:9002`):**
   ```bash
   python services/inventory/inventory.py
   ```
3. **Orders Service (`:9003`):**
   ```bash
   python services/orders/orders.py
   ```
4. **Payments Service (`:9005`):**
   ```bash
   python services/payments/payments.py
   ```
5. **GraphQL Gateway (`:9004`):**
   ```bash
   cd graphql-gateway && node index.js
   ```
6. **API Gateway (`:9000`):**
   ```bash
   python apigateway/gateway.py
   ```

*Verificación:* Cada servicio imprimirá al arrancar `[SECRETS] '<servicio>': N secretos cargados -> ...` listando únicamente los nombres de las variables inyectadas.

### Paso 5: Levantar el Frontend (`:8080`)
Desde la carpeta `frontend/`:
```bash
python -m http.server 8080
```
Acceder en el navegador a **`http://localhost:8080/index.html`** (y documentación OpenAPI del gateway en **`http://localhost:9000/docs`**).

---

## 5. Cuentas de Prueba y Restauración del Estado Inicial

### Cuentas Preconfiguradas (`seed.py`)

| Rol | Correo Electrónico | Contraseña | Propósito en Validación |
| :--- | :--- | :--- | :--- |
| **Visitante** | *(Sin sesión)* | — | Consulta pública de catálogo y verificación de rechazos `401`. |
| **Cliente** | `cliente1@test.cl` | `Test1234!` | Flujo de checkout, idempotencia, cancelación y consulta GraphQL propia. |
| **Cliente** | `cliente2@test.cl` | `Test1234!` | Pruebas de aislamiento de recursos / IDOR (`403` al consultar pedido ajeno). |
| **Administrador** | `admin@test.cl` | `Test1234!` | Alta de productos en inventario y cambio de estado de pedidos (`RBAC`). |

### Procedimiento de Restauración entre Ejecuciones (`RUN01` / `RUN02`)
Para repetir las pruebas desde un estado limpio y reproducible:
1. Ejecutar `python backend/seed.py` para restaurar los 8 productos (con stock original) y eliminar pedidos y transacciones previas.
2. Reiniciar los procesos de **Auth (`:9001`)** y **API Gateway (`:9000`)** para limpiar sesiones activas en memoria y contadores de *Rate Limiting*.
3. Limpiar `localStorage` en el navegador (`apicola_token`, `apicola_user`, `carritoMiel`) o abrir una ventana limpia.

---

## 6. Controles de Seguridad y Resiliencia Implementados

* **Aislamiento de Red y Secretos por Tramo:** Ningún microservicio privado acepta peticiones sin la cabecera interna correspondiente (`X-Gateway-Secret`, `X-Gateway-Auth-Secret` o `X-Internal-Secret`), comparadas en tiempo constante (`secrets.compare_digest`).
* **Validación Estricta en Servidor:** Esquemas Pydantic en `Auth` (módulo 11 para RUT chileno y formato `+569XXXXXXXX`) y recálculo de precios desde `Inventory` en `Orders` (ignorando precios enviados por el cliente).
* **Consistencia Transaccional (Saga + Compensación):** Si el pago en `Payments` es rechazado (`HTTP 402`) o falla una dependencia (`HTTP 502`), `Orders` ejecuta automáticamente el reabastecimiento (`PATCH /restock`) en `Inventory`.
* **Idempotencia y Protección contra Abuso:** Cabecera `Idempotency-Key` en creación de pedidos y pagos; *Rate Limiting* por IP en el API Gateway (`HTTP 429`); límite de profundidad (`MAX_QUERY_DEPTH = 4`) y complejidad (`MAX_QUERY_FIELDS = 40`) en GraphQL.
* **Trazabilidad End-to-End:** Propagación y generación de `X-Correlation-ID` desde el API Gateway hacia todos los microservicios y logs de consola.

---

## 7. Limitaciones Conocidas del Entorno Evaluado

* **Entorno Local y Datos Sintéticos:** Validación ejecutada en entorno local (`127.0.0.1`) sin medición de rendimiento bajo carga masiva.
* **Vault en Modo Desarrollo:** Almacenamiento en memoria sin TLS y tokens AppRole con vigencia de 24 horas.
* **Pasarela de Pago Simulada:** `Payments Service` valida el contrato de integración y compensación, pero no conecta con una pasarela bancaria productiva.
* **Emulación Responsiva:** Las pruebas móviles (`390×844`) fueron realizadas mediante emulación en Chrome DevTools y no sobre dispositivos físicos.
* **Flujos Solo API:** Operaciones administrativas de cambio de estado (`PATCH /orders/{id}/status`), cancelación (`POST /orders/{id}/cancel`), historial general (`GET /orders`), consulta de transacciones y alta de usuarios admin se validan directamente contra el API Gateway al no contar con vista dedicada en el frontend.