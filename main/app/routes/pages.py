"""TruckMind v6 — Page & health routes."""
from flask import Blueprint, current_app, render_template
from app.db import query_one
from app.errors import ok

bp = Blueprint("pages", __name__)


@bp.route("/")
def index():
    return render_template("v6.html")


@bp.route("/simulator")
def simulator_page():
    """Backward-compatible legacy simulator URL served by the v6 SPA."""
    return render_template("v6.html")


@bp.route("/notifications")
def notifications_page():
    """Backward-compatible legacy notifications URL served by the v6 SPA."""
    return render_template("v6.html")


@bp.route("/health")
def health():
    row = query_one("SELECT COUNT(*) AS companies FROM companies")
    return ok({
        "status": "ok",
        "app": current_app.config["APP_NAME"],
        "version": current_app.config["APP_VERSION"],
        "db_companies": row["companies"] if row else 0,
    })
