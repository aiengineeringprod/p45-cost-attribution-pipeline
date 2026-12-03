# Azure deployment skeleton (not deployed, not validated)

`main.bicep` declares the Azure shape for this service: a Container Apps environment with a
Log Analytics workspace, an internal API app, an external UI app, a user-assigned managed identity, and
a PostgreSQL 16 Flexible Server.

Status: **not deployed and not validated.** `az bicep build` and `az deployment group what-if` were not run.
Azure was not reachable from the build environment.

## Known gaps before a real deployment

- `DATABASE_URL` and `AUTH_KEYS` are not wired into the API container. They must come from Key Vault secret
  references, and the database password must never be a literal in the template.
- The API uses password authentication to PostgreSQL. Entra (managed identity) authentication for
  PostgreSQL would remove the password entirely; that is deferred.
- No private networking, no Key Vault, no alerting rules, and no Jaeger or Azure Monitor exporter.
- No Azure OpenAI resource is declared, because this service makes no model calls.
- Prices are a fixture table (`fixtures/price_table.json`). A production deployment needs a governed price
  feed with its own review and versioning.

## Deploy outline (when the gaps above are closed)

```bash
az group create -n rg-p45 -l westeurope
az deployment group what-if -g rg-p45 -f deploy/azure/main.bicep \
  -p apiImage=<acr>/p45-api:<tag> uiImage=<acr>/p45-ui:<tag> dbAdminPassword=@kv:<secret>
```
