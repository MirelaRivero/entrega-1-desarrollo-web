#!/bin/sh
# Inicializa Vault para Apícola Dorada:
#   1. Habilita el audit log (evidencia de quién leyó qué).
#   2. Habilita AppRole y crea un rol + política por microservicio.
#   3. Genera secretos aleatorios con Vault y los guarda en secret/apicola/<servicio>.
#   4. Escribe la credencial AppRole de cada servicio en /vault/creds/<servicio>.json.
# Es re-ejecutable: cada ejecución ROTA los secretos y las credenciales (reinicia los servicios después).
set -eu

: "${VAULT_DEV_ROOT_TOKEN_ID:?Falta VAULT_DEV_ROOT_TOKEN_ID en vault/root.env}"
export VAULT_TOKEN="$VAULT_DEV_ROOT_TOKEN_ID"
MONGO_URI_SERVICES="${MONGO_URI_SERVICES:-mongodb://localhost:27017/}"
SERVICES="gateway auth inventory orders payments graphql"

echo "[vault-init] Esperando a Vault en $VAULT_ADDR ..."
until vault status >/dev/null 2>&1; do sleep 1; done

# 1. Audit log (los valores de los secretos quedan como HMAC, nunca en claro)
if ! vault audit list 2>/dev/null | grep -q '^file/'; then
  vault audit enable file file_path=/vault/logs/audit.log >/dev/null
  echo "[vault-init] Audit log habilitado en /vault/logs/audit.log"
fi

# 2. AppRole + políticas (una por servicio, solo lectura de su propia ruta)
if ! vault auth list | grep -q '^approle/'; then
  vault auth enable approle >/dev/null
  echo "[vault-init] Método de autenticación AppRole habilitado"
fi

for svc in $SERVICES; do
  vault policy write "apicola-$svc" "/vault/policies/$svc.hcl" >/dev/null
  vault write "auth/approle/role/$svc" \
    token_policies="apicola-$svc" \
    token_ttl=15m token_max_ttl=1h \
    secret_id_ttl=24h secret_id_num_uses=0 >/dev/null
done
echo "[vault-init] Políticas y roles AppRole creados: $SERVICES"

# 3. Secretos generados por Vault (32 bytes aleatorios en hex)
rand() { vault write -field=random_bytes sys/tools/random/32 format=hex; }

AUTH_INTROSPECTION_SECRET=$(rand)   # gateway <-> auth
GATEWAY_BACKEND_SECRET=$(rand)      # gateway -> inventory, orders, payments, graphql
ORDERS_INTERNAL_SECRET=$(rand)      # orders  -> inventory, payments
GRAPHQL_INTERNAL_SECRET=$(rand)     # graphql -> inventory, orders

vault kv put secret/apicola/gateway \
  AUTH_INTROSPECTION_SECRET="$AUTH_INTROSPECTION_SECRET" \
  GATEWAY_BACKEND_SECRET="$GATEWAY_BACKEND_SECRET" >/dev/null

vault kv put secret/apicola/auth \
  AUTH_INTROSPECTION_SECRET="$AUTH_INTROSPECTION_SECRET" \
  MONGO_URI="$MONGO_URI_SERVICES" >/dev/null

vault kv put secret/apicola/inventory \
  GATEWAY_BACKEND_SECRET="$GATEWAY_BACKEND_SECRET" \
  ORDERS_INTERNAL_SECRET="$ORDERS_INTERNAL_SECRET" \
  GRAPHQL_INTERNAL_SECRET="$GRAPHQL_INTERNAL_SECRET" \
  MONGO_URI="$MONGO_URI_SERVICES" >/dev/null

vault kv put secret/apicola/orders \
  GATEWAY_BACKEND_SECRET="$GATEWAY_BACKEND_SECRET" \
  ORDERS_INTERNAL_SECRET="$ORDERS_INTERNAL_SECRET" \
  GRAPHQL_INTERNAL_SECRET="$GRAPHQL_INTERNAL_SECRET" \
  MONGO_URI="$MONGO_URI_SERVICES" >/dev/null

vault kv put secret/apicola/payments \
  GATEWAY_BACKEND_SECRET="$GATEWAY_BACKEND_SECRET" \
  ORDERS_INTERNAL_SECRET="$ORDERS_INTERNAL_SECRET" \
  MONGO_URI="$MONGO_URI_SERVICES" >/dev/null

vault kv put secret/apicola/graphql \
  GATEWAY_BACKEND_SECRET="$GATEWAY_BACKEND_SECRET" \
  GRAPHQL_INTERNAL_SECRET="$GRAPHQL_INTERNAL_SECRET" >/dev/null

echo "[vault-init] Secretos escritos en secret/apicola/{$(echo $SERVICES | tr ' ' ',')}"

# 4. Credenciales AppRole por servicio (role_id + secret_id). Nunca se imprimen.
umask 077
for svc in $SERVICES; do
  role_id=$(vault read -field=role_id "auth/approle/role/$svc/role-id")
  secret_id=$(vault write -f -field=secret_id "auth/approle/role/$svc/secret-id")
  printf '{"service":"%s","role_id":"%s","secret_id":"%s"}\n' "$svc" "$role_id" "$secret_id" > "/vault/creds/$svc.json"
done
echo "[vault-init] Credenciales AppRole escritas en vault/creds/<servicio>.json"
echo "[vault-init] Listo. Reinicia los microservicios para que carguen los secretos nuevos."
