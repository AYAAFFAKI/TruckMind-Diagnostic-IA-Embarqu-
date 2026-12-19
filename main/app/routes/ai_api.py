"""TruckMind v6 — AI / RAG Assistant & Conversation History API."""
from flask import Blueprint, current_app, request
from app.db import execute_write, query_all, query_one
from app.errors import ok
from app.schemas.validators import get_company_id, require_str
from app.services.ai_service import answer_question

bp = Blueprint("ai_api", __name__, url_prefix="/api")


@bp.route("/status")
def api_status():
    cid = get_company_id()
    dtc_count = query_one("SELECT COUNT(*) AS n FROM knowledge")["n"]
    maint_count = query_one("SELECT COUNT(*) AS n FROM maintenance WHERE company_id = ?", (cid,))["n"]
    veh_count = query_one("SELECT COUNT(*) AS n FROM vehicles WHERE company_id = ?", (cid,))["n"]
    has_groq = bool(current_app.config.get("GROQ_API_KEY"))
    return ok({
        "status": "ok",
        "company_id": cid,
        "llm_configured": has_groq,
        "llm_model": current_app.config.get("LLM_MODEL"),
        "dtc_count": dtc_count,
        "maintenance_count": maint_count,
        "vehicles_count": veh_count,
    })


@bp.route("/chat", methods=["POST"])
def api_chat():
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    question = require_str(data, "message", 2000) if "message" in data else require_str(data, "question", 2000)
    conv_id = data.get("conversation_id")

    if not conv_id:
        conv_id = execute_write(
            "INSERT INTO conversations (company_id, title) VALUES (?, ?)",
            (cid, question[:80]),
        )

    execute_write(
        "INSERT INTO messages (conversation_id, role, content) VALUES (?, 'user', ?)",
        (conv_id, question),
    )

    result = answer_question(question, cid)
    result["conversation_id"] = conv_id

    if result.get("answer"):
        execute_write(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, 'assistant', ?)",
            (conv_id, result["answer"]),
        )
    else:
        execute_write(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, 'system', ?)",
            (conv_id, result.get("error", "LLM indisponible")),
        )

    return ok(result)


@bp.route("/history", methods=["GET"])
def api_history():
    cid = get_company_id()
    convs = query_all(
        """SELECT id, company_id, title, created_at, updated_at
           FROM conversations WHERE company_id = ?
           ORDER BY id DESC LIMIT 30""",
        (cid,),
    )
    for c in convs:
        c["messages"] = query_all(
            "SELECT id, role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY id ASC",
            (c["id"],),
        )
    return ok(convs, meta={"company_id": cid})


@bp.route("/history/<int:conv_id>", methods=["DELETE"])
def api_history_delete(conv_id: int):
    cid = get_company_id()
    row = query_one("SELECT id FROM conversations WHERE id = ? AND company_id = ?", (conv_id, cid))
    if not row:
        from app.errors import AppError
        raise AppError("Conversation introuvable.", 404, "CONVERSATION_NOT_FOUND")
    execute_write("DELETE FROM conversations WHERE id = ? AND company_id = ?", (conv_id, cid))
    return ok({"deleted": conv_id})
