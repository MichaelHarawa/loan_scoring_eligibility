from __future__ import annotations

import json

from loan_scoring_frontend.db import db_cursor


TABLE_RESULTS = "public.demo_loan_scoring_results"
TABLE_LOGS = "public.demo_loan_decision_logs"
TABLE_METRICS = "public.demo_loan_pipeline_run_metrics"
TABLE_QUEUE = "public.demo_loan_decision_event_queue"
TABLE_RANDOMIZED = "public.demo_loan_randomized_api_data"


def _as_json(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return {}
    return {}


def fetch_recent_runs(limit: int = 20) -> list[dict]:
    sql = f"""
    SELECT
        run_id,
        MAX(created_at) AS latest_recorded_at,
        COUNT(*) AS customer_count
    FROM {TABLE_RESULTS}
    WHERE run_id IS NOT NULL
    GROUP BY run_id
    ORDER BY latest_recorded_at DESC
    LIMIT %s;
    """

    with db_cursor() as cursor:
        cursor.execute(sql, (limit,))
        rows = cursor.fetchall() or []

    return [dict(row) for row in rows]


def fetch_dashboard_dataset(selected_run_id: str | None = None) -> dict:
    run_choices = fetch_recent_runs(limit=30)

    if not run_choices:
        return {
            "run_choices": [],
            "active_run_id": None,
            "decisions": [],
            "metrics": None,
            "queue_summary": [],
            "source_summary": [],
        }

    available_run_ids = {run["run_id"] for run in run_choices}
    active_run_id = selected_run_id if selected_run_id in available_run_ids else run_choices[0]["run_id"]

    decisions_sql = f"""
    SELECT
        r.run_id,
        r.customer_id,
        r.product_type,
        r.decision,
        r.risk_class,
        r.behavior_score,
        r.financial_score,
        r.overall_score,
        r.approved_amount,
        r.max_affordable_amount,
        r.recommended_tenure_months,
        r.annual_interest_rate,
        r.estimated_monthly_repayment,
        r.decision_reason,
        r.pipeline_version,
        r.model_version,
        r.processed_at,
        r.created_at,
        lg.explainability,
        lg.payload AS log_payload,
        lg.event_ts AS latest_event_ts
    FROM {TABLE_RESULTS} r
    LEFT JOIN LATERAL (
        SELECT explainability, payload, event_ts
        FROM {TABLE_LOGS} l
        WHERE l.run_id = r.run_id
          AND l.customer_id = r.customer_id
        ORDER BY l.event_ts DESC
        LIMIT 1
    ) lg ON TRUE
    WHERE r.run_id = %s
    ORDER BY r.overall_score DESC, r.customer_id ASC;
    """

    metrics_sql = f"""
    SELECT *
    FROM {TABLE_METRICS}
    WHERE run_id = %s
    LIMIT 1;
    """

    queue_sql = f"""
    SELECT decision_status, COUNT(*) AS total
    FROM {TABLE_QUEUE}
    WHERE run_id = %s
    GROUP BY decision_status
    ORDER BY decision_status;
    """

    source_sql = f"""
    SELECT source_system, COUNT(*) AS total
    FROM {TABLE_RANDOMIZED}
    WHERE run_id = %s
    GROUP BY source_system
    ORDER BY source_system;
    """

    with db_cursor() as cursor:
        cursor.execute(decisions_sql, (active_run_id,))
        decision_rows = cursor.fetchall() or []

        cursor.execute(metrics_sql, (active_run_id,))
        metrics_row = cursor.fetchone()

        cursor.execute(queue_sql, (active_run_id,))
        queue_rows = cursor.fetchall() or []

        cursor.execute(source_sql, (active_run_id,))
        source_rows = cursor.fetchall() or []

    decisions = []
    for row in decision_rows:
        item = dict(row)
        item["explainability"] = _as_json(item.get("explainability"))
        item["log_payload"] = _as_json(item.get("log_payload"))
        decisions.append(item)

    return {
        "run_choices": run_choices,
        "active_run_id": active_run_id,
        "decisions": decisions,
        "metrics": dict(metrics_row) if metrics_row else None,
        "queue_summary": [dict(row) for row in queue_rows],
        "source_summary": [dict(row) for row in source_rows],
    }
