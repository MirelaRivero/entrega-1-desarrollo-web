const GATEWAY_BASE = "http://localhost:9000";

function getSesionActual() {
    const token = localStorage.getItem("apicola_token");
    const userStr = localStorage.getItem("apicola_user");
    const user = userStr ? JSON.parse(userStr) : null;
    return { token, user };
}
function limpiarAlertasModal() {
    const alertaAuth = document.getElementById("alertaAuthModal");
    const alertaAdmin = document.getElementById("alertaAdminProd");
    if (alertaAuth) {
        alertaAuth.className = "alert d-none";
        alertaAuth.innerText = "";
    }
    if (alertaAdmin) {
        alertaAdmin.className = "alert d-none";
        alertaAdmin.innerText = "";
    }

    const formLogin = document.getElementById("formLoginModal");
    const formRegistro = document.getElementById("formRegistroModal");
    if (formLogin) formLogin.reset();
    if (formRegistro) formRegistro.reset();
}

function refrescarNavbarSesion() {
    const { token, user } = getSesionActual();
    const badgeNav = document.getElementById("badgeUsuarioNav");
    const seccionLogueado = document.getElementById("panelUsuarioLogueado");
    const seccionFormularios = document.getElementById("panelFormulariosAuth");
    const infoUsuarioTexto = document.getElementById("infoUsuarioModal");

    if (token && user) {
        const rolesTexto = Array.isArray(user.roles) ? user.roles.join(", ") : "user";
        if (badgeNav) {
            badgeNav.className = "badge bg-success ms-1";
            badgeNav.innerText = user.email;
        }
        if (seccionLogueado) seccionLogueado.classList.remove("d-none");
        if (seccionFormularios) seccionFormularios.classList.add("d-none");
        if (infoUsuarioTexto) {
            infoUsuarioTexto.innerHTML = `
                <strong>Usuario:</strong> ${user.nombre || user.email} (${user.email})<br>
                <strong>Roles activos:</strong> <span class="badge bg-primary">${rolesTexto}</span>
            `;
        }
    } else {
        if (badgeNav) {
            badgeNav.className = "badge bg-secondary ms-1";
            badgeNav.innerText = "Invitado";
        }
        if (seccionLogueado) seccionLogueado.classList.add("d-none");
        if (seccionFormularios) seccionFormularios.classList.remove("d-none");
    }
}

async function loginDesdeModal(event) {
    event.preventDefault();
    const email = document.getElementById("loginEmailModal").value.trim();
    const password = document.getElementById("loginPwdModal").value;
    const alerta = document.getElementById("alertaAuthModal");

    try {
        const resp = await fetch(`${GATEWAY_BASE}/api/v1/auth/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username: email, password })
        });
        const data = await resp.json();

        if (!resp.ok) {
            alerta.className = "alert alert-danger py-2";
            alerta.innerText = data.detail || "Credenciales inválidas";
            alerta.classList.remove("d-none");
            return;
        }

        localStorage.setItem("apicola_token", data.access_token);
        localStorage.setItem("apicola_user", JSON.stringify(data.user || { email, roles: ["user"] }));
        limpiarAlertasModal();
        alerta.className = "alert alert-success py-2";
        alerta.innerText = "Sesión iniciada correctamente.";
        alerta.classList.remove("d-none");
        refrescarNavbarSesion();
        if (typeof actualizarEstadoSesion === "function") actualizarEstadoSesion();
    } catch (err) {
        alerta.className = "alert alert-danger py-2";
        alerta.innerText = "Error de conexión con API Gateway.";
        alerta.classList.remove("d-none");
    }
}

function abrirModalGraphQL() {
    const modalEl = document.getElementById("modalSeguimientoGraphQL");
    const modal = bootstrap.Modal.getOrCreateInstance(modalEl, { backdrop: true, keyboard: true });
    modal.show();
}

async function registrarDesdeModal(event) {
    event.preventDefault();
    const nombre = document.getElementById("regNombreModal").value.trim();
    const email = document.getElementById("regEmailModal").value.trim();
    const rut = document.getElementById("regRutModal").value.trim();
    const telefono = document.getElementById("regTelModal").value.trim();
    const password = document.getElementById("regPwdModal").value;
    const alerta = document.getElementById("alertaAuthModal");

    try {
        const resp = await fetch(`${GATEWAY_BASE}/api/v1/auth/register`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email, password, nombre, rut, telefono })
        });
        const data = await resp.json();

        if (!resp.ok) {
            alerta.className = "alert alert-danger py-2";
            alerta.innerText = data.detail || "Error al registrar usuario";
            alerta.classList.remove("d-none");
            return;
        }

        alerta.className = "alert alert-success py-2";
        alerta.innerText = "Cuenta creada en MongoDB. Ahora puedes iniciar sesión.";
        alerta.classList.remove("d-none");
    } catch (err) {
        alerta.className = "alert alert-danger py-2";
        alerta.innerText = "Error de conexión con API Gateway.";
        alerta.classList.remove("d-none");
    }
}

async function cerrarSesionGlobal() {
    const { token } = getSesionActual();
    if (token) {
        try {
            await fetch(`${GATEWAY_BASE}/api/v1/auth/logout`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Authorization": `Bearer ${token}`
                },
                body: JSON.stringify({ token })
            });
        } catch (e) {
            console.warn("Logout remoto omitido:", e);
        }
    }
    localStorage.removeItem("apicola_token");
    localStorage.removeItem("apicola_user");
    refrescarNavbarSesion();
    localStorage.removeItem("apicola_token");
    localStorage.removeItem("apicola_user");
    refrescarNavbarSesion();
    limpiarAlertasModal();
    if (typeof actualizarEstadoSesion === "function") actualizarEstadoSesion();
}

async function crearProductoAdmin(event) {
    event.preventDefault();
    const { token } = getSesionActual();
    const alerta = document.getElementById("alertaAdminProd");

    if (!token) {
        alerta.className = "alert alert-danger py-2 mt-2";
        alerta.innerText = "Debes iniciar sesión primero.";
        alerta.classList.remove("d-none");
        return;
    }

    const payload = {
        productId: parseInt(document.getElementById("adminProdId").value),
        nombre: document.getElementById("adminProdNombre").value.trim(),
        categoria: document.getElementById("adminProdCat").value,
        precio: parseInt(document.getElementById("adminProdPrecio").value),
        stock: parseInt(document.getElementById("adminProdStock").value),
        descripcion: "Producto agregado desde panel administrativo.",
        imagen: "img/mieles/miel1.png",
        destacado: false
    };

    try {
        const resp = await fetch(`${GATEWAY_BASE}/api/v1/inventory/products`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${token}`
            },
            body: JSON.stringify(payload)
        });
        const data = await resp.json();

        if (!resp.ok) {
            alerta.className = "alert alert-danger py-2 mt-2";
            alerta.innerText = `HTTP ${resp.status}: ${data.detail || "Acción denegada"}`;
            alerta.classList.remove("d-none");
            return;
        }

        alerta.className = "alert alert-success py-2 mt-2";
        alerta.innerText = `Producto '${data.product.nombre}' creado en Inventory Service.`;
        alerta.classList.remove("d-none");
    } catch (err) {
        alerta.className = "alert alert-danger py-2 mt-2";
        alerta.innerText = "Error de comunicación con API Gateway.";
        alerta.classList.remove("d-none");
    }
}

async function consultarPedidoGraphQL(event) {
    event.preventDefault();
    const orderId = document.getElementById("inputOrderIdGraphQL").value.trim();
    const contenedor = document.getElementById("resultadoGraphQL");
    const { token } = getSesionActual();

    if (!token) {
        contenedor.innerHTML = `<div class="alert alert-warning">Inicia sesión primero para consultar tu pedido vía GraphQL.</div>`;
        return;
    }

    contenedor.innerHTML = `<div class="text-center text-muted py-3">Consultando GraphQL Gateway (Orders + Inventory)...</div>`;

    const query = `
        query ObtenerResumen($id: String!) {
            resumenPedido(orderId: $id) {
                orderId
                estadoPedido
                estadoPago
                totalFinal
                cliente { nombre email telefono }
                despacho { direccion comuna region }
                items { productId nombre precio cantidad }
                productosCatalogoRelacionados { productId nombre stock categoria }
            }
        }
    `;

    try {
        const resp = await fetch(`${GATEWAY_BASE}/api/v1/graphql/graphql`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${token}`
            },
            body: JSON.stringify({
                query,
                variables: { id: orderId }
            })
        });

        const json = await resp.json();
        if (!resp.ok || json.errors) {
            const msg = json.errors ? json.errors[0].message : (json.detail || `Error HTTP ${resp.status}`);
            contenedor.innerHTML = `<div class="alert alert-danger mb-0"><strong>Rechazo / Error GraphQL:</strong> ${msg}</div>`;
            return;
        }

        const p = json.data.resumenPedido;
        if (!p) {
            contenedor.innerHTML = `<div class="alert alert-warning mb-0">No se encontró información para el pedido ${orderId}.</div>`;
            return;
        }

        const itemsHtml = p.items.map(i => `<li>${i.nombre} (${i.cantidad} un.) - $${i.precio.toLocaleString('es-CL')}</li>`).join("");
        const stockRelHtml = (p.productosCatalogoRelacionados || [])
            .map(r => `<span class="badge bg-info text-dark me-1">${r.nombre}: ${r.stock} en stock</span>`)
            .join("");

        contenedor.innerHTML = `
            <div class="card border-success">
                <div class="card-header bg-success text-white fw-bold d-flex justify-content-between">
                    <span>Pedido #${p.orderId}</span>
                    <span>${p.estadoPedido}</span>
                </div>
                <div class="card-body">
                    <p class="mb-1"><strong>Cliente:</strong> ${p.cliente.nombre} (${p.cliente.email})</p>
                    <p class="mb-1"><strong>Despacho:</strong> ${p.despacho.direccion}, ${p.despacho.comuna}</p>
                    <p class="mb-2"><strong>Pago:</strong> ${p.estadoPago || 'Confirmado'} | <strong>Total:</strong> $${p.totalFinal.toLocaleString('es-CL')}</p>
                    <hr>
                    <strong class="d-block mb-1">Ítems del Pedido (Orders Service):</strong>
                    <ul class="mb-2">${itemsHtml}</ul>
                    <strong class="d-block mb-1">Disponibilidad Actual (Inventory Service agregado por GraphQL):</strong>
                    <div>${stockRelHtml || '<small class="text-muted">Sin datos de inventario</small>'}</div>
                </div>
            </div>
        `;
    } catch (err) {
        contenedor.innerHTML = `<div class="alert alert-danger mb-0">Error conectando con GraphQL Gateway.</div>`;
    }
}

document.addEventListener("DOMContentLoaded", () => {
    refrescarNavbarSesion();
    const modalCuenta = document.getElementById("myModal");
    if (modalCuenta) {
        modalCuenta.addEventListener("hidden.bs.modal", limpiarAlertasModal);
    }
});