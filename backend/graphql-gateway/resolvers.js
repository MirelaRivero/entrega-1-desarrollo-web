const fetch = (...args) => import('node-fetch').then(({ default: fetch }) => fetch(...args));

const INVENTORY_SERVICE = process.env.INVENTORY_SERVICE_URL || 'http://127.0.0.1:9002';
const ORDERS_SERVICE = process.env.ORDERS_SERVICE_URL || 'http://127.0.0.1:9003';
const INTERNAL_SECRET = process.env.GRAPHQL_INTERNAL_SECRET || process.env.INTERNAL_SERVICE_SECRET;

const resolvers = {
    Query: {
        catalogoProductos: async (_, { categoria }) => {
                const url = categoria
                    ? `${INVENTORY_SERVICE}/products?categoria=${encodeURIComponent(categoria)}` 
                    : `${INVENTORY_SERVICE}/products`;
                const res = await fetch(url, {
                    headers: {'X-Internal-Secret': INTERNAL_SECRET}
                });
                if (!res.ok) {
                    throw new Error(`Error en Inventory Service (HTTP ${res.status})`);
                }
                const json = await res.json();
                return json.products || [];
        },

        resumenPedido: async (_, { orderId }, context) => {
            // 1. Consultar pedido en Orders Service propagando usuario y roles
            const resOrder = await fetch(`${ORDERS_SERVICE}/orders/${encodeURIComponent(orderId)}`, {
                headers: {
                    'X-Internal-Secret': INTERNAL_SECRET,
                    'X-Internal-Caller': 'graphql-gateway',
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
            let inventarioDisponible = true;
            try {
                const resInv = await fetch(`${INVENTORY_SERVICE}/products`, {
                    headers: { 'X-Internal-Secret': INTERNAL_SECRET }
                });
                if (resInv.ok) {
                    const invJson = await resInv.json();
                    const idsPedido = new Set((order.items || []).map(i => i.productId));
                    productosRelacionados = (invJson.products || []).filter(p => idsPedido.has(p.productId));
                } else {
                    inventarioDisponible = false;
                }
            } catch (err) {
                inventarioDisponible = false;
                console.error('[GRAPHQL] Advertencia: Inventory Service no respondió durante agregación:', err.message);
            }

            return {
                ...order,
                productosCatalogoRelacionados: productosRelacionados,
                inventarioDisponible
            };
        }
    }
};

module.exports = resolvers;
