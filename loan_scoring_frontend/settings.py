from __future__ import annotations

import os


BANK_NAME = "National Bank"
SYSTEM_NAME = "Client Loan Scoring Engine"
AIRFLOW_CONN_ID = "local_postgres_etl"

SESSION_SECRET_KEY = os.getenv(
    "LOAN_UI_SECRET_KEY",
    "loan-ui-dev-secret-change-this-for-production",
)
SESSION_COOKIE_NAME = "loan_scoring_ui_session"
SESSION_DURATION_HOURS = int(os.getenv("LOAN_UI_SESSION_HOURS", "8"))

HOST = os.getenv("LOAN_UI_HOST", "127.0.0.1")
PORT = int(os.getenv("LOAN_UI_PORT", "8088"))
DEBUG = os.getenv("LOAN_UI_DEBUG", "false").strip().lower() in {"1", "true", "yes"}

# Optional fallback DB environment variables if Airflow connection lookup is unavailable.
DB_HOST = os.getenv("LOAN_UI_DB_HOST")
DB_PORT = os.getenv("LOAN_UI_DB_PORT")
DB_NAME = os.getenv("LOAN_UI_DB_NAME")
DB_USER = os.getenv("LOAN_UI_DB_USER")
DB_PASSWORD = os.getenv("LOAN_UI_DB_PASSWORD")
DB_SSLMODE = os.getenv("LOAN_UI_DB_SSLMODE", "prefer")
