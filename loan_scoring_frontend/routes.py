from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO
import re

from flask import (
    Blueprint,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from loan_scoring_frontend import settings
from loan_scoring_frontend.auth import (
    authenticate,
    get_current_user,
    login_required,
    login_user,
    logout_user,
)
from loan_scoring_frontend.db import DatabaseConnectionError
from loan_scoring_frontend.repository import fetch_dashboard_dataset
from loan_scoring_frontend.services import build_dashboard_context


ui_bp = Blueprint("ui", __name__)


def _json_safe(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    return value


def _safe_filename_component(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value or "run")
    return cleaned.strip("_") or "run"


def _build_excel_export(context: dict) -> BytesIO:
    workbook = Workbook()
    detail_sheet = workbook.active
    detail_sheet.title = "Loan Decisions"

    headers = [
        "Run ID",
        "Customer ID",
        "Product Type",
        "Decision",
        "Risk Class",
        "Overall Score",
        "Behavior Score",
        "Financial Score",
        "Approved Amount",
        "Max Affordable Amount",
        "Tenure (Months)",
        "Annual Interest Rate (%)",
        "Estimated Monthly Repayment",
        "Decision Reason",
        "Top Positive Factors",
        "Top Negative Factors",
        "Action Hint",
    ]

    detail_sheet.append(headers)
    for cell in detail_sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="1C355E", end_color="1C355E", fill_type="solid")

    for customer in context.get("customers", []):
        positive_factors = ", ".join(
            f"{factor['label']} ({factor['score']})" for factor in customer.get("top_positive", [])
        )
        negative_factors = ", ".join(
            f"{factor['label']} ({factor['score']})" for factor in customer.get("top_negative", [])
        )

        detail_sheet.append(
            [
                customer.get("run_id"),
                customer.get("customer_id"),
                customer.get("product_type"),
                customer.get("decision"),
                customer.get("risk_class"),
                customer.get("overall_score"),
                customer.get("behavior_score"),
                customer.get("financial_score"),
                customer.get("approved_amount"),
                customer.get("max_affordable_amount"),
                customer.get("recommended_tenure_months"),
                customer.get("annual_interest_rate"),
                customer.get("estimated_monthly_repayment"),
                customer.get("decision_reason"),
                positive_factors,
                negative_factors,
                customer.get("action_hint"),
            ]
        )

    # Readability tweaks for exported spreadsheet.
    column_widths = {
        "A": 32,
        "B": 16,
        "C": 14,
        "D": 24,
        "E": 14,
        "F": 12,
        "G": 12,
        "H": 13,
        "I": 16,
        "J": 20,
        "K": 16,
        "L": 21,
        "M": 24,
        "N": 44,
        "O": 36,
        "P": 36,
        "Q": 44,
    }
    for col, width in column_widths.items():
        detail_sheet.column_dimensions[col].width = width

    summary_sheet = workbook.create_sheet("Run Summary")
    summary_sheet.append(["Metric", "Value"])
    for cell in summary_sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="1C355E", end_color="1C355E", fill_type="solid")

    summary = context.get("summary", {})
    summary_rows = [
        ("Run ID", context.get("active_run_id")),
        ("Total Customers", summary.get("total_customers", 0)),
        ("Eligible", summary.get("approved", 0)),
        ("Conditionally Eligible", summary.get("conditional", 0)),
        ("Not Eligible", summary.get("declined", 0)),
        ("Average Score", summary.get("average_score", 0.0)),
        ("Average Loan Offer", summary.get("average_approved_amount", 0.0)),
        ("Low Risk", summary.get("low_risk", 0)),
        ("Medium Risk", summary.get("medium_risk", 0)),
        ("High Risk", summary.get("high_risk", 0)),
    ]
    for row in summary_rows:
        summary_sheet.append(list(row))
    summary_sheet.column_dimensions["A"].width = 32
    summary_sheet.column_dimensions["B"].width = 28

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


@ui_bp.app_context_processor
def inject_global_context():
    return {
        "bank_name": settings.BANK_NAME,
        "system_name": settings.SYSTEM_NAME,
        "current_user": get_current_user(),
    }


@ui_bp.before_request
def assign_user_context():
    g.current_user = get_current_user()


@ui_bp.route("/")
def index():
    if get_current_user():
        return redirect(url_for("ui.dashboard"))
    return redirect(url_for("ui.login"))


@ui_bp.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user():
        return redirect(url_for("ui.dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")

        user_profile = authenticate(username=username, password=password)
        if user_profile:
            login_user(user_profile)
            flash("Signed in successfully.", "success")
            return redirect(url_for("ui.dashboard"))

        flash("Invalid username or password.", "danger")

    return render_template("login.html")


@ui_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("ui.login"))


@ui_bp.route("/dashboard")
@login_required
def dashboard():
    selected_run_id = request.args.get("run_id")

    try:
        dataset = fetch_dashboard_dataset(selected_run_id=selected_run_id)
        context = build_dashboard_context(dataset)
        error_message = None
    except DatabaseConnectionError as exc:
        context = build_dashboard_context({})
        error_message = str(exc)
    except Exception as exc:  # pragma: no cover
        context = build_dashboard_context({})
        error_message = f"Unexpected dashboard error: {exc}"

    return render_template(
        "dashboard.html",
        dashboard=context,
        error_message=error_message,
    )


@ui_bp.route("/api/dashboard-data")
@login_required
def api_dashboard_data():
    selected_run_id = request.args.get("run_id")
    try:
        dataset = fetch_dashboard_dataset(selected_run_id=selected_run_id)
        context = build_dashboard_context(dataset)
        return jsonify(_json_safe(context))
    except DatabaseConnectionError as exc:
        return jsonify({"error": str(exc)}), 503


@ui_bp.route("/download/decisions.xlsx")
@login_required
def download_decisions_excel():
    selected_run_id = request.args.get("run_id")
    try:
        dataset = fetch_dashboard_dataset(selected_run_id=selected_run_id)
        context = build_dashboard_context(dataset)
    except DatabaseConnectionError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("ui.dashboard", run_id=selected_run_id))

    if not context.get("active_run_id"):
        flash("No run data available to export.", "warning")
        return redirect(url_for("ui.dashboard"))

    excel_buffer = _build_excel_export(context)
    run_component = _safe_filename_component(str(context.get("active_run_id", "run")))
    filename = f"loan_scoring_{run_component}.xlsx"

    return send_file(
        excel_buffer,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
