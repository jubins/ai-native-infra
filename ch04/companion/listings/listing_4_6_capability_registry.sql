-- Listing 4.6 The capability registry and the routing audit table.
-- The runnable version is ../build/db/init.sql.

CREATE TABLE capabilities (
  id              TEXT PRIMARY KEY,
  kind            TEXT NOT NULL,          -- service, tool or skill#A
  targets         TEXT[] NOT NULL,                              #B
  calls           JSONB NOT NULL,
  description     TEXT NOT NULL,
  does_not        TEXT NOT NULL,
  examples        TEXT[] NOT NULL,
  owner           TEXT NOT NULL,
  embedding       vector(1024) NOT NULL,
  embedding_model TEXT NOT NULL,
  table_version   BIGINT NOT NULL);                             #C

CREATE TABLE routing_audit (
  at TIMESTAMPTZ NOT NULL, caller TEXT NOT NULL, query_hash TEXT NOT NULL,
  decision TEXT NOT NULL, targets TEXT[], best_score REAL,
  margin REAL, table_version BIGINT NOT NULL);                  #D

-- #A One table for everything that can be found by capability, so a single search
--    covers services, tools and agent skills.
-- #B More than one target makes a joint entry, such as Orders and Checkout for double
--    charges. calls names each target's tool and where each argument comes from.
-- #C Rows belong to one published version. The gateway loads exactly one version into
--    memory.
-- #D The audit row stores a hash of the request text. The text itself may contain
--    personal data.
