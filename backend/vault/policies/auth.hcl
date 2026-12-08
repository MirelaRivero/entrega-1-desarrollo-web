# Política del servicio "auth": solo puede LEER su propia ruta de secretos.
path "secret/data/apicola/auth" {
  capabilities = ["read"]
}
