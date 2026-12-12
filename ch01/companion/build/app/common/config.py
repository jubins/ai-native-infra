"""Settings shared by every process in the chapter 1 build.

All values come from the environment, so one image runs the gateway, the
three domain services, the control-plane job and the command-line tools.
Defaults are the values chapter 1 gives.
"""
import os


def _int(name, default):
    return int(os.getenv(name, str(default)))


def _float(name, default):
    return float(os.getenv(name, str(default)))


DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://platform:platform@postgres:5432/platform")

# Section 1.7: three domain services behind one gateway.
BACKENDS = ("catalog", "checkout", "orders")
SERVICE_NAME = os.getenv("SERVICE_NAME", "")
SERVICE_PORT = _int("SERVICE_PORT", 8000)

# Gateway (fast path). The table is reloaded in the background; a request
# never waits on the control plane or on the table store.
GATEWAY_PORT = _int("GATEWAY_PORT", 8080)
GATEWAY_MODE = os.getenv("GATEWAY_MODE", "table")          # table | model_in_path
TABLE_RELOAD_S = _float("TABLE_RELOAD_S", 2)
UPSTREAM_TIMEOUT_S = _float("UPSTREAM_TIMEOUT_S", 5)

# Listing 1.1: the anti-pattern's per-request model call.
IN_PATH_TIMEOUT_MS = _int("IN_PATH_TIMEOUT_MS", 2000)

# Listing 1.2 and Table 1.2: the routing control plane.
REFRESH_INTERVAL_S = _int("REFRESH_INTERVAL_S", 300)        # "runs every five minutes"
REFRESH_TIMEOUT_S = _float("REFRESH_TIMEOUT_S", 30)         # timeout = 30 s
SAMPLE_SIZE = _int("SAMPLE_SIZE", 100)                      # "a hundred misrouted requests"
MAX_CHANGE_SHARE = _float("MAX_CHANGE_SHARE", 0.10)         # "more than ten percent of routes"
PROTECTED_PREFIX = "/checkout"                              # needs the checkout team
PROTECTED_OWNER = "checkout"
STALE_ALERT_MIN = _int("STALE_ALERT_MIN", 30)               # page on-call after 30 minutes
AUDIT_RETENTION_MONTHS = _int("AUDIT_RETENTION_MONTHS", 13)

# Listing 1.3: the autoscaler.
CPU_THRESHOLD = _float("CPU_THRESHOLD", 70)
SCALE_TIMEOUT_S = _float("SCALE_TIMEOUT_S", 2)
SCALE_MIN_CONFIDENCE = _float("SCALE_MIN_CONFIDENCE", 0.6)

# Model provider. Read through ask_model only.
#   anthropic (default) | openai | fake (deterministic, no key) | none
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "anthropic")
MODEL_API_KEY = os.getenv("MODEL_API_KEY", "")
MODEL_BASE_URL = os.getenv("MODEL_BASE_URL", "")
_DEFAULT_MODEL = {"anthropic": "claude-sonnet-5-5", "fake": "fake-deterministic"}
MODEL_NAME = os.getenv("MODEL_NAME") or _DEFAULT_MODEL.get(MODEL_PROVIDER, "")

# Where usage rows go when Postgres is not reachable (standalone demos).
USAGE_LOG = os.getenv("USAGE_LOG", "model_usage.jsonl")
