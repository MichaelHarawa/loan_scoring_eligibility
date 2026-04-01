"""Loan scoring DAG entrypoint.

This file is intentionally small. Business rules, SQL, validation, and persistence
logic are split into `loan_scoring_engine/*` for readability and scalability.
"""

from __future__ import annotations

import os
import sys

from airflow.decorators import dag, task
from airflow.operators.python import get_current_context

# Ensure sibling package imports work when Airflow parses the DAG from any cwd.
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from loan_scoring_engine.config import (
    DAG_DESCRIPTION,
    DAG_ID,
    DAG_SCHEDULE,
    DAG_START_DATE,
    DAG_TAGS,
    DEFAULT_ARGS,
    DEFAULT_BATCH_SIZE,
    MODEL_VERSION,
    PIPELINE_VERSION,
    POSTGRES_CONN_ID,
    SCORING_CONFIG,
)
from loan_scoring_engine.persistence import (
    initialize_objects,
    persist_event_queue_and_notify,
    persist_randomized_api_data,
    persist_results_and_logs,
    persist_run_metrics,
)
from loan_scoring_engine.scoring import engineer_features, score_records
from loan_scoring_engine.simulation import build_acquisition_batch
from loan_scoring_engine.validation import preprocess_records


@dag(
    dag_id=DAG_ID,
    description=DAG_DESCRIPTION,
    default_args=DEFAULT_ARGS,
    start_date=DAG_START_DATE,
    schedule=DAG_SCHEDULE,
    catchup=False,
    max_active_runs=1,
    tags=DAG_TAGS,
)
def loan_scoring_pipeline():
    @task(task_id="initialize_postgres_objects")
    def initialize_postgres_objects() -> None:
        initialize_objects(POSTGRES_CONN_ID)

    @task(task_id="acquire_data_from_simulated_apis")
    def acquire_data_from_simulated_apis() -> dict:
        context = get_current_context()
        run_id = context["run_id"]
        dag_run = context.get("dag_run")

        batch_size = DEFAULT_BATCH_SIZE
        if dag_run and dag_run.conf:
            batch_size = int(dag_run.conf.get("batch_size", batch_size))

        acquisition = build_acquisition_batch(run_id=run_id, batch_size=batch_size)
        persist_randomized_api_data(
            postgres_conn_id=POSTGRES_CONN_ID,
            rows=acquisition["randomized_rows"],
        )

        return {
            "run_id": acquisition["run_id"],
            "batch_size": acquisition["batch_size"],
            "records": acquisition["records"],
            "started_at": acquisition["started_at"],
        }

    @task(task_id="preprocess_and_validate")
    def preprocess_and_validate(acquisition_payload: dict) -> dict:
        processed = preprocess_records(acquisition_payload["records"])
        return {
            "run_id": acquisition_payload["run_id"],
            "started_at": acquisition_payload["started_at"],
            "total_customers": acquisition_payload["batch_size"],
            "records": processed["records"],
            "invalid_records": processed["invalid_records"],
            "validation_report": processed["validation_report"],
        }

    @task(task_id="feature_engineering")
    def feature_engineering(preprocessed_payload: dict) -> dict:
        return {
            "run_id": preprocessed_payload["run_id"],
            "started_at": preprocessed_payload["started_at"],
            "total_customers": preprocessed_payload["total_customers"],
            "records": engineer_features(preprocessed_payload["records"]),
            "invalid_records": preprocessed_payload["invalid_records"],
            "validation_report": preprocessed_payload["validation_report"],
        }

    @task(task_id="score_and_decide")
    def score_and_decide(feature_payload: dict) -> dict:
        decisions = score_records(
            records=feature_payload["records"],
            scoring_config=SCORING_CONFIG,
            pipeline_version=PIPELINE_VERSION,
            model_version=MODEL_VERSION,
            run_id=feature_payload["run_id"],
        )

        return {
            "run_id": feature_payload["run_id"],
            "started_at": feature_payload["started_at"],
            "total_customers": feature_payload["total_customers"],
            "invalid_records": feature_payload["invalid_records"],
            "validation_report": feature_payload["validation_report"],
            "decisions": decisions,
        }

    @task(task_id="persist_results_and_logs")
    def persist_results_and_logs_task(scoring_payload: dict) -> dict:
        return persist_results_and_logs(
            postgres_conn_id=POSTGRES_CONN_ID,
            scoring_payload=scoring_payload,
        )

    @task(task_id="publish_realtime_decision_events")
    def publish_realtime_decision_events(run_payload: dict) -> dict:
        return persist_event_queue_and_notify(
            postgres_conn_id=POSTGRES_CONN_ID,
            run_payload=run_payload,
        )

    @task(task_id="write_run_metrics")
    def write_run_metrics(run_payload: dict) -> None:
        persist_run_metrics(
            postgres_conn_id=POSTGRES_CONN_ID,
            run_payload=run_payload,
            dag_id=DAG_ID,
            pipeline_version=PIPELINE_VERSION,
            model_version=MODEL_VERSION,
        )

    initialized = initialize_postgres_objects()
    acquired = acquire_data_from_simulated_apis()
    preprocessed = preprocess_and_validate(acquired)
    featured = feature_engineering(preprocessed)
    scored = score_and_decide(featured)
    persisted = persist_results_and_logs_task(scored)
    published = publish_realtime_decision_events(persisted)
    write_run_metrics(published)

    initialized >> acquired


loan_scoring_pipeline_dag = loan_scoring_pipeline()
