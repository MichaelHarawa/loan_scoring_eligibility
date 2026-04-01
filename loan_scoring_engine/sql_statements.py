"""SQL statements for the loan scoring pipeline.

All target tables for this DAG use the `demo_` prefix.
"""

TABLE_RANDOMIZED = "demo_loan_randomized_api_data"
TABLE_RESULTS = "demo_loan_scoring_results"
TABLE_LOGS = "demo_loan_decision_logs"
TABLE_EVENT_QUEUE = "demo_loan_decision_event_queue"
TABLE_METRICS = "demo_loan_pipeline_run_metrics"

CREATE_OBJECTS_SQL = f"""
CREATE TABLE IF NOT EXISTS public.{TABLE_RANDOMIZED} (
    run_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    source_system TEXT NOT NULL,
    payload JSONB NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (run_id, customer_id, source_system)
);

CREATE TABLE IF NOT EXISTS public.{TABLE_RESULTS} (
    run_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    pipeline_version TEXT NOT NULL,
    model_version TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL,
    product_type TEXT NOT NULL,
    behavior_score DOUBLE PRECISION NOT NULL,
    financial_score DOUBLE PRECISION NOT NULL,
    overall_score DOUBLE PRECISION NOT NULL,
    risk_class TEXT NOT NULL,
    decision TEXT NOT NULL,
    approved_amount NUMERIC(18,2) NOT NULL,
    max_affordable_amount NUMERIC(18,2) NOT NULL,
    recommended_tenure_months INTEGER NOT NULL,
    annual_interest_rate DOUBLE PRECISION NOT NULL,
    estimated_monthly_repayment NUMERIC(18,2) NOT NULL,
    decision_reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (run_id, customer_id)
);

CREATE TABLE IF NOT EXISTS public.{TABLE_LOGS} (
    log_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    event_ts TIMESTAMPTZ NOT NULL,
    explainability JSONB NOT NULL,
    payload JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS public.{TABLE_EVENT_QUEUE} (
    event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    decision_status TEXT NOT NULL,
    event_payload JSONB NOT NULL,
    published BOOLEAN NOT NULL DEFAULT FALSE,
    published_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, customer_id)
);

CREATE TABLE IF NOT EXISTS public.{TABLE_METRICS} (
    run_id TEXT PRIMARY KEY,
    dag_id TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    total_customers INTEGER NOT NULL,
    valid_customers INTEGER NOT NULL,
    invalid_customers INTEGER NOT NULL,
    approved INTEGER NOT NULL,
    conditional_approved INTEGER NOT NULL,
    declined INTEGER NOT NULL,
    validation_report JSONB NOT NULL,
    notes JSONB NOT NULL
);
"""

MIGRATE_LEGACY_RESULTS_SCHEMA_SQL = """
DO $$
BEGIN
    -- Rename legacy unprefixed tables to demo-prefixed names when safe.
    IF to_regclass('public.demo_loan_randomized_api_data') IS NULL
       AND to_regclass('public.loan_randomized_api_data') IS NOT NULL THEN
        ALTER TABLE public.loan_randomized_api_data RENAME TO demo_loan_randomized_api_data;
    END IF;

    IF to_regclass('public.demo_loan_scoring_results') IS NULL
       AND to_regclass('public.loan_scoring_results') IS NOT NULL THEN
        ALTER TABLE public.loan_scoring_results RENAME TO demo_loan_scoring_results;
    END IF;

    IF to_regclass('public.demo_loan_decision_logs') IS NULL
       AND to_regclass('public.loan_decision_logs') IS NOT NULL THEN
        ALTER TABLE public.loan_decision_logs RENAME TO demo_loan_decision_logs;
    END IF;

    IF to_regclass('public.demo_loan_decision_event_queue') IS NULL
       AND to_regclass('public.loan_decision_event_queue') IS NOT NULL THEN
        ALTER TABLE public.loan_decision_event_queue RENAME TO demo_loan_decision_event_queue;
    END IF;

    IF to_regclass('public.demo_loan_pipeline_run_metrics') IS NULL
       AND to_regclass('public.loan_pipeline_run_metrics') IS NOT NULL THEN
        ALTER TABLE public.loan_pipeline_run_metrics RENAME TO demo_loan_pipeline_run_metrics;
    END IF;

    -- Ensure results table has all required columns in mixed/legacy environments.
    IF to_regclass('public.demo_loan_scoring_results') IS NOT NULL THEN
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS run_id TEXT;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS pipeline_version TEXT;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS model_version TEXT;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS product_type TEXT;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS behavior_score DOUBLE PRECISION;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS financial_score DOUBLE PRECISION;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS overall_score DOUBLE PRECISION;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS risk_class TEXT;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS decision TEXT;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS approved_amount NUMERIC(18,2);
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS max_affordable_amount NUMERIC(18,2);
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS recommended_tenure_months INTEGER;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS annual_interest_rate DOUBLE PRECISION;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS estimated_monthly_repayment NUMERIC(18,2);
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS decision_reason TEXT;
        ALTER TABLE public.demo_loan_scoring_results ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();

        -- Legacy table may have id UUID NOT NULL without default.
        IF EXISTS (
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'demo_loan_scoring_results'
              AND column_name = 'id'
              AND udt_name = 'uuid'
              AND is_nullable = 'NO'
              AND column_default IS NULL
        ) THEN
            ALTER TABLE public.demo_loan_scoring_results
                ALTER COLUMN id SET DEFAULT (md5(random()::text || clock_timestamp()::text))::uuid;
        END IF;
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS ux_demo_loan_scoring_results_run_customer
    ON public.demo_loan_scoring_results (run_id, customer_id);
"""

UPSERT_RANDOMIZED_SOURCE_SQL = """
INSERT INTO public.demo_loan_randomized_api_data (
    run_id, customer_id, source_system, payload, ingested_at
) VALUES (%s, %s, %s, %s::jsonb, %s::timestamptz)
ON CONFLICT (run_id, customer_id, source_system)
DO UPDATE SET payload = EXCLUDED.payload, ingested_at = EXCLUDED.ingested_at;
"""

UPSERT_RESULTS_SQL = """
INSERT INTO public.demo_loan_scoring_results (
    run_id, customer_id, pipeline_version, model_version, processed_at,
    product_type, behavior_score, financial_score, overall_score, risk_class,
    decision, approved_amount, max_affordable_amount,
    recommended_tenure_months, annual_interest_rate,
    estimated_monthly_repayment, decision_reason
) VALUES (
    %s, %s, %s, %s, %s::timestamptz,
    %s, %s, %s, %s, %s,
    %s, %s, %s,
    %s, %s,
    %s, %s
)
ON CONFLICT (run_id, customer_id)
DO UPDATE SET
    pipeline_version = EXCLUDED.pipeline_version,
    model_version = EXCLUDED.model_version,
    processed_at = EXCLUDED.processed_at,
    product_type = EXCLUDED.product_type,
    behavior_score = EXCLUDED.behavior_score,
    financial_score = EXCLUDED.financial_score,
    overall_score = EXCLUDED.overall_score,
    risk_class = EXCLUDED.risk_class,
    decision = EXCLUDED.decision,
    approved_amount = EXCLUDED.approved_amount,
    max_affordable_amount = EXCLUDED.max_affordable_amount,
    recommended_tenure_months = EXCLUDED.recommended_tenure_months,
    annual_interest_rate = EXCLUDED.annual_interest_rate,
    estimated_monthly_repayment = EXCLUDED.estimated_monthly_repayment,
    decision_reason = EXCLUDED.decision_reason;
"""

UPSERT_RESULTS_WITH_ID_SQL = """
INSERT INTO public.demo_loan_scoring_results (
    id, run_id, customer_id, pipeline_version, model_version, processed_at,
    product_type, behavior_score, financial_score, overall_score, risk_class,
    decision, approved_amount, max_affordable_amount,
    recommended_tenure_months, annual_interest_rate,
    estimated_monthly_repayment, decision_reason
) VALUES (
    %s, %s, %s, %s, %s, %s::timestamptz,
    %s, %s, %s, %s, %s,
    %s, %s, %s,
    %s, %s,
    %s, %s
)
ON CONFLICT (run_id, customer_id)
DO UPDATE SET
    pipeline_version = EXCLUDED.pipeline_version,
    model_version = EXCLUDED.model_version,
    processed_at = EXCLUDED.processed_at,
    product_type = EXCLUDED.product_type,
    behavior_score = EXCLUDED.behavior_score,
    financial_score = EXCLUDED.financial_score,
    overall_score = EXCLUDED.overall_score,
    risk_class = EXCLUDED.risk_class,
    decision = EXCLUDED.decision,
    approved_amount = EXCLUDED.approved_amount,
    max_affordable_amount = EXCLUDED.max_affordable_amount,
    recommended_tenure_months = EXCLUDED.recommended_tenure_months,
    annual_interest_rate = EXCLUDED.annual_interest_rate,
    estimated_monthly_repayment = EXCLUDED.estimated_monthly_repayment,
    decision_reason = EXCLUDED.decision_reason;
"""

INSERT_DECISION_LOG_SQL = """
INSERT INTO public.demo_loan_decision_logs (
    log_id, run_id, customer_id, event_type, event_ts, explainability, payload
) VALUES (
    %s, %s, %s, %s, %s::timestamptz, %s::jsonb, %s::jsonb
)
ON CONFLICT (log_id) DO NOTHING;
"""

UPSERT_EVENT_QUEUE_SQL = """
INSERT INTO public.demo_loan_decision_event_queue (
    event_id, run_id, customer_id, decision_status, event_payload, published, published_at
) VALUES (
    %s, %s, %s, %s, %s::jsonb, %s, %s::timestamptz
)
ON CONFLICT (run_id, customer_id)
DO UPDATE SET
    decision_status = EXCLUDED.decision_status,
    event_payload = EXCLUDED.event_payload,
    published = EXCLUDED.published,
    published_at = EXCLUDED.published_at;
"""

UPSERT_RUN_METRICS_SQL = """
INSERT INTO public.demo_loan_pipeline_run_metrics (
    run_id, dag_id, started_at, completed_at,
    total_customers, valid_customers, invalid_customers,
    approved, conditional_approved, declined,
    validation_report, notes
) VALUES (
    %s, %s, %s::timestamptz, %s::timestamptz,
    %s, %s, %s,
    %s, %s, %s,
    %s::jsonb, %s::jsonb
)
ON CONFLICT (run_id)
DO UPDATE SET
    completed_at = EXCLUDED.completed_at,
    total_customers = EXCLUDED.total_customers,
    valid_customers = EXCLUDED.valid_customers,
    invalid_customers = EXCLUDED.invalid_customers,
    approved = EXCLUDED.approved,
    conditional_approved = EXCLUDED.conditional_approved,
    declined = EXCLUDED.declined,
    validation_report = EXCLUDED.validation_report,
    notes = EXCLUDED.notes;
"""

NOTIFY_DECISION_SQL = "SELECT pg_notify('loan_decision_events', %s);"
