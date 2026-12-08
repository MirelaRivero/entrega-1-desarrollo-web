# Política del servicio "inventory": solo puede LEER su propia ruta de secretos.
path "secret/data/apicola/inventory" {
  capabilities = ["read"]
}
