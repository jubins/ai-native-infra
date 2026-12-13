"""Settings shared by every process in the chapter 4 build.

All values come from the environment, so one image runs the services, the
MCP servers, the gateway, the refresher job and the command-line tools.
"""
import os


def _int(name, default):
    return int(os.getenv(name, str(default)))


def _float(name, default):
    return float(os.getenv(name, str(default)))


OPS_DATABASE_URL = os.getenv("OPS_DATABASE_URL", "postgresql://platform:platform@postgres:5432/ops")
DATABASE_URL = os.getenv("DATABASE_URL", OPS_DATABASE_URL)   # a service's own database

# Matching (Listing 4.1). Starting points; the real values come from labeled traffic.
THRESHOLD = _float("ROUTE_THRESHOLD", 0.60)
MARGIN = _float("ROUTE_MARGIN", 0.05)
EMBED_TIMEOUT_MS = _int("EMBED_TIMEOUT_MS", 40)

# Decision cache (Listing 4.3)
DECISION_CACHE_TTL_S = _int("DECISION_CACHE_TTL_S", 600)

# Failure handling (Table 4.2)
BREAKER_FAILURES = _int("BREAKER_FAILURES", 3)          # "repeated timeouts"
BREAKER_OPEN_S = _int("BREAKER_OPEN_S", 30)
BREAKER_PAGE_AFTER_S = _int("BREAKER_PAGE_AFTER_S", 300)
TABLE_STALE_AFTER_S = _int("TABLE_STALE_AFTER_S", 3600)
TABLE_RELOAD_EVERY_S = _int("TABLE_RELOAD_EVERY_S", 5)

# Refresher (Listing 4.2)
REFRESH_EVERY_S = _int("REFRESH_EVERY_S", 600)
UNROUTED_SAMPLE = _int("UNROUTED_SAMPLE", 200)
MAX_CHANGE_SHARE = _float("MAX_CHANGE_SHARE", 0.10)
PROPOSAL_TIMEOUT_S = _float("PROPOSAL_TIMEOUT_S", 60)

# MCP (section 4.5.2)
MCP_PROTOCOL_VERSION = "2026-07-28"
MCP_SERVERS = {
    "catalog": os.getenv("MCP_CATALOG_URL", "http://mcp-catalog:9001/mcp"),
    "orders": os.getenv("MCP_ORDERS_URL", "http://mcp-orders:9002/mcp"),
    "checkout": os.getenv("MCP_CHECKOUT_URL", "http://mcp-checkout:9003/mcp"),
}

# Services behind the path rules (section 4.1.1), unchanged by this build.
SERVICE_URLS = {
    "catalog": os.getenv("CATALOG_URL", "http://catalog:8001"),
    "orders": os.getenv("ORDERS_URL", "http://orders:8003"),
    "checkout": os.getenv("CHECKOUT_URL", "http://checkout:8002"),
}

# Callers. DEV_TOKEN belongs to the support assistant and is scoped to the
# read-only tools; STOREFRONT_TOKEN is a second caller limited to catalog tools.
DEV_TOKEN = os.getenv("DEV_TOKEN", "")
STOREFRONT_TOKEN = os.getenv("STOREFRONT_TOKEN", "")
GATEWAY_URL = os.getenv("GATEWAY_URL", "http://gateway:8080")

# Language model, read only by the refresher job and the support assistant.
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "anthropic")      # anthropic | openai | fake | none
MODEL_NAME = os.getenv("MODEL_NAME", "claude-sonnet-5-5")
MODEL_API_KEY = os.getenv("MODEL_API_KEY", "")
MODEL_BASE_URL = os.getenv("MODEL_BASE_URL", "")

# Embeddings, read by the gateway and the refresher.
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "voyage")  # voyage | openai | fake
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "voyage-4-lite")
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "")
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "")
EMBEDDING_DIMS = 1024                                            # vector(1024), Listing 4.6
