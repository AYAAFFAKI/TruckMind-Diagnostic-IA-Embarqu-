"""TruckMind v6 — Company + Role Authentication API (Flask session + hashed passwords)."""
from flask import Blueprint, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import execute_write, get_db, query_one
from app.errors import AppError, ok
from app.schemas.validators import require_str

bp = Blueprint("auth_api", __name__, url_prefix="/api/auth")

# Demo accounts: 3 companies × 4 roles (12 accounts)
# Passwords are stored hashed via werkzeug.security (scrypt/pbkdf2).
DEMO_ACCOUNTS = [
    # Transport Atlas
    ("atlas_manager", "Atlas@2026!", "atlas", "manager", "Directeur Général — Transport Atlas"),
    ("atlas_maintenance", "AtlasMnt@2026!", "atlas", "maintenance", "Resp. Maintenance — Transport Atlas"),
    ("atlas_logistique", "AtlasLog@2026!", "atlas", "logistique", "Resp. Logistique — Transport Atlas"),
    ("atlas_finance", "AtlasFin@2026!", "atlas", "finance", "Resp. Finance — Transport Atlas"),
    # LogiMaroc
    ("logi_manager", "Logi@2026!", "logimaroc", "manager", "Directeur Général — LogiMaroc"),
    ("logi_maintenance", "LogiMnt@2026!", "logimaroc", "maintenance", "Resp. Maintenance — LogiMaroc"),
    ("logi_logistique", "LogiLog@2026!", "logimaroc", "logistique", "Resp. Logistique — LogiMaroc"),
    ("logi_finance", "LogiFin@2026!", "logimaroc", "finance", "Resp. Finance — LogiMaroc"),
    # TransNord
    ("nord_manager", "Nord@2026!", "transnord", "manager", "Directeur Général — TransNord"),
    ("nord_maintenance", "NordMnt@2026!", "transnord", "maintenance", "Resp. Maintenance — TransNord"),
    ("nord_logistique", "NordLog@2026!", "transnord", "logistique", "Resp. Logistique — TransNord"),
    ("nord_finance", "NordFin@2026!", "transnord", "finance", "Resp. Finance — TransNord"),
]


def ensure_users_table() -> None:
    """Create users table if missing and seed the 12 demo company/role accounts."""
    db = get_db()
    db.execute(
        """CREATE TABLE IF NOT EXISTS users (
               id            INTEGER PRIMARY KEY AUTOINCREMENT,
               username      TEXT NOT NULL UNIQUE,
               password_hash TEXT NOT NULL,
               company_id    TEXT NOT NULL,
               role          TEXT NOT NULL CHECK (role IN ('manager','maintenance','logistique','finance')),
               full_name     TEXT NOT NULL,
               is_active     INTEGER NOT NULL DEFAULT 1,
               created_at    TEXT NOT NULL DEFAULT (datetime('now')),
               FOREIGN KEY (company_id) REFERENCES companies(id)
           )"""
    )
    for username, plain_pw, cid, role, full_name in DEMO_ACCOUNTS:
        exists = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if not exists:
            db.execute(
                """INSERT INTO users (username, password_hash, company_id, role, full_name)
                   VALUES (?, ?, ?, ?, ?)""",
                (username, generate_password_hash(plain_pw), cid, role, full_name),
            )
    db.commit()


@bp.route("/login", methods=["POST"])
def login():
    ensure_users_table()
    data = request.get_json(silent=True) or {}
    username = require_str(data, "username", 80).lower()
    password = require_str(data, "password", 120)

    user = query_one(
        """SELECT u.id, u.username, u.password_hash, u.company_id, u.role, u.full_name, u.is_active,
                  c.name AS company_name
           FROM users u
           JOIN companies c ON u.company_id = c.id
           WHERE LOWER(u.username) = ?""",
        (username,),
    )
    if not user or not user["is_active"] or not check_password_hash(user["password_hash"], password):
        raise AppError("Identifiant ou mot de passe incorrect.", 401, "INVALID_CREDENTIALS")

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["company_id"] = user["company_id"]
    session["company_name"] = user["company_name"]
    session["role"] = user["role"]
    session["full_name"] = user["full_name"]

    execute_write(
        """INSERT INTO audit_logs (company_id, entity_type, entity_id, action, actor_role)
           VALUES (?, 'auth', ?, 'LOGIN', ?)""",
        (user["company_id"], user["username"], user["role"]),
    )

    return ok({
        "user": {
            "id": user["id"],
            "username": user["username"],
            "company_id": user["company_id"],
            "company_name": user["company_name"],
            "role": user["role"],
            "full_name": user["full_name"],
        }
    })


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return ok({"logged_out": True})


@bp.route("/me", methods=["GET"])
def me():
    if not session.get("user_id"):
        return ok({"authenticated": False, "user": None})
    return ok({
        "authenticated": True,
        "user": {
            "id": session["user_id"],
            "username": session["username"],
            "company_id": session["company_id"],
            "company_name": session.get("company_name", session["company_id"]),
            "role": session["role"],
            "full_name": session.get("full_name", session["username"]),
        },
    })
