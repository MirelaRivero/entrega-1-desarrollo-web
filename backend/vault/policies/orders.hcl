# Política del servicio "orders": solo puede LEER su propia ruta de secretos.
path "secret/data/apicola/orders" {
  capabilities = ["read"]
}
