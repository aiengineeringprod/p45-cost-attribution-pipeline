-- P45 cost attribution schema. Generated from backend/app/db.py; the API applies the same statements
-- idempotently at startup. Money columns are numeric. Prices are fixtures, not live Azure prices.

CREATE TABLE IF NOT EXISTS usage_events_v1 (
      id bigserial PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      event_id varchar(128) NOT NULL,
      payload_hash char(64) NOT NULL,
      caller_id varchar(80) NOT NULL,
      batch_id uuid NOT NULL,
      agent_id varchar(64) NOT NULL,
      task_id varchar(64) NOT NULL DEFAULT 'unassigned',
      feature varchar(64) NOT NULL DEFAULT 'unassigned',
      meter varchar(32) NOT NULL,
      model varchar(64) NOT NULL DEFAULT '-',
      quantity numeric(18,3) NOT NULL CHECK (quantity >= 0),
      occurred_at timestamptz NOT NULL,
      period char(7) NOT NULL,
      ingested_at timestamptz NOT NULL,
      CONSTRAINT uq_usage_event UNIQUE (tenant_id, event_id)
    );

CREATE INDEX IF NOT EXISTS usage_events_tenant_ingested_idx ON usage_events_v1 (tenant_id, ingested_at DESC);

CREATE TABLE IF NOT EXISTS attributions_v1 (
      event_row_id bigint PRIMARY KEY REFERENCES usage_events_v1 (id),
      tenant_id varchar(80) NOT NULL,
      period char(7) NOT NULL,
      agent_id varchar(64) NOT NULL,
      task_id varchar(64) NOT NULL,
      feature varchar(64) NOT NULL,
      meter varchar(32) NOT NULL,
      model varchar(64) NOT NULL,
      quantity numeric(18,3) NOT NULL,
      status varchar(16) NOT NULL CHECK (status IN ('priced','unpriced')),
      reason varchar(40) NOT NULL,
      price_version varchar(40) NOT NULL,
      unit_price numeric(18,8) NOT NULL CHECK (unit_price >= 0),
      cost_usd numeric(18,8) NOT NULL CHECK (cost_usd >= 0)
    );

CREATE INDEX IF NOT EXISTS attributions_tenant_period_idx ON attributions_v1 (tenant_id, period);

CREATE TABLE IF NOT EXISTS cost_aggregates_v1 (
      tenant_id varchar(80) NOT NULL,
      period char(7) NOT NULL,
      agent_id varchar(64) NOT NULL,
      task_id varchar(64) NOT NULL,
      feature varchar(64) NOT NULL,
      meter varchar(32) NOT NULL,
      model varchar(64) NOT NULL,
      price_version varchar(40) NOT NULL,
      event_count bigint NOT NULL CHECK (event_count >= 0),
      quantity numeric(18,3) NOT NULL,
      cost_usd numeric(18,8) NOT NULL CHECK (cost_usd >= 0),
      updated_at timestamptz NOT NULL,
      PRIMARY KEY (tenant_id, period, agent_id, task_id, feature, meter, model, price_version)
    );

CREATE TABLE IF NOT EXISTS tenant_budgets_v1 (
      tenant_id varchar(80) NOT NULL,
      period char(7) NOT NULL,
      budget_usd numeric(18,2) NOT NULL CHECK (budget_usd >= 0),
      updated_by varchar(80) NOT NULL,
      updated_at timestamptz NOT NULL,
      PRIMARY KEY (tenant_id, period)
    );

CREATE TABLE IF NOT EXISTS ingest_batches_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      idempotency_key varchar(128),
      fingerprint char(64) NOT NULL,
      status varchar(16) NOT NULL CHECK (status IN ('in_progress','completed')),
      claimed_at timestamptz NOT NULL,
      result jsonb,
      created_at timestamptz NOT NULL,
      completed_at timestamptz,
      CONSTRAINT uq_batch_idempotency UNIQUE (tenant_id, idempotency_key)
    );

CREATE TABLE IF NOT EXISTS audit_events_v1 (
      id bigserial PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      action varchar(64) NOT NULL,
      resource varchar(64) NOT NULL,
      outcome varchar(32) NOT NULL,
      request_id varchar(64) NOT NULL,
      at timestamptz NOT NULL
    );
