"""Catalog service: search by meaning with a keyword fallback, and get_product.

search_catalog (Listing 3.12) embeds the shopper's words and ranks products
by cosine similarity against vectors the index-catalog job wrote ahead of
time. The response always carries the decision block: strategy, confidence
and fallback_used. When the embedding call fails or runs past
SEARCH_EMBED_TIMEOUT_MS, or no product vectors exist for the current
embedding model, keyword search answers instead and confidence is null.

The service compares no threshold itself: confidence is a signal the caller
compares against a threshold set from labeled examples (section 3.3.4).

/openapi.json serves the merged contract from the published bundle, so an
agent reads the same text the gateway enforces.
"""
import asyncio
import os
import re
from collections import Counter
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from common import config, db, model
from common.logs import log
from contracts import spec as specs
from contracts.errors import error_response

SOURCE_SPEC = os.path.join(config.CONTRACTS_DIR, "catalog", "openapi.yaml")
state = {}
seen = Counter()


@asynccontextmanager
async def lifespan(app):
    for _ in range(60):
        try:
            state["pool"] = await asyncpg.create_pool(config.CATALOG_DB_URL, max_size=10)
            break
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(1)
    log("INFO", "catalog started", embedding=model.embedding_model_id())
    yield


app = FastAPI(title="catalog", lifespan=lifespan, openapi_url=None, docs_url=None,
              redoc_url=None)


def _error(status, **kw):
    status, body = error_response(status, **kw)
    return JSONResponse(body, status_code=status)


@app.get("/health")
def health():
    return {"status": "ok", "service": "catalog"}


@app.get("/internal/stats")
def internal_stats():
    """Requests this service has seen, by path. The smoke test uses it to show
    that a request the gateway rejected never arrived here."""
    return dict(seen)


def _published_contract():
    try:
        row = db.one("SELECT b.version, b.contracts->'catalog'->'merged' AS merged"
                     " FROM bundle_pointer p JOIN contract_bundles b ON b.version = p.version")
    except Exception:
        row = None
    if row and row["merged"]:
        return row["version"], row["merged"]
    return None, specs.load(SOURCE_SPEC)


@app.get("/openapi.json")
@app.get("/catalog/openapi.json")
async def openapi():
    version, merged = await asyncio.to_thread(_published_contract)
    return JSONResponse(merged, headers={"X-Contract-Version": str(version or "")})


def _semantic(q, rows):
    vectors = model.embed([q], job="catalog_search", input_type="query",
                          timeout_s=config.SEARCH_EMBED_TIMEOUT_MS / 1000)
    scored = sorted(((model.cosine(vectors[0], r["embedding"]), r) for r in rows),
                    key=lambda t: t[0], reverse=True)[:config.SEARCH_LIMIT]
    return scored


@app.get("/catalog/search")
async def search_catalog(q: str = ""):
    seen["/catalog/search"] += 1
    if len(q) < 2 or len(q) > 200:
        return _error(422, type="validation_error", error_code="VALUE_TOO_SHORT"
                      if len(q) < 2 else "VALUE_TOO_LONG",
                      message="q must be 2 to 200 characters.", field="q",
                      hint="Send 2 to 200 characters in q.")
    async with state["pool"].acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, name, description, embedding FROM products"
            " WHERE embedding IS NOT NULL AND embedding_model = $1", model.embedding_model_id())
    rows = [dict(r) for r in rows]
    if rows:
        try:
            scored = await asyncio.to_thread(_semantic, q, rows)
            results = [{"id": r["id"], "name": r["name"], "summary": r["description"],
                        "score": round(s, 4)} for s, r in scored]
            return {"results": results,
                    "decision": {"strategy": "semantic",
                                 "confidence": round(scored[0][0], 4) if scored else None,
                                 "fallback_used": False}}
        except model.EmbeddingUnavailable as exc:
            log("WARN", "embedding unavailable, keyword search answers", error=str(exc)[:120])
    words = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1] or [q.lower()]
    async with state["pool"].acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, name, description FROM products"
            " WHERE name ILIKE ANY($1) OR description ILIKE ANY($1)", [f"%{w}%" for w in words])
    def hits(r):
        text = f"{r['name']} {r['description']}".lower()
        return sum(w in text for w in words)
    ranked = sorted((dict(r) for r in rows), key=lambda r: (-hits(r), r["id"]))
    results = [{"id": r["id"], "name": r["name"], "summary": r["description"], "score": None}
               for r in ranked[:config.SEARCH_LIMIT]]
    return {"results": results,
            "decision": {"strategy": "keyword", "confidence": None, "fallback_used": True}}


@app.get("/catalog/products/{product_id}")
async def get_product(product_id: str):
    seen["/catalog/products"] += 1
    async with state["pool"].acquire() as conn:
        row = await conn.fetchrow("SELECT id, name, description, price_cents, stock"
                                  " FROM products WHERE id = $1", product_id)
    if row is None:
        return _error(404, type="validation_error", error_code="PRODUCT_NOT_FOUND",
                      message=f"No product has id {product_id}.", field="product_id",
                      hint="Use search_catalog to find product ids.")
    return dict(row)
