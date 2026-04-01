# Loan Scoring Pipeline (Airflow)

This project implements an Apache Airflow DAG that simulates multi-source banking data, validates and scores customers, applies credit policy decisions, and persists outcomes to PostgreSQL.

The implementation is designed for readability and scale:
- Thin DAG entrypoint
- Modular business logic
- Externalized scoring configuration
- Schema compatibility migration for legacy tables
- Audit/event outputs for downstream systems

## 1) What This Pipeline Does

The DAG ID is `loan_scoring_pipeline`.

On each run, the pipeline does the following:
1. Creates required PostgreSQL objects if missing.
2. Simulates upstream API payloads from:
- Core banking
- Digital channels
- Credit reference bureau
3. Stores randomized raw source payloads.
4. Validates and preprocesses records (Great Expectations if available; manual fallback if not).
5. Engineers behavioral and financial features.
6. Computes weighted scores and a lending decision.
7. Persists scored decisions and explainability audit logs.
8. Pushes event payloads to an event-queue table and emits `pg_notify` notifications.
9. Persists run-level metrics for observability.

## 2) Project Structure

```
loan_scoring_pipeline/
  loan_scoring_pipeline.py              # DAG entrypoint and task wiring
  .airflowignore                        # Prevent helper package from being parsed as DAGs
  loan_scoring_engine/
    __init__.py
    config.py                           # DAG constants, connection ID, config loading
    scoring_config.json                 # Scoring weights, thresholds, caps, rates
    simulation.py                       # Simulated source-system APIs and batch generation
    validation.py                       # Validation + preprocessing (GX optional)
    scoring.py                          # Feature engineering, scoring, policy decision logic
    sql_statements.py                   # DDL, DML, upserts, migration SQL
    persistence.py                      # DB writes, event publish, run metrics
```

## 3) Key Runtime Configuration

Defined in `loan_scoring_engine/config.py`:
- `POSTGRES_CONN_ID = "local_postgres_etl"`
- `DAG_ID = "loan_scoring_pipeline"`
- `DAG_SCHEDULE = "*/5 * * * *"`
- `DEFAULT_BATCH_SIZE = 40`

Scoring model and policy config is externalized in:
- `loan_scoring_engine/scoring_config.json`

This lets developers tune thresholds/weights without rewriting DAG wiring.

## 4) PostgreSQL Tables Created/Used

1. `public.demo_loan_randomized_api_data`
- Raw simulated source payloads by `(run_id, customer_id, source_system)`

2. `public.demo_loan_scoring_results`
- Main scoring and decision output
- Idempotency key: `(run_id, customer_id)`

3. `public.demo_loan_decision_logs`
- Audit and explainability payloads per decision event

4. `public.demo_loan_decision_event_queue`
- Queue-like table for front-end/message-consumer integration

5. `public.demo_loan_pipeline_run_metrics`
- Run-level counts and validation/observability notes

## 5) Legacy Schema Compatibility

This code supports environments where `demo_loan_scoring_results` existed before refactor.

Compatibility behavior:
- Adds missing modern columns via migration SQL.
- Creates unique index on `(run_id, customer_id)` if missing.
- Handles legacy `id UUID NOT NULL` behavior by:
- setting a default in migration where possible
- inserting generated UUIDs when required

Migration SQL location:
- `loan_scoring_engine/sql_statements.py` (`MIGRATE_LEGACY_RESULTS_SCHEMA_SQL`)

Execution points:
- `initialize_postgres_objects` task
- Defensive re-run inside `persist_results_and_logs`

## 6) How to Set Up Locally

1. Install Python dependencies in your Airflow environment.
- Required: Airflow + Postgres provider
- Optional: `great_expectations`, `pandas`

2. Place this folder under your Airflow DAGs path.

3. Ensure Airflow connection exists:
- Connection ID: `local_postgres_etl`
- Type: `Postgres`
- Host/schema/user/password/port as appropriate

4. Restart Airflow components.
- Scheduler
- Webserver

5. Unpause and trigger the DAG.

## 7) Triggering the DAG

Manual trigger with default batch size:
- Trigger `loan_scoring_pipeline` from UI

Manual trigger with custom batch size:
- DAG run config example:
```json
{
  "batch_size": 100
}
```

## 8) How to Verify a Run

Check task success in this order:
1. `initialize_postgres_objects`
2. `acquire_data_from_simulated_apis`
3. `preprocess_and_validate`
4. `feature_engineering`
5. `score_and_decide`
6. `persist_results_and_logs`
7. `publish_realtime_decision_events`
8. `write_run_metrics`

Example SQL checks:

```sql
SELECT decision, COUNT(*)
FROM public.demo_loan_scoring_results
GROUP BY decision
ORDER BY decision;
```

```sql
SELECT customer_id, event_type, event_ts, explainability
FROM public.demo_loan_decision_logs
ORDER BY event_ts DESC
LIMIT 20;
```

```sql
SELECT run_id, total_customers, valid_customers, invalid_customers, approved, conditional_approved, declined
FROM public.demo_loan_pipeline_run_metrics
ORDER BY completed_at DESC
LIMIT 20;
```

To listen for realtime notify events (PostgreSQL client session):

```sql
LISTEN loan_decision_events;
```

## 9) Troubleshooting Guide

Problem: `Broken DAG ... ModuleNotFoundError: No module named 'loan_scoring_engine'`
- Cause: helper module scanned directly as DAG module in some parse modes.
- Fixes in code:
- `.airflowignore` excludes helper package paths
- fallback imports in helper modules

Problem: `column "run_id" ... does not exist`
- Cause: old table schema predates refactor.
- Fix: rerun from `initialize_postgres_objects` or trigger a fresh run so migration executes.

Problem: `null value in column "id" ... violates not-null constraint`
- Cause: legacy `id` column remains required.
- Fix: migration/default + explicit ID insert fallback is implemented in persistence layer.

Problem: `conn_id local_postgres_etl isn't defined`
- Cause: Airflow connection missing in active Airflow environment.
- Fix: create connection in the same Airflow instance used by scheduler/worker.

## 10) Developer Workflow

When changing scoring policy:
1. Update `loan_scoring_engine/scoring_config.json`.
2. If logic changes are needed, edit `loan_scoring_engine/scoring.py`.
3. Validate syntax:
- `python3 -m py_compile loan_scoring_pipeline.py loan_scoring_engine/*.py`
4. Restart scheduler if DAG parsing behavior changed.

When changing schema:
1. Update DDL/upsert SQL in `loan_scoring_engine/sql_statements.py`.
2. Keep migration SQL backward-compatible.
3. Ensure idempotency (`IF NOT EXISTS`, upserts, unique keys).

## 11) Production Hardening Notes

Current prototype already includes:
- Retries with exponential backoff
- Idempotent upserts
- Audit/event persistence
- Explainability payload logging

Recommended next improvements:
- Move scoring logic to dedicated decision service with versioned model registry.
- Add stronger data contracts with full Great Expectations suite.
- Add dead-letter handling for event publishing failures.
- Add richer observability (metrics dashboard + alerting).
- Use secret backends (Vault) for credentials and key rotation.
- Add API/message-bus consumer service for instantaneous front-end decisions.

---

Owner notes:
- If you see scheduler parse errors, always check `.airflowignore` first.
- If persistence fails after schema changes, rerun from `initialize_postgres_objects` to apply migrations.

## 12) Local Front-End (Bank Staff Dashboard)

A localhost UI is available under:
- `loan_scoring_frontend/`

Purpose:
- Secure login for staff users (demo credentials)
- Decision dashboard grouped by eligibility category
- Customer-level reasons and explainability highlights
- Loan details (amount, tenure, repayment, rate)
- Run-level operational metrics and event/source summaries

Run command:

```bash
cd /home/mgota/airflow/dags/loan_scoring_pipeline
AIRFLOW_HOME=/home/mgota/airflow \
  /home/mgota/Documents/etl/airflow_venv/bin/python -m loan_scoring_frontend.app
```

Open:
- `http://127.0.0.1:8088/login`

Demo users:
- `loan_officer` / `LoanOfficer@123`
- `branch_manager` / `Manager@123`

Notes:
- UI reads from `demo_` prefixed PostgreSQL tables.
- It first attempts Airflow connection `local_postgres_etl`.
- If unavailable, use fallback env vars (`LOAN_UI_DB_HOST`, `LOAN_UI_DB_NAME`, `LOAN_UI_DB_USER`, etc.).
