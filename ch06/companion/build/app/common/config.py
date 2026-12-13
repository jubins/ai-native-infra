"""Settings shared by every process in the chapter 6 build. All from the environment."""
import os


def _int(name, default):
    return int(os.getenv(name, str(default)))


def _float(name, default):
    return float(os.getenv(name, str(default)))


SERVICE = os.getenv("SERVICE_NAME", "unknown")
KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://platform:platform@postgres:5432/platform")
OTLP_ENDPOINT = os.getenv("OTLP_ENDPOINT", "http://otel-collector:4318")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")
JAEGER_URL = os.getenv("JAEGER_URL", "http://jaeger:16686")
ORDERS_URL = os.getenv("ORDERS_URL", "http://orders:8080")
PROMETHEUS_PUBLIC_URL = os.getenv("PROMETHEUS_PUBLIC_URL", "http://localhost:9090")

# Topics
ORDERS_TOPIC = "orders.confirmed"
DLQ_TOPIC = "orders.confirmed.dlq"
LOGS_TOPIC = "logs.errors"
ALERTS_TOPIC = "alerts.firing"
TRIAGE_TOPIC = "triage.decisions"
INCIDENTS_TOPIC = "triage.incidents"
REPROCESS_TOPIC = "orders.reprocess_requested"
PATTERNS_TOPIC = "events.patterns"
FULFILLMENT_FAILED_TOPIC = "fulfillment.failed"

# Orders
POOL_SIZE = _int("ORDERS_POOL_SIZE", 20)
POOL_TIMEOUT_S = _float("ORDERS_POOL_TIMEOUT_S", 2.0)
ORDER_ATTEMPTS = _int("ORDER_ATTEMPTS", 3)

# Investigation (listing 6.3) and correlation (listing 6.1)
MAX_STEPS = _int("MAX_STEPS", 8)
DEADLINE_S = _float("INVESTIGATION_DEADLINE_S", 180)
STEP_TIMEOUT_S = _float("STEP_TIMEOUT_S", 20)
SUMMARY_TIMEOUT_S = _float("SUMMARY_TIMEOUT_S", 15)
JOIN_THRESHOLD = _float("JOIN_THRESHOLD", 0.80)
WINDOW_MIN = _int("INVESTIGATION_WINDOW_MIN", 15)
PROMPT_VERSION = "ch06-investigate-v1"

# /ops/query limits (listing 6.4)
MAX_RANGE_S = _int("OPS_MAX_RANGE_S", 6 * 3600)
MAX_SERIES = _int("OPS_MAX_SERIES", 500)
QUERY_TIMEOUT_S = _float("OPS_QUERY_TIMEOUT_S", 5)

# Replay job (listing 6.6)
REPLAYS_PER_HOUR = _int("REPLAYS_PER_HOUR", 20)

# Model providers
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "anthropic")          # anthropic | none
MODEL_NAME = os.getenv("MODEL_NAME", "claude-sonnet-5-5")
MODEL_API_KEY = os.getenv("MODEL_API_KEY", "")
PROVIDER_NAME = {"anthropic": "anthropic"}.get(MODEL_PROVIDER, MODEL_PROVIDER)

EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "voyage")     # voyage | openai | fake
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "voyage-4-lite")
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "")
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "")
EMBED_TIMEOUT_MS = _int("EMBED_TIMEOUT_MS", 2000)
