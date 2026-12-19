"""TruckMind v6 — Unified API error handling and structured JSON responses."""
import logging
from flask import jsonify
from werkzeug.exceptions import HTTPException

log = logging.getLogger("truckmind.errors")


class AppError(Exception):
    """Domain/validation exception mapped to a structured JSON error."""

    def __init__(self, message: str, status_code: int = 400, code: str = "BAD_REQUEST", details=None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


def ok(data=None, meta=None, status_code: int = 200):
    """Standard success envelope."""
    payload = {"data": data}
    if meta is not None:
        payload["meta"] = meta
    return jsonify(payload), status_code


def fail(message: str, status_code: int = 400, code: str = "ERROR", details=None):
    """Standard error envelope."""
    return jsonify({"error": {"code": code, "message": message, "details": details}}), status_code


def register_error_handlers(app) -> None:
    """Attach global error handlers to the Flask application."""

    @app.errorhandler(AppError)
    def handle_app_error(err: AppError):
        return fail(err.message, err.status_code, err.code, err.details)

    @app.errorhandler(HTTPException)
    def handle_http_error(err: HTTPException):
        return fail(err.description, err.code or 500, f"HTTP_{err.code}")

    @app.errorhandler(Exception)
    def handle_unexpected(err: Exception):
        log.exception("Unhandled server error: %s", err)
        return fail("Erreur interne du serveur.", 500, "INTERNAL_ERROR")
