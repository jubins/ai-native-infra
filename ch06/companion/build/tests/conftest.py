import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
os.environ.setdefault("EMBEDDING_PROVIDER", "fake")
os.environ.setdefault("MODEL_PROVIDER", "none")
