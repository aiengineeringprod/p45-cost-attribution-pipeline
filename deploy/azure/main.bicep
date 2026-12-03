// P45 cost attribution: Azure deployment skeleton (Container Apps, PostgreSQL Flexible Server, managed identity).
// NOT VALIDATED: `az bicep build` and a what-if were not run in this environment. Nothing here has been deployed.
// No Azure OpenAI resource is declared because this service makes no model calls; prices are fixtures.
// Secrets are not stored here. Supply the database password from Key Vault at deploy time.

targetScope = 'resourceGroup'

@description('Azure region for all resources.')
param location string = resourceGroup().location

@description('Short name used in resource names. Lowercase letters and digits only.')
@minLength(3)
@maxLength(12)
param appName string = 'p45cost'

@description('Container image for the API (built from backend/Dockerfile, runtime target).')
param apiImage string

@description('Container image for the UI (built from frontend/Dockerfile).')
param uiImage string

@description('PostgreSQL administrator login. The password comes from Key Vault; never a literal.')
param dbAdminLogin string = 'p45admin'

@secure()
@description('Database administrator password, passed from a Key Vault reference by the deployment pipeline.')
param dbAdminPassword string

var suffix = uniqueString(resourceGroup().id)
var identityName = '${appName}-id-${suffix}'
var workspaceName = '${appName}-log-${suffix}'
var envName = '${appName}-env-${suffix}'
var dbName = '${appName}-pg-${suffix}'

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: identityName
  location: location
}

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: workspaceName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource containerEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: envName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: workspace.properties.customerId
        sharedKey: workspace.listKeys().primarySharedKey
      }
    }
  }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: dbName
  location: location
  sku: {
    name: 'Standard_B1ms'
    tier: 'Burstable'
  }
  properties: {
    version: '16'
    administratorLogin: dbAdminLogin
    administratorLoginPassword: dbAdminPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
  }
}

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${appName}-api'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    managedEnvironmentId: containerEnv.id
    configuration: {
      ingress: {
        external: false
        targetPort: 8000
      }
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          env: [
            { name: 'PRICE_TABLE_PATH', value: '/app/fixtures/price_table.json' }
            { name: 'FAULT_INJECTION_ENABLED', value: 'false' }
            { name: 'DEFAULT_MONTHLY_BUDGET_USD', value: '0.25' }
          ]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 3 }
    }
  }
}

resource ui 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${appName}-ui'
  location: location
  properties: {
    managedEnvironmentId: containerEnv.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8080
      }
    }
    template: {
      containers: [
        {
          name: 'ui'
          image: uiImage
          env: [
            { name: 'BACKEND_UPSTREAM', value: 'https://${api.properties.configuration.ingress.fqdn}' }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 2 }
    }
  }
}

output uiUrl string = 'https://${ui.properties.configuration.ingress.fqdn}'
output postgresName string = postgres.name
