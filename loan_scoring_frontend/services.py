from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal


DECISION_LABELS = {
    "APPROVE": "Eligible",
    "CONDITIONAL_APPROVAL": "Conditionally Eligible",
    "DECLINE": "Not Eligible",
}


def _to_float(value, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _friendly_factor_name(name: str) -> str:
    return name.replace("_", " ").title()


def _normalize_factor_list(raw_factors) -> list[dict]:
    normalized = []
    if not isinstance(raw_factors, list):
        return normalized

    for item in raw_factors:
        factor_name = None
        factor_score = None

        if isinstance(item, (list, tuple)) and len(item) >= 2:
            factor_name, factor_score = item[0], item[1]
        elif isinstance(item, dict):
            factor_name = item.get("name") or item.get("factor")
            factor_score = item.get("score")

        if factor_name is None:
            continue

        normalized.append(
            {
                "name": str(factor_name),
                "label": _friendly_factor_name(str(factor_name)),
                "score": round(_to_float(factor_score), 2),
            }
        )

    return normalized


def _suggest_action(decision: str, risk_class: str) -> str:
    if decision == "APPROVE":
        if risk_class == "LOW_RISK":
            return "Proceed to offer and disbursement checks."
        return "Proceed with standard verification before disbursement."

    if decision == "CONDITIONAL_APPROVAL":
        return "Request additional documents and assign manual underwriter review."

    return "Decline for now and provide customer with credit-improvement guidance."


def _build_customer_record(row: dict) -> dict:
    explainability = row.get("explainability") or {}
    top_positive = _normalize_factor_list(explainability.get("top_positive_factors"))
    top_negative = _normalize_factor_list(explainability.get("top_negative_factors"))

    decision = str(row.get("decision", ""))
    decision_reason = str(row.get("decision_reason", "")).strip()
    decision_label = DECISION_LABELS.get(decision, decision or "Unknown")

    decline_reason = decision_reason
    if decision == "DECLINE" and top_negative:
        weakest = ", ".join(item["label"] for item in top_negative[:2])
        decline_reason = f"{decision_reason}. Key concerns: {weakest}."

    return {
        "customer_id": row.get("customer_id"),
        "run_id": row.get("run_id"),
        "product_type": row.get("product_type"),
        "decision": decision,
        "decision_label": decision_label,
        "risk_class": row.get("risk_class"),
        "behavior_score": round(_to_float(row.get("behavior_score")), 2),
        "financial_score": round(_to_float(row.get("financial_score")), 2),
        "overall_score": round(_to_float(row.get("overall_score")), 2),
        "approved_amount": round(_to_float(row.get("approved_amount")), 2),
        "max_affordable_amount": round(_to_float(row.get("max_affordable_amount")), 2),
        "recommended_tenure_months": int(_to_float(row.get("recommended_tenure_months"), 0)),
        "annual_interest_rate": round(_to_float(row.get("annual_interest_rate")) * 100.0, 2),
        "estimated_monthly_repayment": round(_to_float(row.get("estimated_monthly_repayment")), 2),
        "decision_reason": decision_reason,
        "decline_reason": decline_reason,
        "top_positive": top_positive,
        "top_negative": top_negative,
        "processed_at": row.get("processed_at"),
        "action_hint": _suggest_action(decision, str(row.get("risk_class", ""))),
    }


def _build_top_decline_drivers(declined_customers: list[dict]) -> list[dict]:
    counter = Counter()
    for customer in declined_customers:
        for factor in customer.get("top_negative", [])[:2]:
            counter[factor["label"]] += 1

    return [
        {"factor": factor, "count": total}
        for factor, total in counter.most_common(5)
    ]


def _build_product_performance(customers: list[dict]) -> list[dict]:
    grouped = defaultdict(list)
    for customer in customers:
        grouped[customer["product_type"]].append(customer)

    rows = []
    for product_type, items in grouped.items():
        total = len(items)
        approved_like = sum(
            1
            for item in items
            if item["decision"] in {"APPROVE", "CONDITIONAL_APPROVAL"}
        )
        average_score = sum(item["overall_score"] for item in items) / max(total, 1)
        rows.append(
            {
                "product_type": product_type,
                "total": total,
                "approval_rate": round((approved_like / max(total, 1)) * 100.0, 1),
                "average_score": round(average_score, 2),
            }
        )

    rows.sort(key=lambda item: item["approval_rate"], reverse=True)
    return rows


def _build_decision_visuals(
    approved_count: int,
    conditional_count: int,
    declined_count: int,
    total_customers: int,
) -> list[dict]:
    safe_total = max(total_customers, 1)
    return [
        {
            "key": "APPROVE",
            "label": "Eligible",
            "count": approved_count,
            "pct": round((approved_count / safe_total) * 100.0, 1),
        },
        {
            "key": "CONDITIONAL_APPROVAL",
            "label": "Conditionally Eligible",
            "count": conditional_count,
            "pct": round((conditional_count / safe_total) * 100.0, 1),
        },
        {
            "key": "DECLINE",
            "label": "Not Eligible",
            "count": declined_count,
            "pct": round((declined_count / safe_total) * 100.0, 1),
        },
    ]


def _build_risk_visuals(risk_counts: Counter, total_customers: int) -> list[dict]:
    safe_total = max(total_customers, 1)
    return [
        {
            "key": "LOW_RISK",
            "label": "Low Risk",
            "count": risk_counts.get("LOW_RISK", 0),
            "pct": round((risk_counts.get("LOW_RISK", 0) / safe_total) * 100.0, 1),
        },
        {
            "key": "MEDIUM_RISK",
            "label": "Medium Risk",
            "count": risk_counts.get("MEDIUM_RISK", 0),
            "pct": round((risk_counts.get("MEDIUM_RISK", 0) / safe_total) * 100.0, 1),
        },
        {
            "key": "HIGH_RISK",
            "label": "High Risk",
            "count": risk_counts.get("HIGH_RISK", 0),
            "pct": round((risk_counts.get("HIGH_RISK", 0) / safe_total) * 100.0, 1),
        },
    ]


def build_dashboard_context(dataset: dict) -> dict:
    rows = dataset.get("decisions", [])
    customers = [_build_customer_record(row) for row in rows]

    approved = [item for item in customers if item["decision"] == "APPROVE"]
    conditional = [item for item in customers if item["decision"] == "CONDITIONAL_APPROVAL"]
    declined = [item for item in customers if item["decision"] == "DECLINE"]

    total_customers = len(customers)
    average_score = (
        round(sum(item["overall_score"] for item in customers) / total_customers, 2)
        if total_customers
        else 0.0
    )

    average_approved_amount = (
        round(
            sum(item["approved_amount"] for item in approved + conditional)
            / max(len(approved + conditional), 1),
            2,
        )
        if (approved or conditional)
        else 0.0
    )

    risk_counts = Counter(item["risk_class"] for item in customers)

    metrics = dataset.get("metrics") or {}
    queue_summary = dataset.get("queue_summary") or []
    source_summary = dataset.get("source_summary") or []

    insights = [
        f"{len(approved) + len(conditional)} out of {total_customers} customers are currently eligible (including conditional approvals).",
        f"Average overall score for this run is {average_score}.",
    ]

    if declined:
        primary_driver = _build_top_decline_drivers(declined)
        if primary_driver:
            insights.append(
                f"Most frequent decline driver: {primary_driver[0]['factor']} ({primary_driver[0]['count']} customers)."
            )

    if metrics:
        invalid_customers = int(_to_float(metrics.get("invalid_customers"), 0))
        if invalid_customers > 0:
            insights.append(
                f"{invalid_customers} records were filtered by validation before scoring."
            )

    return {
        "active_run_id": dataset.get("active_run_id"),
        "run_choices": dataset.get("run_choices", []),
        "customers": customers,
        "approved_customers": approved,
        "conditional_customers": conditional,
        "declined_customers": declined,
        "summary": {
            "total_customers": total_customers,
            "approved": len(approved),
            "conditional": len(conditional),
            "declined": len(declined),
            "average_score": average_score,
            "average_approved_amount": average_approved_amount,
            "low_risk": risk_counts.get("LOW_RISK", 0),
            "medium_risk": risk_counts.get("MEDIUM_RISK", 0),
            "high_risk": risk_counts.get("HIGH_RISK", 0),
        },
        "metrics": metrics,
        "queue_summary": queue_summary,
        "source_summary": source_summary,
        "top_decline_drivers": _build_top_decline_drivers(declined),
        "product_performance": _build_product_performance(customers),
        "decision_visuals": _build_decision_visuals(
            approved_count=len(approved),
            conditional_count=len(conditional),
            declined_count=len(declined),
            total_customers=total_customers,
        ),
        "risk_visuals": _build_risk_visuals(
            risk_counts=risk_counts,
            total_customers=total_customers,
        ),
        "insights": insights,
    }
