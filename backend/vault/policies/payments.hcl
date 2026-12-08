# Política del servicio "payments": solo puede LEER su propia ruta de secretos.
path "secret/data/apicola/payments" {
  capabilities = ["read"]
}
