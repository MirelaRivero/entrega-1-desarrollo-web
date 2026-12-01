const fetch = (...args) => import('node-fetch').then(({ default: fetch }) => fetch(...args));

const INVENTORY_SERVICE = process.env.URL_INVENTORY || 'http://127.0.0.1:9002';
const ORDERS_SERVICE = process.env.URL_ORDERS || 'http://127.0.0.1:9003';
const BACKEND_SECRET = process.env.BACKEND_SHARED_SECRET || 'sc-backend-secret-2026';

const resolvers = {
    Query: {
        catalogoProductos: async (_, { categoria }) => {
            try {
                const url = categoria
                    ? `${INVENTORY_SERVICE}/products?categoria=${encodeURIComponent(categoria)}` 
                    : `${INVENTORY_SERVICE}/products`;
                const res = await fetch(url, {
                    headers: {'X-Gateway-Secret': BACKEND_SECRET}
                });
                if (!res.ok) {
                    throw new Error(`Error en Inventory Service (HTTP ${res.status})`);
                }
                const json = await res.json();
                return json.products || [];
            } catch (error) {
                console.error('Error consultando catalogo en GraphQL:', error);
                return [];
            }
        },

        resumenPedido: async (_, { orderId }, context) => {
            // 1. Consultar pedido en Orders Service propagando usuario y roles
            const resOrder = await fetch(`${ORDERS_SERVICE}/orders/${encodeURIComponent(orderId)}`, {
                headers: {
                    'X-Gateway-Secret': BACKEND_SECRET,
                    'X-Authenticated-User': context.user || 'guest',
                    'X-Authenticated-Roles': context.roles || ''
                }
            });

            if (resOrder.status === 403) {
                throw new Error('Acceso denegado: no tienes permisos para ver este pedido.');
            }
            if (resOrder.status === 404) {
                throw new Error(`El pedido '${orderId}' no existe en la base de datos.`);
            }
            if (!resOrder.ok) {
                throw new Error(`Orders Service no disponible (HTTP ${resOrder.status})`);
            }

            const orderJson = await resOrder.json();
            const order = orderJson.order;

            // 2. Agregación con segundo subsistema (Inventory Service)
            let productosRelacionados = [];
            try {
                const resInv = await fetch(`${INVENTORY_SERVICE}/products`, {
                    headers: { 'X-Gateway-Secret': BACKEND_SECRET }
                });
                if (resInv.ok) {
                    const invJson = await resInv.json();
                    const idsPedido = new Set((order.items || []).map(i => i.productId));
                    productosRelacionados = (invJson.products || []).filter(p => idsPedido.has(p.productId));
                }
            } catch (err) {
                console.error('[GRAPHQL] Advertencia: Inventory Service no respondió durante agregación:', err.message);
            }

            return {
                ...order,
                productosCatalogoRelacionados: productosRelacionados
            };
        }
    }
};

module.exports = resolvers;
