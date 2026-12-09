# ==============================================================================
# Contrato GraphQL — Apícola Dorada (GraphQL Gateway :9004)
# Versión: v1.0.0-eval3
# Reglas de seguridad activas (Apollo Server 3):
#   - MAX_QUERY_DEPTH  = 4
#   - MAX_QUERY_FIELDS = 40
#   - Introspection    = false (deshabilitada en ejecución)
#   - Autenticación    = Requiere X-Gateway-Secret + sesión válida vía API Gateway
# ==============================================================================

type Producto {
    productId: Int!
    nombre: String!
    categoria: String!
    precio: Int!
    stock: Int
    destacado: Boolean
    descripcion: String
    imagen: String
}

type ItemPedido {
    productId: Int!
    nombre: String!
    precio: Int!
    cantidad: Int!
}

type ClienteInfo {
    nombre: String!
    email: String!
    rut: String!
    telefono: String!
}

type DespachoInfo {
    direccion: String!
    region: String!
    comuna: String!
}

type PedidoResumen {
    orderId: String!
    ownerEmail: String
    cliente: ClienteInfo!
    despacho: DespachoInfo!
    items: [ItemPedido!]!
    subtotal: Int!
    costoEnvio: Int!
    totalFinal: Int!
    estadoPedido: String!
    estadoPago: String
    creadoEn: String
    productosCatalogoRelacionados: [Producto!]
    inventarioDisponible: Boolean!
}

type Query {
    """
    Agregación de Orders Service (:9003) e Inventory Service (:9002).
    Conserva control de propiedad: solo el dueño del pedido o un rol 'admin'
    puede consultarlo. Si Inventory no responde, degrada elegantemente
    retornando inventarioDisponible = false.
    """
    resumenPedido(orderId: String!): PedidoResumen

    """
    Consulta rápida al catálogo de Inventory Service (:9002), filtrable por categoría.
    """
    catalogoProductos(categoria: String): [Producto!]!
}