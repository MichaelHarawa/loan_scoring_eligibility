from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
SCORING_CONFIG_PATH = BASE_DIR / "scoring_config.json"

POSTGRES_CONN_ID = "local_postgres_etl"
PIPELINE_VERSION = "loan-prototype-2026.03"
MODEL_VERSION = "rule-weighted-v1.0.0"

DAG_ID = "loan_scoring_pipeline"
DAG_DESCRIPTION = (
    "Bank loan scoring DAG with simulated API acquisition, preprocessing, "
    "feature engineering, scoring, decisioning, and PostgreSQL outputs"
)
DAG_START_DATE = datetime(2024, 1, 1)
DAG_SCHEDULE = "*/5 * * * *"
DAG_TAGS = ["loan", "risk", "etl", "prototype"]

DEFAULT_ARGS = {
    "owner": "credit-risk-team",
    "depends_on_past": False,
    "retries": 3,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=10),
}

REQUESTED_PRODUCTS = ["PAYDAY", "PERSONAL", "MORTGAGE"]
DEFAULT_BATCH_SIZE = 40


def load_scoring_config() -> dict:
    with SCORING_CONFIG_PATH.open("r", encoding="utf-8") as config_file:
        return json.load(config_file)


SCORING_CONFIG = load_scoring_config()
