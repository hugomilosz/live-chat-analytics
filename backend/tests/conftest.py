import os


# Tests cover the deterministic pipeline by default; model-enabled behaviour
# is exercised separately so local .env settings cannot slow or alter the suite.
os.environ["SENTIMENT_MODEL_ENABLED"] = "false"
