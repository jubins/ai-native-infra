-- Listing 2.7 An incidents table with a vector column.
-- The runnable version is ../build/init.sql.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE incidents (
  id              BIGSERIAL PRIMARY KEY,
  summary         TEXT NOT NULL,
  service         TEXT NOT NULL,
  category        TEXT NOT NULL,
  confirmed_by    TEXT NOT NULL,                                     #A
  embedding       vector(1024) NOT NULL,
  embedding_model TEXT NOT NULL);
CREATE INDEX ON incidents USING hnsw (embedding vector_cosine_ops);  #B

SELECT id, summary, 1 - (embedding <=> $1) AS similarity             #C
FROM incidents WHERE embedding_model = $2
ORDER BY embedding <=> $1 LIMIT 3;

-- #A Only engineer-confirmed incidents are stored, keeping the retrieval source
--    independent of model decisions.
-- #B HNSW (Hierarchical Navigable Small World) is an approximate nearest-neighbor
--    index that trades some recall for faster searches as the table grows.
-- #C The <=> operator calculates cosine distance. Subtracting it from one gives
--    cosine similarity.
