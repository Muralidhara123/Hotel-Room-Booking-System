import hmac
from werkzeug.security import check_password_hash, generate_password_hash
from models.db_helpers import fetch_records, insert_record, update_record


def _is_werkzeug_hash(stored_pw):
    return isinstance(stored_pw, str) and (
        stored_pw.startswith("scrypt:") or stored_pw.startswith("pbkdf2:")
    )


def _row_to_user(row):
    return {
        "id": row[0],
        "name": row[1],
        "email": row[2],
        "password": row[3],
        "role": row[4],
        "phone_number": row[5],
        "avatar_filename": row[6] if len(row) > 6 else None,
        "is_active": bool(row[7]) if len(row) > 7 and row[7] is not None else True,
    }


def get_user_by_email(email):
    """Fetch user by email. Returns user dict or None."""
    rows = fetch_records(
        "SELECT id, name, email, password, role, phone_number, avatar_filename, is_active FROM users WHERE email = :email",
        {"email": email},
    )
    if not rows:
        return None
    return _row_to_user(rows[0])


def get_user_by_id(user_id):
    """Fetch user by id. Returns user dict or None."""
    rows = fetch_records(
        "SELECT id, name, email, password, role, phone_number, avatar_filename, is_active FROM users WHERE id = :id",
        {"id": user_id},
    )
    if not rows:
        return None
    return _row_to_user(rows[0])


def create_user(name, email, password, phone_number, role="Guest"):
    """Insert a new user with a Werkzeug password hash."""
    pw_hash = generate_password_hash(password)
    query = """
        INSERT INTO users (name, email, password, role, phone_number, is_active)
        VALUES (:name, :email, :password, :role, :phone_number, 1)
    """
    return insert_record(
        query,
        {
            "name": name,
            "email": email,
            "password": pw_hash,
            "role": role,
            "phone_number": phone_number,
        },
    )


def authenticate_user(email, password):
    """
    Authenticate a user by email and password.
    Supports both Werkzeug hashes and legacy plaintext passwords (silently upgrading them).
    Returns user dict or None.
    """
    user = get_user_by_email(email)
    if not user:
        return None

    stored = user["password"] or ""
    if _is_werkzeug_hash(stored):
        if check_password_hash(stored, password):
            return user
        return None

    if hmac.compare_digest(stored, password):
        try:
            new_hash = generate_password_hash(password)
            update_record(
                "UPDATE users SET password = :pw WHERE id = :uid",
                {"pw": new_hash, "uid": user["id"]},
            )
            user["password"] = new_hash
        except Exception:
            pass
        return user
    return None


def update_user_profile(user_id, name, phone_number):
    return update_record(
        "UPDATE users SET name = :name, phone_number = :phone WHERE id = :uid",
        {"name": name.strip(), "phone": (phone_number or "").strip(), "uid": user_id},
    )


def update_user_avatar(user_id, avatar_filename):
    return update_record(
        "UPDATE users SET avatar_filename = :av WHERE id = :uid",
        {"av": avatar_filename, "uid": user_id},
    )


def change_user_password(user_id, current_password, new_password):
    """Verify current password and update with a fresh Werkzeug hash."""
    user = get_user_by_id(user_id)
    if not user:
        return False, "User not found."
    stored = user["password"] or ""
    valid = (
        check_password_hash(stored, current_password)
        if _is_werkzeug_hash(stored)
        else hmac.compare_digest(stored, current_password)
    )
    if not valid:
        return False, "Current password is incorrect."
    if not new_password or len(new_password) < 6:
        return False, "New password must be at least 6 characters."
    update_record(
        "UPDATE users SET password = :pw WHERE id = :uid",
        {"pw": generate_password_hash(new_password), "uid": user_id},
    )
    return True, "Password updated successfully."


def get_all_guests(search=""):
    """Return all Guest users with booking counts for manager view."""
    sql = """
        SELECT u.id, u.name, u.email, u.phone_number, u.is_active,
               (SELECT COUNT(*) FROM booking_requests br WHERE br.guest_id = u.id) AS total_bookings
        FROM users u
        WHERE u.role = 'Guest'
    """
    params = {}
    if search and search.strip():
        sql += " AND (LOWER(u.name) LIKE :q OR LOWER(u.email) LIKE :q OR LOWER(COALESCE(u.phone_number, '')) LIKE :q)"
        params["q"] = f"%{search.strip().lower()}%"
    sql += " ORDER BY u.id DESC"
    rows = fetch_records(sql, params)
    return [
        {
            "id": r[0],
            "name": r[1],
            "email": r[2],
            "phone_number": r[3] or "—",
            "is_active": bool(r[4]) if r[4] is not None else True,
            "total_bookings": int(r[5] or 0),
        }
        for r in rows
    ]


def toggle_user_active(user_id):
    """Flip is_active for a Guest account."""
    user = get_user_by_id(user_id)
    if not user or user["role"] != "Guest":
        return None
    next_state = 0 if user["is_active"] else 1
    update_record("UPDATE users SET is_active = :st WHERE id = :uid", {"st": next_state, "uid": user_id})
    return bool(next_state)
