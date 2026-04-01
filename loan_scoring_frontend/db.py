from __future__ import annotations

from contextlib import contextmanager
import logging
import os
from urllib.parse import parse_qs, unquote, urlparse

import psycopg2
from psycopg2.extras import RealDictCursor

from loan_scoring_frontend import settings


class DatabaseConnectionError(RuntimeError):
    """Raised when frontend DB connection settings cannot be resolved."""


_AIRFLOW_HOOK_LOOKUP_FAILED = False


def _resolve_db_config_from_airflow_env() -> dict | None:
    env_var = f"AIRFLOW_CONN_{settings.AIRFLOW_CONN_ID.upper()}"
    connection_uri = os.getenv(env_var)
    if not connection_uri:
        return None

    parsed = urlparse(connection_uri)
    if parsed.scheme not in {"postgres", "postgresql", "postgresql+psycopg2"}:
        return None

    query = parse_qs(parsed.query or "")
    return {
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "dbname": (parsed.path or "/").lstrip("/"),
        "user": unquote(parsed.username or ""),
        "password": unquote(parsed.password or ""),
        "sslmode": query.get("sslmode", [settings.DB_SSLMODE])[0],
    }


def _resolve_db_config_from_airflow() -> dict | None:
    global _AIRFLOW_HOOK_LOOKUP_FAILED

    if _AIRFLOW_HOOK_LOOKUP_FAILED:
        return None

    try:
        from airflow.hooks.base import BaseHook
    except Exception:
        _AIRFLOW_HOOK_LOOKUP_FAILED = True
        return None

    connection_logger = logging.getLogger("airflow.models.connection")
    previous_level = connection_logger.level
    connection_logger.setLevel(logging.CRITICAL)
    try:
        conn = BaseHook.get_connection(settings.AIRFLOW_CONN_ID)
    except Exception:
        _AIRFLOW_HOOK_LOOKUP_FAILED = True
        return None
    finally:
        connection_logger.setLevel(previous_level)

    if not conn.host or not conn.schema or not conn.login:
        _AIRFLOW_HOOK_LOOKUP_FAILED = True
        return None

    extra = conn.extra_dejson or {}
    return {
        "host": conn.host,
        "port": conn.port or 5432,
        "dbname": conn.schema,
        "user": conn.login,
        "password": conn.password,
        "sslmode": extra.get("sslmode", settings.DB_SSLMODE),
    }


def _resolve_db_config_from_env() -> dict | None:
    if not all([settings.DB_HOST, settings.DB_NAME, settings.DB_USER]):
        return None

    return {
        "host": settings.DB_HOST,
        "port": int(settings.DB_PORT) if settings.DB_PORT else 5432,
        "dbname": settings.DB_NAME,
        "user": settings.DB_USER,
        "password": settings.DB_PASSWORD,
        "sslmode": settings.DB_SSLMODE,
    }


def resolve_db_config() -> dict:
    db_config = (
        _resolve_db_config_from_airflow_env()
        or _resolve_db_config_from_airflow()
        or _resolve_db_config_from_env()
    )
    if db_config:
        return db_config

    raise DatabaseConnectionError(
        "Unable to resolve PostgreSQL credentials. "
        "Ensure Airflow connection 'local_postgres_etl' is available or set "
        "LOAN_UI_DB_HOST/LOAN_UI_DB_NAME/LOAN_UI_DB_USER environment variables."
    )


def get_connection():
    db_config = resolve_db_config()
    return psycopg2.connect(
        cursor_factory=RealDictCursor,
        connect_timeout=6,
        **db_config,
    )


@contextmanager
def db_cursor(commit: bool = False):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            yield cursor
        if commit:
            conn.commit()
    finally:
        conn.close()
