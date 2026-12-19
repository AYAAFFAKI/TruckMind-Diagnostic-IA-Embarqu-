"""Validation schemas and security helpers for TruckMind v6."""
from pathlib import Path
from typing import Any, Optional, Tuple
from flask import current_app, request, session
from app.errors import AppError

VEHICLE_STATUSES = (
    "disponible",
    "en_mission",
    "en_maintenance",
    "immobilise",
    "hors_service",
)

MISSION_STATUSES = (
    "planifiee",
    "en_attente",
    "en_cours",
    "terminee",
    "annulee",
    "en_retard",
)

# Strict backend state-machine transitions for missions
ALLOWED_MISSION_TRANSITIONS = {
    "planifiee": {"en_attente", "en_cours", "annulee"},
    "en_attente": {"planifiee", "en_cours", "annulee"},
    "en_cours": {"terminee", "en_retard", "annulee"},
    "en_retard": {"en_cours", "terminee", "annulee"},
    "terminee": set(),
    "annulee": set(),
}

NOTIFICATION_LEVELS = ("CRITIQUE", "WARNING", "INFO", "OK")
NOTIFICATION_CATEGORIES = (
    "maintenance",
    "securite",
    "logistique",
    "finance",
    "qualite",
    "incident",
    "systeme",
)

DEMO_ROLES = ("maintenance", "logistique", "finance", "manager")


def get_company_id(explicit: Optional[str] = None) -> str:
    """Resolve and validate active company_id.

    When a user is authenticated via Flask session, the session's company_id is
    STRICTLY enforced server-side so a user cannot read another company's data.
    """
    session_cid = session.get("company_id")
    if session_cid:
        return str(session_cid).strip().lower()
    cid = explicit
    if not cid:
        cid = request.args.get("company") or request.args.get("company_id")
    if not cid and request.is_json:
        body = request.get_json(silent=True) or {}
        cid = body.get("company_id") or body.get("company")
    if not cid:
        cid = current_app.config["DEFAULT_COMPANY_ID"]
    cid = str(cid).strip().lower()
    if cid not in current_app.config["VALID_COMPANY_IDS"]:
        raise AppError(
            f"Entreprise invalide : '{cid}'. Valeurs autorisées : {sorted(current_app.config['VALID_COMPANY_IDS'])}.",
            400,
            "INVALID_COMPANY",
        )
    return cid


def get_pagination(default_per_page: int = 24, max_per_page: int = 100) -> Tuple[int, int, int]:
    """Return (page, per_page, offset) with safe bounds."""
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    try:
        per_page = min(max_per_page, max(1, int(request.args.get("per_page", default_per_page))))
    except ValueError:
        per_page = default_per_page
    return page, per_page, (page - 1) * per_page


def require_str(data: dict, key: str, max_len: int = 200) -> str:
    val = data.get(key)
    if val is None or not str(val).strip():
        raise AppError(f"Champ requis manquant : '{key}'.", 400, "VALIDATION_ERROR")
    s = str(val).strip()
    if len(s) > max_len:
        raise AppError(f"Champ '{key}' trop long (max {max_len}).", 400, "VALIDATION_ERROR")
    return s


def optional_float(data: dict, key: str, min_val: Optional[float] = None, max_val: Optional[float] = None) -> Optional[float]:
    val = data.get(key)
    if val is None or val == "":
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        raise AppError(f"Champ '{key}' doit être numérique.", 400, "VALIDATION_ERROR")
    if min_val is not None and f < min_val:
        raise AppError(f"Champ '{key}' doit être >= {min_val}.", 400, "VALIDATION_ERROR")
    if max_val is not None and f > max_val:
        raise AppError(f"Champ '{key}' doit être <= {max_val}.", 400, "VALIDATION_ERROR")
    return f


def validate_enum(value: Any, allowed: tuple, field_name: str) -> str:
    s = str(value).strip().lower()
    allowed_lower = {a.lower(): a for a in allowed}
    if s not in allowed_lower:
        raise AppError(
            f"Valeur invalide pour '{field_name}' : '{value}'. Attendu : {list(allowed)}.",
            400,
            "VALIDATION_ERROR",
        )
    return allowed_lower[s]


def safe_resolve_in_dir(base_dir: Path, filename: str) -> Path:
    """Prevent path traversal when serving or reading files from a directory."""
    if not filename or "\x00" in filename:
        raise AppError("Nom de fichier invalide.", 400, "INVALID_FILENAME")
    base = base_dir.resolve()
    target = (base / filename).resolve()
    if target.parent != base and base not in target.parents:
        raise AppError("Accès au fichier interdit.", 403, "PATH_TRAVERSAL_BLOCKED")
    return target
