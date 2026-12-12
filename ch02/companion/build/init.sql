-- Chapter 2 build: one Postgres instance with a database per service plus
-- the ops database for incidents and decisions (Listing 2.10 #A).
-- Mounted at /docker-entrypoint-initdb.d/init.sql; runs on the first start.
--
-- The twelve confirmed incidents are embedded by the seed-incidents job on
-- first start (see triage/seed_incidents.py), because their vectors depend on
-- the embedding provider and its key.

CREATE DATABASE catalog;
CREATE DATABASE checkout;
CREATE DATABASE orders;
CREATE DATABASE ops;

CREATE ROLE triage LOGIN PASSWORD 'triage';

-- ---------------------------------------------------------------- catalog
\c catalog
CREATE TABLE products (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  price_cents INTEGER NOT NULL,
  description TEXT);
INSERT INTO products VALUES
  ('p_001', 'Merino Wool Jacket',  8900, 'Warm mid-weight winter jacket'),
  ('p_002', 'Down Puffer Coat',   12900, 'Heavy winter coat for cold climates'),
  ('p_003', 'Rain Shell',          6900, 'Lightweight waterproof jacket'),
  ('p_004', 'Summer Linen Shirt',  3900, 'Breathable shirt for hot weather');

-- ---------------------------------------------------------------- checkout
\c checkout
CREATE TABLE carts (
  id          BIGSERIAL PRIMARY KEY,
  customer_id TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'open',
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now());

-- ---------------------------------------------------------------- orders
\c orders
CREATE TABLE orders (
  id          BIGINT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  status      TEXT NOT NULL,
  due_date    DATE,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now());
INSERT INTO orders VALUES
  (4471, 'c_1093', 'shipped', current_date - 2, now() - interval '5 days'),
  (4472, 'c_2210', 'processing', current_date + 3, now() - interval '1 day');

-- ---------------------------------------------------------------- ops
\c ops
CREATE EXTENSION IF NOT EXISTS vector;

-- Listing 2.7
CREATE TABLE incidents (
  id              BIGSERIAL PRIMARY KEY,
  summary         TEXT NOT NULL,
  service         TEXT NOT NULL,
  category        TEXT NOT NULL,
  confirmed_by    TEXT NOT NULL,
  embedding       vector(1024) NOT NULL,
  embedding_model TEXT NOT NULL);
CREATE INDEX ON incidents USING hnsw (embedding vector_cosine_ops);

-- What recent_deploys reads. No deploy in the last two hours by default.
CREATE TABLE deploys (
  id          BIGSERIAL PRIMARY KEY,
  service     TEXT NOT NULL,
  version     TEXT NOT NULL,
  deployed_at TIMESTAMPTZ NOT NULL,
  deployed_by TEXT NOT NULL);
INSERT INTO deploys (service, version, deployed_at, deployed_by) VALUES
  ('orders',   'orders-2026.11.02',   now() - interval '3 days',   'ci'),
  ('checkout', 'checkout-2026.11.04', now() - interval '26 hours', 'ci'),
  ('catalog',  'catalog-2026.10.30',  now() - interval '6 days',   'ci');

-- The audit table (ADR-007 AUDIT): one row per decision.
CREATE TABLE triage_decisions (
  id                     BIGSERIAL PRIMARY KEY,
  decided_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
  signature              TEXT NOT NULL,
  log_line               TEXT NOT NULL,
  event_ts               TEXT,
  severity               TEXT NOT NULL,
  service                TEXT NOT NULL,
  category               TEXT NOT NULL,
  summary                TEXT NOT NULL,
  confidence             DOUBLE PRECISION,
  similar_incidents      BIGINT[] NOT NULL DEFAULT '{}',
  retrieved_incident_ids BIGINT[] NOT NULL DEFAULT '{}',
  tool_calls             JSONB NOT NULL DEFAULT '[]',
  prompt_version         TEXT NOT NULL,
  skill_versions         JSONB NOT NULL DEFAULT '{}',
  skills_loaded          JSONB NOT NULL DEFAULT '{}',
  model                  TEXT NOT NULL,
  effort                 TEXT,
  raw_response           TEXT,
  source                 TEXT NOT NULL CHECK (source IN ('model', 'fallback')),
  reason                 TEXT,
  rule                   TEXT,
  sev1_floor_applied     BOOLEAN NOT NULL DEFAULT false,
  steps                  INTEGER NOT NULL DEFAULT 0,
  model_calls            INTEGER NOT NULL DEFAULT 0,
  embedding_calls        INTEGER NOT NULL DEFAULT 0,
  input_tokens           INTEGER NOT NULL DEFAULT 0,
  output_tokens          INTEGER NOT NULL DEFAULT 0,
  latency_ms             DOUBLE PRECISION);
CREATE INDEX ON triage_decisions (signature);

-- Lines seen per signature, so a run shows how many lines one decision covered.
CREATE TABLE triage_line_counts (
  signature  TEXT PRIMARY KEY,
  lines      BIGINT NOT NULL,
  first_seen TIMESTAMPTZ NOT NULL,
  last_seen  TIMESTAMPTZ NOT NULL);

-- Every model and embedding call: what scripts/measure_run.sh reports.
CREATE TABLE model_usage (
  id            BIGSERIAL PRIMARY KEY,
  at            TIMESTAMPTZ NOT NULL DEFAULT now(),
  job           TEXT NOT NULL,
  kind          TEXT NOT NULL,          -- generate | embed
  provider      TEXT NOT NULL,
  model         TEXT NOT NULL,
  signature     TEXT,
  input_tokens  INTEGER,
  output_tokens INTEGER,
  latency_ms    DOUBLE PRECISION NOT NULL,
  ok            BOOLEAN NOT NULL,
  detail        TEXT);

-- The triage role: reads incidents and deploys, writes only its own tables.
-- No INSERT, UPDATE or DELETE on incidents (ADR-007, AI MAY NOT).
GRANT CONNECT ON DATABASE ops TO triage;
GRANT USAGE ON SCHEMA public TO triage;
GRANT SELECT ON incidents, deploys TO triage;
GRANT SELECT, INSERT ON triage_decisions, model_usage TO triage;
GRANT SELECT, INSERT, UPDATE ON triage_line_counts TO triage;
GRANT USAGE ON SEQUENCE triage_decisions_id_seq, model_usage_id_seq TO triage;
