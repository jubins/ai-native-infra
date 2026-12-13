-- Chapter 3 build: one Postgres instance with a database per service, plus
-- the platform database for the control plane (bundles, reviews, recorded
-- requests and model usage). Runs on the first start of the postgres volume.

CREATE DATABASE catalog;
CREATE DATABASE checkout;
CREATE DATABASE orders;
CREATE DATABASE platform;

-- ---------------------------------------------------------------- catalog
\c catalog
CREATE TABLE products (
  id              TEXT PRIMARY KEY,
  name            TEXT NOT NULL,
  price_cents     INTEGER NOT NULL,
  description     TEXT NOT NULL,
  stock           INTEGER NOT NULL DEFAULT 0,
  embedding       REAL[],             -- written by the index-catalog job
  embedding_model TEXT);              -- provider:model that produced it
INSERT INTO products (id, name, price_cents, description, stock) VALUES
  ('p_001', 'Merino Wool Jacket',     8900, 'Warm mid-weight winter jacket in merino wool', 14),
  ('p_002', 'Down Puffer Coat',      12900, 'Heavy winter coat for cold climates', 6),
  ('p_003', 'Rain Shell',             6900, 'Lightweight waterproof jacket for wet weather', 22),
  ('p_004', 'Summer Linen Shirt',     3900, 'Breathable shirt for hot weather', 31),
  ('p_005', 'Wool Beanie',            1900, 'Knitted wool hat that keeps your head warm', 40),
  ('p_006', 'Trail Running Shoes',    9900, 'Grippy shoes for running on dirt and rocky paths', 9),
  ('p_007', 'Fleece Pullover',        5400, 'Soft fleece mid layer for cool evenings', 17),
  ('p_008', 'Insulated Gloves',       2900, 'Waterproof gloves for snow and cold commutes', 25),
  ('p_009', 'Cotton Crew Socks',       900, 'Everyday cotton socks, pack of three', 80),
  ('p_010', 'Canvas Tote Bag',        2400, 'Sturdy bag for groceries and books', 50),
  ('p_011', 'Hiking Backpack 30L',    7900, 'Day pack with rain cover and hip belt', 12),
  ('p_012', 'Wool Blend Scarf',       2600, 'Long scarf in a warm wool blend', 0);

-- ---------------------------------------------------------------- checkout (unchanged from chapter 2)
\c checkout
CREATE TABLE carts (
  id          BIGSERIAL PRIMARY KEY,
  customer_id TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'open',
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now());

-- ---------------------------------------------------------------- orders (unchanged from chapter 2)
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

-- ---------------------------------------------------------------- platform (control plane)
\c platform

-- A review stands in for the pull request (Listing 3.6 #E). It keeps the
-- diff, the draft, the check results, the replay report and the approval.
CREATE TABLE contract_reviews (
  id             SERIAL PRIMARY KEY,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  service        TEXT NOT NULL,
  base_version   INTEGER,
  diff           JSONB NOT NULL,
  draft          JSONB,               -- null: no draft, write by hand
  check_errors   JSONB NOT NULL DEFAULT '[]',
  replay_report  JSONB,
  needs_approval BOOLEAN NOT NULL,
  note           TEXT,
  old_spec       JSONB,
  new_spec       JSONB NOT NULL,
  merged_spec    JSONB NOT NULL,
  status         TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','published','rejected')),
  approved_by    TEXT,
  approved_at    TIMESTAMPTZ,
  bundle_version INTEGER);

-- Published bundles. Rows are never updated; a new publish adds a version.
CREATE TABLE contract_bundles (
  version     SERIAL PRIMARY KEY,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  review_id   INTEGER REFERENCES contract_reviews(id),
  approved_by TEXT,
  contracts   JSONB NOT NULL);

-- The single pointer the gateway follows. Moving it back undoes a publish.
CREATE TABLE bundle_pointer (
  id       BOOLEAN PRIMARY KEY DEFAULT true CHECK (id),
  version  INTEGER NOT NULL REFERENCES contract_bundles(version),
  moved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  moved_by TEXT);

-- Forwarded requests for replay, headers dropped and personal keys redacted.
CREATE TABLE recorded_requests (
  id       BIGSERIAL PRIMARY KEY,
  at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  service  TEXT NOT NULL,
  method   TEXT NOT NULL,
  path     TEXT NOT NULL,
  query    JSONB,
  body     JSONB,
  status   INTEGER,
  response JSONB);
CREATE INDEX recorded_requests_service_at ON recorded_requests (service, at);

-- Every model and embedding call: what scripts/measure_run.sh reports.
CREATE TABLE model_usage (
  id            BIGSERIAL PRIMARY KEY,
  at            TIMESTAMPTZ NOT NULL DEFAULT now(),
  job           TEXT NOT NULL,
  kind          TEXT NOT NULL,        -- ask_model | embed
  provider      TEXT,
  model         TEXT,
  input_tokens  INTEGER,
  output_tokens INTEGER,
  latency_ms    DOUBLE PRECISION,
  ok            BOOLEAN NOT NULL,
  detail        TEXT);
