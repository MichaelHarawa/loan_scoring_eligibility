from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import random

try:
    from loan_scoring_engine.config import REQUESTED_PRODUCTS
except ModuleNotFoundError:  # Allows standalone parsing if this file is scanned as a DAG file.
    from config import REQUESTED_PRODUCTS


def stable_random(run_id: str, customer_id: str, source: str) -> random.Random:
    seed_source = f"{run_id}|{customer_id}|{source}".encode("utf-8")
    digest = hashlib.sha256(seed_source).hexdigest()
    return random.Random(int(digest[:16], 16))


def simulate_core_banking_api(customer_id: str, run_id: str) -> dict:
    rng = stable_random(run_id, customer_id, "core")

    income_base = rng.uniform(180000.0, 1600000.0)
    inflow_history = [round(income_base * rng.uniform(0.75, 1.25), 2) for _ in range(6)]
    monthly_income = round(sum(inflow_history) / len(inflow_history), 2)

    account_balance = round(rng.uniform(25000.0, monthly_income * 2.5), 2)
    monthly_expenses = round(monthly_income * rng.uniform(0.35, 0.90), 2)

    active_loans = rng.randint(0, 3)
    outstanding_loan = round(
        sum(rng.uniform(50000.0, 1800000.0) for _ in range(active_loans)), 2
    )
    repayment_delay_days = rng.randint(0, 65)
    on_time_ratio = round(rng.uniform(0.60, 1.00), 4)

    tx_count_30d = rng.randint(8, 260)
    avg_tx_value = round(rng.uniform(2500.0, 180000.0), 2)

    return {
        "customer_id": customer_id,
        "account_balance": account_balance,
        "inflow_history_6m": inflow_history,
        "monthly_income": monthly_income,
        "monthly_expenses": monthly_expenses,
        "outstanding_loan": outstanding_loan,
        "repayment_delay_days": repayment_delay_days,
        "repayment_on_time_ratio": on_time_ratio,
        "tx_count_30d": tx_count_30d,
        "avg_tx_value": avg_tx_value,
    }


def simulate_digital_channels_api(customer_id: str, run_id: str) -> dict:
    rng = stable_random(run_id, customer_id, "digital")

    mobile_sessions = rng.randint(1, 150)
    wallet_tx_volume = round(rng.uniform(0.0, 1200000.0), 2)
    internet_sessions = rng.randint(0, 90)
    digital_loan_apps = rng.randint(0, 4)
    internet_banking_active = rng.choice([0, 1])

    return {
        "customer_id": customer_id,
        "mobile_sessions_30d": mobile_sessions,
        "wallet_tx_volume_30d": wallet_tx_volume,
        "internet_sessions_30d": internet_sessions,
        "digital_loan_apps_12m": digital_loan_apps,
        "internet_banking_active": internet_banking_active,
    }


def simulate_crb_api(customer_id: str, run_id: str) -> dict:
    rng = stable_random(run_id, customer_id, "crb")

    bureau_score = rng.randint(300, 900)
    defaults_count = rng.randint(0, 4)
    months_since_default = rng.randint(0, 120)

    return {
        "customer_id": customer_id,
        "bureau_score": bureau_score,
        "defaults_count": defaults_count,
        "months_since_default": months_since_default,
    }


def build_acquisition_batch(run_id: str, batch_size: int) -> dict:
    now_utc = datetime.now(timezone.utc).isoformat()
    merged_records = []
    randomized_rows = []

    for index in range(1, batch_size + 1):
        customer_id = f"cust_{index:04d}"

        core = simulate_core_banking_api(customer_id, run_id)
        digital = simulate_digital_channels_api(customer_id, run_id)
        crb = simulate_crb_api(customer_id, run_id)

        selector_rng = stable_random(run_id, customer_id, "selector")
        requested_product = selector_rng.choice(REQUESTED_PRODUCTS)
        requested_tenure_months = selector_rng.choice([6, 12, 18, 24, 36, 48, 60])

        merged = {
            "run_id": run_id,
            "customer_id": customer_id,
            "ingested_at": now_utc,
            "requested_product": requested_product,
            "requested_tenure_months": requested_tenure_months,
            **core,
            **digital,
            **crb,
        }
        merged_records.append(merged)

        randomized_rows.extend(
            [
                (
                    run_id,
                    customer_id,
                    "core_banking",
                    json.dumps(core),
                    now_utc,
                ),
                (
                    run_id,
                    customer_id,
                    "digital_channels",
                    json.dumps(digital),
                    now_utc,
                ),
                (
                    run_id,
                    customer_id,
                    "credit_reference_bureau",
                    json.dumps(crb),
                    now_utc,
                ),
            ]
        )

    return {
        "run_id": run_id,
        "batch_size": batch_size,
        "records": merged_records,
        "randomized_rows": randomized_rows,
        "started_at": now_utc,
    }
