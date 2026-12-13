"""Settings shared by every process in the chapter 3 build.

All values come from the environment, so one image runs the gateway, the
services, the contract job, the review UI and the command-line tools.
"""
import os


def _int(name, default):
    return int(os.getenv(name, str(default)))


def _float(name, default):
    return float(os.getenv(name, str(default)))


# Control-plane database: bundles, reviews, recorded requests, model usage.
PLATFORM_DB_URL = os.getenv("PLATFORM_DB_URL",
                            "postgresql://platform:platform@postgres:5432/platform")
CATALOG_DB_URL = os.getenv("CATALOG_DB_URL",
                           "postgresql://platform:platform@postgres:5432/catalog")

# Gateway (section 3.2). Routes by path prefix, as in chapter 2.
ROUTES = {
    "/catalog": os.getenv("CATALOG_URL", "http://catalog:8001"),
    "/checkout": os.getenv("CHECKOUT_URL", "http://checkout:8002"),
    "/orders": os.getenv("ORDERS_URL", "http://orders:8003"),
}
UPSTREAM_TIMEOUT_S = _float("UPSTREAM_TIMEOUT_S", 5)          # Listing 3.5: "within 5 s"
UPSTREAM_RETRY_AFTER_MS = _int("UPSTREAM_RETRY_AFTER_MS", 2000)  # Listing 3.5 #D
BUNDLE_REFRESH_S = _float("BUNDLE_REFRESH_S", 5)              # "loads it on its next refresh"
RECORD_REQUESTS = os.getenv("RECORD_REQUESTS", "1") == "1"

# Contract job (Listing 3.6).
CONTRACTS_DIR = os.getenv("CONTRACTS_DIR", "/contracts")
CONTRACT_JOB_TIMEOUT_S = _float("CONTRACT_JOB_TIMEOUT_S", 120)  # "timeout = 120 s"
REPLAY_DAYS = _int("REPLAY_DAYS", 7)                          # "days = 7"
REPLAY_TARGET_URL = os.getenv("REPLAY_TARGET_URL", "")        # empty: the service URL in ROUTES
REVIEW_UI_URL = os.getenv("REVIEW_UI_URL", "http://localhost:8090")

# Catalog search (section 3.3.4, Listing 3.12).
SEARCH_EMBED_TIMEOUT_MS = _int("SEARCH_EMBED_TIMEOUT_MS", 300)
SEARCH_LIMIT = _int("SEARCH_LIMIT", 5)

# Agent client (Listing 3.8).
GATEWAY_URL = os.getenv("GATEWAY_URL", "http://gateway:8080")

# Model providers. Only control-plane jobs and the agent client read the key.
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "anthropic")      # anthropic | openai | fake
MODEL_NAME = os.getenv("MODEL_NAME", "claude-sonnet-5-5")
MODEL_API_KEY = os.getenv("MODEL_API_KEY", "")
MODEL_BASE_URL = os.getenv("MODEL_BASE_URL", "")

EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "voyage")  # voyage | openai | fake
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "voyage-4-lite")
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "")
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "")
