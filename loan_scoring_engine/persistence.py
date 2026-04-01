from __future__ import annotations

from datetime import datetime, timezone
import json
import uuid

from airflow.providers.postgres.hooks.postgres import PostgresHook

try:
    from loan_scoring_engine.sql_statements import (
        CREATE_OBJECTS_SQL,
        INSERT_DECISION_LOG_SQL,
        MIGRATE_LEGACY_RESULTS_SCHEMA_SQL,
        NOTIFY_DECISION_SQL,
        UPSERT_EVENT_QUEUE_SQL,
        UPSERT_RANDOMIZED_SOURCE_SQL,
        UPSERT_RESULTS_SQL,
        UPSERT_RESULTS_WITH_ID_SQL,
        UPSERT_RUN_METRICS_SQL,
    )
except ModuleNotFoundError:  # Allows standalone parsing if this file is scanned as a DAG file.
    from sql_statements import (
        CREATE_OBJECTS_SQL,
        INSERT_DECISION_LOG_SQL,
        MIGRATE_LEGACY_RESULTS_SCHEMA_SQL,
        NOTIFY_DECISION_SQL,
        UPSERT_EVENT_QUEUE_SQL,
        UPSERT_RANDOMIZED_SOURCE_SQL,
        UPSERT_RESULTS_SQL,
        UPSERT_RESULTS_WITH_ID_SQL,
        UPSERT_RUN_METRICS_SQL,
    )


def initialize_objects(postgres_conn_id: str) -> None:
    hook = PostgresHook(postgres_conn_id=postgres_conn_id)
    hook.run(CREATE_OBJECTS_SQL)
    hook.run(MIGRATE_LEGACY_RESULTS_SCHEMA_SQL)


def persist_randomized_api_data(postgres_conn_id: str, rows: list[tuple]) -> None:
    if not rows:
        return

    hook = PostgresHook(postgres_conn_id=postgres_conn_id)
    conn = hook.get_conn()
    try:
        with conn.cursor() as cursor:
            cursor.executemany(UPSERT_RANDOMIZED_SOURCE_SQL, rows)
        conn.commit()
    finally:
        conn.close()


def persist_results_and_logs(postgres_conn_id: str, scoring_payload: dict) -> dict:
    decisions = scoring_payload["decisions"]
    now_utc = datetime.now(timezone.utc).isoformat()

    result_rows = []
    log_rows = []

    for row in decisions:
        result_rows.append(
            (
                row["run_id"],
                row["customer_id"],
                row["pipeline_version"],
                row["model_version"],
                row["processed_at"],
                row["product_type"],
                row["behavior_score"],
                row["financial_score"],
                row["overall_score"],
                row["risk_class"],
                row["decision"],
                row["approved_amount"],
                row["max_affordable_amount"],
                row["recommended_tenure_months"],
                row["annual_interest_rate"],
                row["estimated_monthly_repayment"],
                row["decision_reason"],
            )
        )

        log_rows.append(
            (
                str(uuid.uuid4()),
                row["run_id"],
                row["customer_id"],
                "DECISION_MADE",
                now_utc,
                json.dumps(row["explainability"]),
                json.dumps(
                    {
                        "decision": row["decision"],
                        "decision_reason": row["decision_reason"],
                        "scores": {
                            "behavior": row["behavior_score"],
                            "financial": row["financial_score"],
                            "overall": row["overall_score"],
                        },
                        "loan_terms": {
                            "approved_amount": row["approved_amount"],
                            "recommended_tenure_months": row[
                                "recommended_tenure_months"
                            ],
                            "estimated_monthly_repayment": row[
                                "estimated_monthly_repayment"
                            ],
                            "annual_interest_rate": row["annual_interest_rate"],
                        },
                    }
                ),
            )
        )

    hook = PostgresHook(postgres_conn_id=postgres_conn_id)
    conn = hook.get_conn()
    try:
        with conn.cursor() as cursor:
            # Self-heal legacy schema even if initialize task was not rerun after code changes.
            cursor.execute(MIGRATE_LEGACY_RESULTS_SCHEMA_SQL)

            cursor.execute(
                """
                SELECT udt_name, is_nullable, column_default
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'demo_loan_scoring_results'
                  AND column_name = 'id';
                """
            )
            id_column = cursor.fetchone()

            if (
                id_column
                and id_column[0] == "uuid"
                and id_column[1] == "NO"
                and id_column[2] is None
            ):
                rows_with_id = [(str(uuid.uuid4()), *row) for row in result_rows]
                cursor.executemany(UPSERT_RESULTS_WITH_ID_SQL, rows_with_id)
            else:
                cursor.executemany(UPSERT_RESULTS_SQL, result_rows)
            cursor.executemany(INSERT_DECISION_LOG_SQL, log_rows)
        conn.commit()
    finally:
        conn.close()

    approved = sum(1 for row in decisions if row["decision"] == "APPROVE")
    conditional = sum(1 for row in decisions if row["decision"] == "CONDITIONAL_APPROVAL")
    declined = sum(1 for row in decisions if row["decision"] == "DECLINE")

    return {
        "run_id": scoring_payload["run_id"],
        "started_at": scoring_payload["started_at"],
        "completed_at": now_utc,
        "total_customers": scoring_payload["total_customers"],
        "valid_customers": len(decisions),
        "invalid_customers": len(scoring_payload["invalid_records"]),
        "approved": approved,
        "conditional_approved": conditional,
        "declined": declined,
        "validation_report": scoring_payload["validation_report"],
        "decisions": decisions,
    }


def persist_event_queue_and_notify(postgres_conn_id: str, run_payload: dict) -> dict:
    queue_rows = []
    notify_payloads = []
    now_utc = datetime.now(timezone.utc).isoformat()

    for row in run_payload["decisions"]:
        event_payload = {
            "run_id": row["run_id"],
            "customer_id": row["customer_id"],
            "decision": row["decision"],
            "overall_score": row["overall_score"],
            "risk_class": row["risk_class"],
            "approved_amount": row["approved_amount"],
            "product_type": row["product_type"],
            "tenure_months": row["recommended_tenure_months"],
            "timestamp": now_utc,
        }

        queue_rows.append(
            (
                str(uuid.uuid4()),
                row["run_id"],
                row["customer_id"],
                row["decision"],
                json.dumps(event_payload),
                True,
                now_utc,
            )
        )
        notify_payloads.append(event_payload)

    hook = PostgresHook(postgres_conn_id=postgres_conn_id)
    conn = hook.get_conn()
    try:
        with conn.cursor() as cursor:
            cursor.executemany(UPSERT_EVENT_QUEUE_SQL, queue_rows)

            for payload in notify_payloads:
                channel_payload = json.dumps(payload)
                if len(channel_payload) > 7900:
                    channel_payload = channel_payload[:7900]
                cursor.execute(NOTIFY_DECISION_SQL, (channel_payload,))

        conn.commit()
    finally:
        conn.close()

    return {
        "run_id": run_payload["run_id"],
        "started_at": run_payload["started_at"],
        "completed_at": run_payload["completed_at"],
        "total_customers": run_payload["total_customers"],
        "valid_customers": run_payload["valid_customers"],
        "invalid_customers": run_payload["invalid_customers"],
        "approved": run_payload["approved"],
        "conditional_approved": run_payload["conditional_approved"],
        "declined": run_payload["declined"],
        "validation_report": run_payload["validation_report"],
        "published_events": len(queue_rows),
    }


def persist_run_metrics(
    postgres_conn_id: str,
    run_payload: dict,
    dag_id: str,
    pipeline_version: str,
    model_version: str,
) -> None:
    notes = {
        "pipeline_version": pipeline_version,
        "model_version": model_version,
        "published_events": run_payload["published_events"],
        "observability": {
            "retries_enabled": True,
            "idempotent_upserts": True,
            "audit_logs_enabled": True,
            "event_channel": "loan_decision_events",
            "secret_management": "Use Airflow connections/secret backends; Vault recommended in production",
        },
    }

    params = (
        run_payload["run_id"],
        dag_id,
        run_payload["started_at"],
        run_payload["completed_at"],
        run_payload["total_customers"],
        run_payload["valid_customers"],
        run_payload["invalid_customers"],
        run_payload["approved"],
        run_payload["conditional_approved"],
        run_payload["declined"],
        json.dumps(run_payload["validation_report"]),
        json.dumps(notes),
    )

    hook = PostgresHook(postgres_conn_id=postgres_conn_id)
    hook.run(UPSERT_RUN_METRICS_SQL, parameters=params)
