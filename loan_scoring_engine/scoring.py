from __future__ import annotations

from datetime import datetime, timezone


def clip(value: float, lower: float = 0.0, upper: float = 100.0) -> float:
    return max(lower, min(upper, value))


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    if denominator == 0:
        return default
    return numerator / denominator


def score_from_ratio(ratio: float, good_low: float, good_high: float) -> float:
    if ratio <= good_low:
        return 100.0
    if ratio >= good_high:
        return 0.0
    normalized = 1.0 - safe_div((ratio - good_low), (good_high - good_low), default=1.0)
    return clip(normalized * 100.0)


def amortized_payment(principal: float, annual_rate: float, months: int) -> float:
    if principal <= 0 or months <= 0:
        return 0.0
    monthly_rate = annual_rate / 12.0
    if monthly_rate <= 0:
        return principal / months
    powered = (1 + monthly_rate) ** months
    payment = principal * (monthly_rate * powered) / (powered - 1)
    return round(payment, 2)


def risk_class(overall_score: float) -> str:
    if overall_score >= 80:
        return "LOW_RISK"
    if overall_score >= 60:
        return "MEDIUM_RISK"
    return "HIGH_RISK"


def engineer_features(records: list[dict]) -> list[dict]:
    engineered = []

    for record in records:
        monthly_income = float(record["monthly_income"])
        account_balance = float(record["account_balance"])
        monthly_expenses = float(record.get("monthly_expenses", monthly_income * 0.6))
        outstanding_loan = float(record.get("outstanding_loan", 0.0))
        tx_count = float(record.get("tx_count_30d", 0))
        avg_tx_value = float(record.get("avg_tx_value", 0.0))

        debt_to_income = safe_div(outstanding_loan, monthly_income, default=10.0)

        current_assets = account_balance + (monthly_income * 0.50)
        current_liabilities = monthly_expenses + (outstanding_loan / 12.0)
        current_ratio = safe_div(current_assets, current_liabilities, default=0.0)
        quick_ratio = safe_div(
            account_balance + (monthly_income * 0.15),
            current_liabilities,
            default=0.0,
        )

        debt_to_equity = safe_div(outstanding_loan, account_balance + 50000.0, default=100.0)
        debt_to_assets = safe_div(
            outstanding_loan,
            (outstanding_loan + account_balance + monthly_income + 50000.0),
            default=1.0,
        )

        monthly_surplus = monthly_income - monthly_expenses
        profit_margin = safe_div(monthly_surplus, monthly_income, default=-1.0)
        return_on_assets = safe_div(monthly_surplus, account_balance + 1.0, default=-1.0)

        asset_turnover = safe_div(tx_count * avg_tx_value, account_balance + 1.0, default=0.0)
        inventory_turnover_proxy = safe_div(
            float(record.get("wallet_tx_volume_30d", 0.0)),
            (monthly_income + 1.0),
            default=0.0,
        )

        record_features = {
            **record,
            "debt_to_income": debt_to_income,
            "current_ratio": current_ratio,
            "quick_ratio": quick_ratio,
            "debt_to_equity": debt_to_equity,
            "debt_to_assets": debt_to_assets,
            "profit_margin": profit_margin,
            "return_on_assets": return_on_assets,
            "asset_turnover": asset_turnover,
            "inventory_turnover_proxy": inventory_turnover_proxy,
            "monthly_surplus": monthly_surplus,
        }
        engineered.append(record_features)

    return engineered


def score_records(
    records: list[dict],
    scoring_config: dict,
    pipeline_version: str,
    model_version: str,
    run_id: str,
) -> list[dict]:
    decisions = []

    for record in records:
        income_stability_score = clip(float(record.get("salary_consistency", 0.0)))

        transaction_behavior_score = clip(
            (clip(record["tx_count_30d"] / 2.5) * 0.6)
            + (clip(100 - (record["debt_to_income"] * 20.0)) * 0.4)
        )

        repayment_history_score = clip(
            (100.0 - (record["defaults_count"] * 22.0))
            - (record["repayment_delay_days"] * 0.7)
            + (record["months_since_default"] * 0.2)
        )

        account_activity_score = clip(
            (clip(record["tx_count_30d"] / 2.3) * 0.7)
            + (clip(safe_div(record["account_balance"], record["monthly_income"]) * 50.0) * 0.3)
        )

        digital_footprint_score = clip(
            (clip(record["mobile_sessions_30d"] / 1.4) * 0.45)
            + (clip(record["internet_sessions_30d"] * 1.3) * 0.35)
            + (clip(record["digital_loan_apps_12m"] * 25.0) * 0.20)
        )

        other_factors_score = clip(
            (clip((record["bureau_score"] - 300) / 6.0) * 0.8)
            + (clip(record["internet_banking_active"] * 100.0) * 0.2)
        )

        behavior_weights = scoring_config["behavior_weights"]
        behavior_score = (
            income_stability_score * behavior_weights["income_stability"]
            + transaction_behavior_score * behavior_weights["transaction_behavior"]
            + repayment_history_score * behavior_weights["repayment_history"]
            + account_activity_score * behavior_weights["account_activity"]
            + digital_footprint_score * behavior_weights["digital_footprint"]
            + other_factors_score * behavior_weights["other_factors"]
        )

        liquidity_score = clip(
            (clip(safe_div(record["current_ratio"], 2.0) * 100.0) * 0.5)
            + (clip(safe_div(record["quick_ratio"], 1.5) * 100.0) * 0.5)
        )

        solvency_score = clip(
            (score_from_ratio(record["debt_to_equity"], good_low=0.4, good_high=2.5) * 0.55)
            + (score_from_ratio(record["debt_to_assets"], good_low=0.25, good_high=0.85) * 0.45)
        )

        profitability_score = clip(
            (clip((record["profit_margin"] + 0.25) * 200.0) * 0.6)
            + (clip((record["return_on_assets"] + 0.20) * 180.0) * 0.4)
        )

        efficiency_score = clip(
            (clip(record["asset_turnover"] * 12.0) * 0.6)
            + (clip(record["inventory_turnover_proxy"] * 40.0) * 0.4)
        )

        financial_score = (
            liquidity_score + solvency_score + profitability_score + efficiency_score
        ) / 4.0

        overall_score = (behavior_score + financial_score) / 2.0
        derived_risk_class = risk_class(overall_score)

        approve_threshold = scoring_config["decision_thresholds"]["approve"]
        conditional_threshold = scoring_config["decision_thresholds"]["conditional"]

        if overall_score >= approve_threshold:
            decision = "APPROVE"
        elif overall_score >= conditional_threshold:
            decision = "CONDITIONAL_APPROVAL"
        else:
            decision = "DECLINE"

        requested_tenure = int(record.get("requested_tenure_months", 12))
        if decision == "APPROVE":
            max_tenure = 72
        elif decision == "CONDITIONAL_APPROVAL":
            max_tenure = 48
        else:
            max_tenure = 12

        tenure = min(max(requested_tenure, 6), max_tenure)
        monthly_income = float(record["monthly_income"])
        max_affordable_amount = 0.30 * monthly_income * tenure

        product_type = str(record.get("requested_product", "PERSONAL"))
        product_cap = scoring_config["product_caps"].get(
            product_type,
            scoring_config["product_caps"]["PERSONAL"],
        )
        regulatory_cap = scoring_config["regulatory_cap"]

        raw_approved = min(max_affordable_amount, product_cap, regulatory_cap)
        approved_amount = 0.0 if decision == "DECLINE" else round(raw_approved, 2)

        annual_rate = scoring_config["interest_rates"][derived_risk_class]
        monthly_repayment = amortized_payment(approved_amount, annual_rate, tenure)

        explainability = {
            "component_scores": {
                "income_stability": round(income_stability_score, 2),
                "transaction_behavior": round(transaction_behavior_score, 2),
                "repayment_history": round(repayment_history_score, 2),
                "account_activity": round(account_activity_score, 2),
                "digital_footprint": round(digital_footprint_score, 2),
                "other_factors": round(other_factors_score, 2),
                "liquidity": round(liquidity_score, 2),
                "solvency": round(solvency_score, 2),
                "profitability": round(profitability_score, 2),
                "efficiency": round(efficiency_score, 2)
            },
            "top_positive_factors": sorted(
                [
                    ("income_stability", income_stability_score),
                    ("transaction_behavior", transaction_behavior_score),
                    ("repayment_history", repayment_history_score),
                    ("digital_footprint", digital_footprint_score),
                    ("liquidity", liquidity_score),
                    ("solvency", solvency_score),
                ],
                key=lambda item: item[1],
                reverse=True,
            )[:3],
            "top_negative_factors": sorted(
                [
                    ("income_stability", income_stability_score),
                    ("transaction_behavior", transaction_behavior_score),
                    ("repayment_history", repayment_history_score),
                    ("digital_footprint", digital_footprint_score),
                    ("liquidity", liquidity_score),
                    ("solvency", solvency_score),
                ],
                key=lambda item: item[1],
            )[:3],
        }

        decision_reason = (
            f"overall={overall_score:.2f}, behavior={behavior_score:.2f}, "
            f"financial={financial_score:.2f}, risk={derived_risk_class}"
        )

        decisions.append(
            {
                "run_id": run_id,
                "customer_id": record["customer_id"],
                "pipeline_version": pipeline_version,
                "model_version": model_version,
                "processed_at": datetime.now(timezone.utc).isoformat(),
                "product_type": product_type,
                "behavior_score": round(behavior_score, 2),
                "financial_score": round(financial_score, 2),
                "overall_score": round(overall_score, 2),
                "risk_class": derived_risk_class,
                "decision": decision,
                "approved_amount": approved_amount,
                "max_affordable_amount": round(max_affordable_amount, 2),
                "recommended_tenure_months": tenure,
                "annual_interest_rate": annual_rate,
                "estimated_monthly_repayment": monthly_repayment,
                "decision_reason": decision_reason,
                "explainability": explainability,
                "source_features": record,
            }
        )

    return decisions
