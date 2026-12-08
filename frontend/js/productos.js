const API_GATEWAY_URL = "http://localhost:9000";

const responseAPI = {
                "status": 0,
                "message": "",
                "data": []
            };

async function obtenerProductosAPI(categoria = null) {
    let url = `${API_GATEWAY_URL}/api/v1/inventory/products`;
    if (categoria && categoria !== "todos") {
        url += `?categoria=${encodeURIComponent(categoria)}`;
    }

    const resp = await fetch(url);
    if (!resp.ok) {
        throw new Error(`Error consultando inventario (HTTP ${resp.status})`);
    }

    const json = await resp.json();
    const productosNormalizados = (json.products || []).map(p => ({
        ...p,
        id: p.productId // Compatibilidad directa con carrito.js
    }));

    responseAPI.status = json.status || 200;
    responseAPI.message = "Productos obtenidos desde Inventory Service";
    responseAPI.data = productosNormalizados;
    return productosNormalizados;
}

async function obtenerProductoPorIdAPI(productId) {
    const resp = await fetch(`${API_GATEWAY_URL}/api/v1/inventory/products/${encodeURIComponent(productId)}`);
    if (!resp.ok) {
        throw new Error(`Producto no encontrado (HTTP ${resp.status})`);
    }
    const json = await resp.json();
    const prod = json.product;
    
    const normalizado = { 
        ...prod, 
        id: prod.productId 
    };
    
    if (!responseAPI.data.some(p => p.id === normalizado.id)) {
        responseAPI.data.push(normalizado);
    }

    return normalizado;

}