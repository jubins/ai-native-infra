"""Unit tests run on the triage modules directly: no Docker, no keys, no network."""
import os
import sys

os.environ.setdefault("MODEL_PROVIDER", "fake")
os.environ.setdefault("EMBEDDING_PROVIDER", "fake")
os.environ.setdefault("MODEL_API_KEY", "")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "triage"))
