from __future__ import annotations

from functools import wraps

from flask import flash, g, redirect, session, url_for
from werkzeug.security import check_password_hash

from loan_scoring_frontend.test_credentials import TEST_USERS


SESSION_USER_KEY = "user_profile"


def authenticate(username: str, password: str) -> dict | None:
    user = TEST_USERS.get(username.strip().lower())
    if not user:
        return None

    if not check_password_hash(user["password_hash"], password):
        return None

    return {
        "username": username.strip().lower(),
        "full_name": user["full_name"],
        "role": user["role"],
    }


def login_user(user_profile: dict) -> None:
    session[SESSION_USER_KEY] = user_profile


def logout_user() -> None:
    session.pop(SESSION_USER_KEY, None)


def get_current_user() -> dict | None:
    return session.get(SESSION_USER_KEY)


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            flash("Please sign in to access the dashboard.", "warning")
            return redirect(url_for("ui.login"))

        g.current_user = user
        return view_func(*args, **kwargs)

    return wrapped
