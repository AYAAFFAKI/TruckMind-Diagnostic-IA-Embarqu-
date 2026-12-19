"""TruckMind v6 — Flask Application Factory."""
import logging
from flask import Flask
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from app.config import Config
from app import db as db_mod
from app.errors import register_error_handlers


def create_app(config_class=Config) -> Flask:
    """Create and configure the TruckMind v6 Flask application."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )

    app = Flask(
        __name__,
        template_folder=str(config_class.MAIN_DIR / "templates"),
        static_folder=str(config_class.MAIN_DIR / "static"),
    )
    app.config.from_object(config_class)

    # Restrictive CORS configured via environment
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})

    # Reasonable rate limiter
    limiter = Limiter(
        app=app,
        key_func=get_remote_address,
        default_limits=[app.config["RATELIMIT_DEFAULT"]],
        enabled=app.config.get("RATELIMIT_ENABLED", True),
    )
    app.extensions["limiter"] = limiter

    # Security headers
    @app.after_request
    def set_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        return response

    db_mod.init_app(app)
    register_error_handlers(app)

    # Register modular Blueprints
    from app.routes import pages, core_api, fleet_api, ops_api, ai_api, auth_api
    app.register_blueprint(pages.bp)
    app.register_blueprint(auth_api.bp)
    app.register_blueprint(core_api.bp)
    app.register_blueprint(fleet_api.bp)
    app.register_blueprint(ops_api.bp)
    app.register_blueprint(ai_api.bp)

    # Ensure users table, demo accounts and additive live-mission schema exist if DB is already built
    with app.app_context():
        try:
            if app.config["DB_PATH"].exists():
                db_mod.ensure_mission_live_columns(db_mod.get_db())
                auth_api.ensure_users_table()
        except Exception:
            pass

    return app
