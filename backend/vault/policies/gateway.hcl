# Política del servicio "gateway": solo puede LEER su propia ruta de secretos.
path "secret/data/apicola/gateway" {
  capabilities = ["read"]
}
