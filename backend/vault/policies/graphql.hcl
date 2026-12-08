# Política del servicio "graphql": solo puede LEER su propia ruta de secretos.
path "secret/data/apicola/graphql" {
  capabilities = ["read"]
}
