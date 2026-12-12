"""Settings for the triage worker, its seed job and its tools.

Every value comes from the environment (Listing 2.9 and Listing 2.10), so the
same image runs against any provider.
"""
import os


def _int(name, default):
    return int(os.getenv(name, str(default)))


def _float(name, default):
    return float(os.getenv(name, str(default)))


# Platform (Listing 2.10)
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://triage@postgres/ops")
KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
SERVICE_URLS = {
    "orders": os.getenv("ORDERS_URL", "http://orders:8003"),
    "checkout": os.getenv("CHECKOUT_URL", "http://checkout:8002"),
    "catalog": os.getenv("CATALOG_URL", "http://catalog:8001"),
}

# Topics and consumer group (section 2.7.2, Listing 2.12)
SOURCE_TOPIC = "logs.errors"
DECISIONS_TOPIC = "triage.decisions"
CONSUMER_GROUP = "triage"

# Language model (Listing 2.9). Claude by default; openai and fake also work.
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "anthropic")      # anthropic | openai | fake
MODEL_API_KEY = os.getenv("MODEL_API_KEY", "")
MODEL_BASE_URL = os.getenv("MODEL_BASE_URL", "")
TRIAGE_MODEL = os.getenv("TRIAGE_MODEL", "claude-sonnet-5-5")   # the medium model
TRIAGE_EFFORT = os.getenv("TRIAGE_EFFORT", "low")
FAKE_MODEL_BEHAVIOR = os.getenv("FAKE_MODEL_BEHAVIOR", "normal")

# Embeddings (Listing 2.9). Voyage AI by default; openai and fake also work.
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "voyage")  # voyage | openai | fake
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "voyage-4-lite")
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "")
EMBEDDING_DIM = 1024                       # must match vector(1024) in Listing 2.7

# The worker's numbers, from Listings 2.6, 2.8 and 2.12
TRIAGE_TIMEOUT_S = _float("TRIAGE_TIMEOUT_S", 8.0)       # Listing 2.12
MIN_CONFIDENCE = _float("MIN_CONFIDENCE", 0.6)           # Listings 2.8 and 2.12
MAX_STEPS = _int("TRIAGE_MAX_STEPS", 4)                  # Listing 2.12
RETRIES = 1                                              # Listing 2.5
CACHE_TTL_S = _int("DECISION_CACHE_TTL_S", 600)          # ten minutes, section 2.4.2
INPUT_BUDGET = 1200                                      # Listing 2.6
RETRIEVAL_TIMEOUT_MS = _int("RETRIEVAL_TIMEOUT_MS", 200)  # Listing 2.8
EMBED_TIMEOUT_S = _float("EMBED_TIMEOUT_S", 2.0)
TOOL_TIMEOUT_S = _float("TOOL_TIMEOUT_S", 2.0)
MAX_OUTPUT_TOKENS = _int("TRIAGE_MAX_OUTPUT_TOKENS", 1024)
