"""index-catalog job: embeds every product once, ahead of any search.

Runs at stack start (and on demand with scripts/index_catalog.sh). One
embedding call covers all products. If the call fails, the job logs it and
exits 0, so the catalog still starts and keyword search answers until the
next successful run.
"""
import sys

from common import config, db, model
from common.logs import log


def main():
    rows = db.query("SELECT id, name, description FROM products ORDER BY id",
                    url=config.CATALOG_DB_URL)
    texts = [f"{r['name']}. {r['description']}" for r in rows]
    try:
        vectors = model.embed(texts, job="index_catalog", input_type="document")
    except model.EmbeddingUnavailable as exc:
        log("WARN", "catalog not indexed; keyword search will answer", error=str(exc)[:200])
        print(f"index-catalog: embedding unavailable ({str(exc)[:120]}); keyword search will answer")
        return 0
    with db.connect(config.CATALOG_DB_URL) as conn:
        for r, v in zip(rows, vectors):
            conn.execute("UPDATE products SET embedding = %s, embedding_model = %s WHERE id = %s",
                         (v, model.embedding_model_id(), r["id"]))
    print(f"index-catalog: {len(rows)} products embedded with {model.embedding_model_id()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
