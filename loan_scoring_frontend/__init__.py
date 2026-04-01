from __future__ import annotations

from datetime import timedelta

from flask import Flask

from loan_scoring_frontend import settings
from loan_scoring_frontend.routes import ui_bp


def create_app() -> Flask:
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    app.config["SECRET_KEY"] = settings.SESSION_SECRET_KEY
    app.config["SESSION_COOKIE_NAME"] = settings.SESSION_COOKIE_NAME
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=settings.SESSION_DURATION_HOURS)

    app.register_blueprint(ui_bp)
    return app
