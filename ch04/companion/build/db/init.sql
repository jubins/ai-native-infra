-- Chapter 4 build schema. One Postgres instance, a database per service
-- (catalog, orders, checkout) and the ops database the control plane uses.
-- The capability registry and routing_audit (Listing 4.6) live in ops,
-- beside the rest of the platform's operational data (section 4.7.2).

CREATE DATABASE catalog;
CREATE DATABASE orders;
CREATE DATABASE checkout;
CREATE DATABASE ops;

-- ------------------------------------------------------------ catalog
\connect catalog
CREATE TABLE products (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  description TEXT NOT NULL,
  price_cents INTEGER NOT NULL);
INSERT INTO products VALUES
  ('p-100', 'Trail running shoes', 'Lightweight shoes with a grippy sole for wet trails.', 12900),
  ('p-101', 'Rain shell jacket', 'Packable waterproof jacket with taped seams.', 18900),
  ('p-102', 'Insulated water bottle', 'Keeps drinks cold for 24 hours, 750 ml.', 3400);

-- ------------------------------------------------------------ orders
\connect orders
CREATE TABLE orders (
  id          TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  status      TEXT NOT NULL,
  items       JSONB NOT NULL,
  total_cents INTEGER NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now());
INSERT INTO orders (id, customer_id, status, items, total_cents, created_at) VALUES
  ('1234', 'c_1001', 'confirmed', '[{"product_id": "p-100", "qty": 1}]', 12900, now() - interval '2 days'),
  ('1230', 'c_1001', 'delivered', '[{"product_id": "p-102", "qty": 2}]',  6800, now() - interval '20 days'),
  ('5521', 'c_8841', 'shipped',   '[{"product_id": "p-101", "qty": 1}]', 18900, now() - interval '1 day');

-- ------------------------------------------------------------ checkout
\connect checkout
CREATE TABLE charges (
  id           TEXT PRIMARY KEY,
  order_id     TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  status       TEXT NOT NULL,          -- captured | refunded
  created_at   TIMESTAMPTZ NOT NULL);
-- Order 1234 was charged twice: the double-charge question in section 4.7.5.
INSERT INTO charges VALUES
  ('ch_9001', '1234', 12900, 'captured', now() - interval '2 days'),
  ('ch_9002', '1234', 12900, 'captured', now() - interval '2 days' + interval '41 seconds'),
  ('ch_8710', '1230',  6800, 'captured', now() - interval '20 days'),
  ('ch_9310', '5521', 18900, 'captured', now() - interval '1 day');

-- ------------------------------------------------------------ ops (control plane)
\connect ops
CREATE EXTENSION IF NOT EXISTS vector;

-- Listing 4.6 The capability registry and the routing audit table
CREATE TABLE capabilities (
  id              TEXT PRIMARY KEY,
  kind            TEXT NOT NULL,          -- service, tool or skill
  targets         TEXT[] NOT NULL,
  description     TEXT NOT NULL,
  does_not        TEXT NOT NULL,
  examples        TEXT[] NOT NULL,
  owner           TEXT NOT NULL,
  embedding       vector(1024) NOT NULL,
  embedding_model TEXT NOT NULL,
  table_version   BIGINT NOT NULL);
CREATE TABLE routing_audit (
  at TIMESTAMPTZ NOT NULL, caller TEXT NOT NULL, query_hash TEXT NOT NULL,
  decision TEXT NOT NULL, targets TEXT[], best_score REAL,
  margin REAL, table_version BIGINT NOT NULL);
-- End of Listing 4.6.

-- capabilities holds the rows of the newest publish (id is its primary key).
-- Every published version is kept whole in route_tables, and the gateway
-- serves the version route_table_pointer names, so a bad publish is undone
-- by moving that pointer back (Listing 4.2, #D).
CREATE TABLE route_tables (
  version         BIGINT PRIMARY KEY,
  published_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  embedding_model TEXT NOT NULL,
  threshold       REAL NOT NULL,          -- the values the table was tested with
  margin          REAL NOT NULL,
  entries         JSONB NOT NULL);        -- entries with their vectors
CREATE TABLE route_table_pointer (
  name    TEXT PRIMARY KEY,
  version BIGINT NOT NULL REFERENCES route_tables (version),
  moved_at TIMESTAMPTZ NOT NULL DEFAULT now());

-- Every proposal from the refresher, accepted or rejected, with its
-- validation result (Table 4.4, AUDIT).
CREATE TABLE route_proposals (
  id         BIGSERIAL PRIMARY KEY,
  at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  status     TEXT NOT NULL,             -- accepted | proposal_rejected | no_proposal
  proposal   JSONB,
  errors     TEXT[] NOT NULL DEFAULT '{}',
  version    BIGINT);

-- Text requests that fell back or needed clarification: the refresher's
-- sample of unrouted traffic (section 4.3.2). routing_audit keeps only a hash.
CREATE TABLE unrouted_requests (
  id     BIGSERIAL PRIMARY KEY,
  at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  text   TEXT NOT NULL,
  reason TEXT NOT NULL);

-- One row per MCP tool call through the gateway (section 4.5.3).
CREATE TABLE tool_call_audit (
  id         BIGSERIAL PRIMARY KEY,
  at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  caller     TEXT NOT NULL,
  server     TEXT,
  tool       TEXT NOT NULL,
  arguments  JSONB NOT NULL DEFAULT '{}',
  outcome    TEXT NOT NULL,             -- ok | tool_error | denied | rate_limited | upstream_error
  latency_ms DOUBLE PRECISION,
  via        TEXT NOT NULL);            -- mcp | agent_query

-- Per-step timings on /agent/query (Figure 4.4), read by measure_run.
CREATE TABLE route_timings (
  id             BIGSERIAL PRIMARY KEY,
  at             TIMESTAMPTZ NOT NULL DEFAULT now(),
  decision       TEXT NOT NULL,
  cache_hit      BOOLEAN NOT NULL,
  normalize_ms   DOUBLE PRECISION,
  cache_ms       DOUBLE PRECISION,
  embed_ms       DOUBLE PRECISION,
  nearest_ms     DOUBLE PRECISION,
  check_ms       DOUBLE PRECISION,
  route_ms       DOUBLE PRECISION,      -- normalize through check: the semantic route
  total_ms       DOUBLE PRECISION);     -- including audit and the MCP calls

-- Token counts and latency of every model and embedding call.
CREATE TABLE model_usage (
  id            BIGSERIAL PRIMARY KEY,
  at            TIMESTAMPTZ NOT NULL DEFAULT now(),
  job           TEXT NOT NULL,
  kind          TEXT NOT NULL,          -- ask_model | embed
  model         TEXT NOT NULL,
  input_tokens  INTEGER,
  output_tokens INTEGER,
  latency_ms    DOUBLE PRECISION,
  ok            BOOLEAN NOT NULL,
  detail        TEXT);
