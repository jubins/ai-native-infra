-- Chapter 1 build: the routing control plane's state.

-- Backends registered with the gateway (section 1.7). The model may move
-- paths between these; it may not add or remove them (Table 1.2).
CREATE TABLE backends (
    name        text PRIMARY KEY,
    url         text NOT NULL,
    description text NOT NULL
);

INSERT INTO backends (name, url, description) VALUES
  ('catalog',  'http://catalog:8000',  'Catalog: product data and search (catalog, search, products).'),
  ('checkout', 'http://checkout:8000', 'Checkout: the cart and payments (cart, checkout, payments and payment records).'),
  ('orders',   'http://orders:8000',   'Orders: fulfillment from confirmation to delivery (orders, shipments, returns).');

-- Versioned routing tables. A rollback moves the pointer in active_table.
CREATE TABLE routing_tables (
    version      int PRIMARY KEY,
    routes       jsonb NOT NULL,
    source       text NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE active_table (
    id         int PRIMARY KEY CHECK (id = 1),
    version    int NOT NULL REFERENCES routing_tables (version),
    changed_at timestamptz NOT NULL DEFAULT now()
);

-- Version 1, written by hand. /payments is misrouted to Orders on purpose:
-- payment records live in Checkout, so those requests come back 404.
INSERT INTO routing_tables (version, source, routes) VALUES (1, 'seed', '{"routes": {
  "/catalog":          {"backend": "catalog",  "auth": "public",  "rate_limit_rps": 500},
  "/search":           {"backend": "catalog",  "auth": "public",  "rate_limit_rps": 500},
  "/products":         {"backend": "catalog",  "auth": "public",  "rate_limit_rps": 500},
  "/cart":             {"backend": "checkout", "auth": "session", "rate_limit_rps": 200},
  "/checkout":         {"backend": "checkout", "auth": "session", "rate_limit_rps": 100},
  "/checkout/confirm": {"backend": "checkout", "auth": "session", "rate_limit_rps": 50},
  "/payments":         {"backend": "orders",   "auth": "session", "rate_limit_rps": 100},
  "/orders":           {"backend": "orders",   "auth": "session", "rate_limit_rps": 200},
  "/shipments":        {"backend": "orders",   "auth": "session", "rate_limit_rps": 200},
  "/returns":          {"backend": "orders",   "auth": "session", "rate_limit_rps": 100}
}}');

INSERT INTO active_table (id, version) VALUES (1, 1);

-- Approvals from the checkout team for changes under /checkout (Table 1.2).
CREATE TABLE route_approvals (
    id          bigserial PRIMARY KEY,
    path        text NOT NULL,
    team        text NOT NULL,
    approved_by text NOT NULL,
    expires_at  timestamptz NOT NULL
);

-- Gateway telemetry: one row per request, written off the request path.
CREATE TABLE request_log (
    id            bigserial PRIMARY KEY,
    ts            timestamptz NOT NULL DEFAULT clock_timestamp(),
    gateway       text NOT NULL,           -- table | model_in_path
    method        text NOT NULL,
    path          text NOT NULL,
    backend       text,
    status        int NOT NULL,
    upstream_ms   double precision,
    overhead_ms   double precision,        -- total minus upstream
    total_ms      double precision,
    table_version int,
    misrouted     boolean NOT NULL,
    reason        text
);
CREATE INDEX request_log_misrouted ON request_log (ts) WHERE misrouted;

-- AUDIT (Table 1.2): every proposal, kept thirteen months.
CREATE TABLE routing_audit (
    id                bigserial PRIMARY KEY,
    created_at        timestamptz NOT NULL DEFAULT now(),
    base_version      int NOT NULL,
    telemetry_sample  jsonb NOT NULL,
    proposed_table    jsonb,
    model_answered    boolean NOT NULL,
    valid             boolean NOT NULL,
    reasons           jsonb NOT NULL,
    changed_routes    jsonb NOT NULL,
    published_version int
);

-- FALLBACK (Table 1.2): alerts to the platform on-call engineer.
CREATE TABLE alerts (
    id         bigserial PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    kind       text NOT NULL,
    target     text NOT NULL,
    message    text NOT NULL
);

CREATE TABLE control_plane_state (
    id          int PRIMARY KEY CHECK (id = 1),
    last_run_at timestamptz NOT NULL
);
INSERT INTO control_plane_state VALUES (1, '1970-01-01T00:00:00Z');   -- no run yet

-- Tokens and latency of every model call (scripts/measure_run.sh).
CREATE TABLE model_usage (
    id            bigserial PRIMARY KEY,
    ts            timestamptz NOT NULL DEFAULT now(),
    job           text NOT NULL,
    provider      text NOT NULL,
    model         text,
    input_tokens  int,
    output_tokens int,
    latency_ms    double precision,
    outcome       text NOT NULL,           -- ok | timeout | error | malformed | low_confidence | no_provider
    detail        text
);
