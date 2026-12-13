"""Settings shared by every process in the chapter 5 build.

All values come from the environment so the same image runs the router,
the Orders consumer, the refresher job and the command-line tools.
"""
import os


def _int(name, default):
    return int(os.getenv(name, str(default)))


def _float(name, default):
    return float(os.getenv(name, str(default)))


KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://platform:platform@postgres:5432/platform")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

# Topics (section 5.2.1)
SOURCE_TOPIC = "orders.confirmed"
URGENT_TOPIC = "orders.confirmed.urgent"
RETRY_TOPIC = "route.retry"
SUPPORT_TOPIC = "route.support"
ROUTE_TOPICS = ("route.fulfillment", "route.support", "route.returns")

# Matching (Listing 5.2). Starting points, tuned later from consumer marks.
THRESHOLD = _float("ROUTE_THRESHOLD", 0.60)
MARGIN = _float("ROUTE_MARGIN", 0.05)
EMBED_TIMEOUT_MS = _int("EMBED_TIMEOUT_MS", 250)
EMBED_RETRIES = _int("EMBED_RETRIES", 1)
MAX_HOLD_MS = _int("MAX_HOLD_MS", 1000)
CACHE_TTL_S = _int("DECISION_CACHE_TTL_S", 600)

# Priority (Listing 5.3)
HINT_CAP_SHARE = _float("HINT_CAP_SHARE", 0.10)
HINT_WINDOW_S = _int("HINT_WINDOW_S", 60)
HINT_CAP_MIN_EVENTS = _int("HINT_CAP_MIN_EVENTS", 20)   # below this, the share is not applied

# Enrichment (section 5.4.2)
REDIS_TIMEOUT_MS = _int("REDIS_TIMEOUT_MS", 5)

# Model providers. The model key is read only by control-plane jobs.
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "anthropic")          # anthropic | none
MODEL_NAME = os.getenv("MODEL_NAME", "claude-sonnet-5-5")
MODEL_API_KEY = os.getenv("MODEL_API_KEY", "")
MODEL_TIMEOUT_S = _float("MODEL_TIMEOUT_S", 60)

EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "voyage")     # voyage | openai | fake
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "voyage-4-lite")
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "")
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "")
