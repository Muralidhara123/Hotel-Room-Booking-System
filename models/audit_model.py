from datetime import datetime
from flask import has_request_context, request, session
from models.db_helpers import fetch_records, insert_record


def _client_ip():
    if not has_request_context():
        return "cli"
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return (request.remote_addr or "unknown")[:45]


def log_audit(action, entity=None, entity_id=None, details=None, user_id=None):
    """
    Record a security or domain audit event. Never raises to avoid blocking primary flows.
    """
    try:
        uid = user_id
        if uid is None and has_request_context():
            uid = session.get("user_id")
        ip = _client_ip()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        insert_record(
            """
            INSERT INTO audit_logs (user_id, action, entity, entity_id, details, ip, created_at)
            VALUES (:uid, :action, :entity, :eid, :details, :ip, :created_at)
            """,
            {
                "uid": uid,
                "action": str(action)[:80],
                "entity": str(entity)[:60] if entity else None,
                "eid": int(entity_id) if entity_id is not None else None,
                "details": str(details)[:500] if details else None,
                "ip": ip,
                "created_at": now_str,
            },
        )
    except Exception:
        pass


def get_audit_logs(action_filter="all", entity_filter="all", search="", limit=150):
    """Fetch filtered audit logs joined with optional user name/email."""
    sql = """
        SELECT a.id, a.user_id, u.name, u.email, a.action, a.entity, a.entity_id, a.details, a.ip, a.created_at
        FROM audit_logs a
        LEFT JOIN users u ON a.user_id = u.id
        WHERE 1=1
    """
    params = {}
    if action_filter and action_filter != "all":
        sql += " AND a.action = :act"
        params["act"] = action_filter
    if entity_filter and entity_filter != "all":
        sql += " AND a.entity = :ent"
        params["ent"] = entity_filter
    if search and search.strip():
        sql += " AND (LOWER(COALESCE(u.email, '')) LIKE :q OR LOWER(COALESCE(a.details, '')) LIKE :q OR LOWER(a.action) LIKE :q OR a.ip LIKE :q)"
        params["q"] = f"%{search.strip().lower()}%"

    sql += " ORDER BY a.id DESC LIMIT :lim"
    params["lim"] = int(limit)

    rows = fetch_records(sql, params)
    return [
        {
            "id": r[0],
            "user_id": r[1],
            "user_name": r[2] or "Anonymous",
            "user_email": r[3] or "—",
            "action": r[4],
            "entity": r[5] or "—",
            "entity_id": r[6],
            "details": r[7] or "",
            "ip": r[8] or "—",
            "created_at": str(r[9]),
        }
        for r in rows
    ]


def get_audit_filter_options():
    """Return distinct action and entity names for filter dropdowns."""
    try:
        actions = [r[0] for r in fetch_records("SELECT DISTINCT action FROM audit_logs ORDER BY action ASC") if r[0]]
        entities = [r[0] for r in fetch_records("SELECT DISTINCT entity FROM audit_logs WHERE entity IS NOT NULL ORDER BY entity ASC") if r[0]]
        return actions, entities
    except Exception:
        return [], []
