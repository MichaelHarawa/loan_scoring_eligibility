from __future__ import annotations

import math


def _clip(value: float, lower: float = 0.0, upper: float = 100.0) -> float:
    return max(lower, min(upper, value))


def _safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    if denominator == 0:
        return default
    return numerator / denominator


def _manual_checks(records: list[dict]) -> list[dict]:
    monthly_income_not_null = all(record.get("monthly_income") is not None for record in records)
    monthly_income_positive = all((record.get("monthly_income") or 0) > 0 for record in records)
    bureau_score_range = all(300 <= int(record.get("bureau_score", 0)) <= 900 for record in records)
    tx_count_non_negative = all((record.get("tx_count_30d") or 0) >= 0 for record in records)

    return [
        {"expectation": "monthly_income_not_null", "success": monthly_income_not_null},
        {"expectation": "monthly_income_positive", "success": monthly_income_positive},
        {"expectation": "bureau_score_range", "success": bureau_score_range},
        {"expectation": "tx_count_non_negative", "success": tx_count_non_negative},
    ]


def great_expectations_checks(records: list[dict]) -> dict:
    report = {
        "engine": "manual",
        "gx_version": None,
        "executed_with_gx": False,
        "success": True,
        "checks": [],
        "notes": "Manual validation only",
    }

    if not records:
        report["checks"] = _manual_checks(records)
        return report

    manual_checks = _manual_checks(records)

    try:
        import pandas as pd
        import great_expectations as gx

        report["engine"] = "great_expectations"
        report["gx_version"] = getattr(gx, "__version__", "unknown")

        if hasattr(gx, "from_pandas"):
            df = pd.DataFrame(records)
            gx_df = gx.from_pandas(df.copy())
            gx_results = [
                gx_df.expect_column_values_to_not_be_null("monthly_income"),
                gx_df.expect_column_values_to_be_between(
                    "monthly_income", min_value=0.01, strict_min=True
                ),
                gx_df.expect_column_values_to_be_between(
                    "bureau_score", min_value=300, max_value=900
                ),
                gx_df.expect_column_values_to_be_between(
                    "tx_count_30d", min_value=0, strict_min=False
                ),
            ]
            report["checks"] = [
                {
                    "expectation": item.get("expectation_config", {}).get(
                        "expectation_type", "unknown"
                    ),
                    "success": bool(item.get("success", False)),
                }
                for item in gx_results
            ]
            report["executed_with_gx"] = True
            report["success"] = all(item["success"] for item in report["checks"])
            report["notes"] = "Great Expectations dataframe checks executed"
            return report

        report["notes"] = (
            "Great Expectations installed but DataFrame API not available in this runtime; "
            "manual checks used"
        )
    except Exception as exc:  # pragma: no cover
        report["notes"] = f"Great Expectations fallback to manual checks: {exc}"

    report["checks"] = manual_checks
    report["success"] = all(check["success"] for check in manual_checks)
    return report


def preprocess_records(records: list[dict]) -> dict:
    validation_report = great_expectations_checks(records)

    clean_records = []
    invalid_records = []

    required_fields = [
        "customer_id",
        "monthly_income",
        "account_balance",
        "tx_count_30d",
        "outstanding_loan",
        "bureau_score",
    ]

    for record in records:
        record_copy = dict(record)
        customer_id = record_copy.get("customer_id", "unknown")

        missing_fields = [field for field in required_fields if field not in record_copy]
        if missing_fields:
            invalid_records.append(
                {
                    "customer_id": customer_id,
                    "reason": f"Missing required fields: {missing_fields}",
                }
            )
            continue

        if record_copy["monthly_income"] is None or float(record_copy["monthly_income"]) <= 0:
            invalid_records.append(
                {
                    "customer_id": customer_id,
                    "reason": "monthly_income must be > 0",
                }
            )
            continue

        account_balance = float(record_copy.get("account_balance", 0.0) or 0.0)
        record_copy["account_balance"] = max(0.0, account_balance)

        tx_count = int(record_copy.get("tx_count_30d", 0) or 0)
        record_copy["tx_count_30d"] = max(0, tx_count)

        record_copy["monthly_income"] = float(record_copy["monthly_income"])
        record_copy["monthly_expenses"] = float(
            record_copy.get("monthly_expenses", record_copy["monthly_income"] * 0.6)
        )
        record_copy["outstanding_loan"] = float(record_copy.get("outstanding_loan", 0.0) or 0.0)

        bureau_score = int(record_copy.get("bureau_score", 500) or 500)
        record_copy["bureau_score"] = max(300, min(900, bureau_score))

        record_copy["defaults_count"] = max(0, int(record_copy.get("defaults_count", 0) or 0))
        record_copy["months_since_default"] = max(
            0, int(record_copy.get("months_since_default", 120) or 120)
        )

        inflow = record_copy.get("inflow_history_6m", [])
        if not inflow:
            inflow = [record_copy["monthly_income"]] * 6
        inflow = [float(value) for value in inflow]
        record_copy["inflow_history_6m"] = inflow

        mean_income = sum(inflow) / len(inflow)
        variance = sum((value - mean_income) ** 2 for value in inflow) / len(inflow)
        std_income = math.sqrt(variance)
        coeff_var = _safe_div(std_income, mean_income, default=1.0)
        record_copy["salary_consistency"] = _clip((1.0 - coeff_var) * 100.0)

        clean_records.append(record_copy)

    return {
        "records": clean_records,
        "invalid_records": invalid_records,
        "validation_report": validation_report,
    }
