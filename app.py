import logging
import os
import secrets
import urllib.parse
from flask import Flask, flash, render_template, request
from dotenv import load_dotenv

load_dotenv()

from models.db_helpers import db
from controllers.main_controller import main_bp
from controllers.db_controller import db_bp
from controllers.auth_controller import auth_bp
from controllers.dashboard_controller import dashboard_bp
from controllers.manager_controller import manager_bp
from controllers.guest_controller import guest_bp
from controllers.captcha import captcha_bp, is_captcha_ui_enabled
from controllers.security_helpers import csrf_input, generate_csrf_token, validate_csrf_request

app = Flask(__name__)

# Application Configuration (read secrets from .env without hardcoded prod defaults)
_secret_key = os.getenv("SECRET_KEY", "").strip()
if not _secret_key or _secret_key.startswith("change-me"):
    logging.warning(
        "SECRET_KEY is missing or using an example placeholder in .env; generating an ephemeral runtime key."
    )
    _secret_key = secrets.token_hex(32)

app.config["SECRET_KEY"] = _secret_key
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_UPLOAD_BYTES", 2 * 1024 * 1024))
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"

# Build SQLAlchemy connection URL (SQLite or MySQL)
db_engine = os.getenv("DB_ENGINE", "mysql").strip().lower()

if db_engine == "sqlite":
    sqlite_rel_path = os.getenv("SQLITE_DB_PATH", "database/hotel_booking.db")
    base_dir = os.path.dirname(os.path.abspath(__file__))
    sqlite_abs_path = (
        sqlite_rel_path
        if os.path.isabs(sqlite_rel_path)
        else os.path.join(base_dir, sqlite_rel_path)
    )
    os.makedirs(os.path.dirname(sqlite_abs_path), exist_ok=True)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{sqlite_abs_path.replace(os.sep, '/')}"
else:
    db_user = os.getenv("DB_USER", "root")
    db_password = os.getenv("DB_PASSWORD")
    db_host = os.getenv("DB_HOST", "127.0.0.1")
    db_port = os.getenv("DB_PORT", "3306")
    db_name = os.getenv("DB_NAME", "hotel_booking")

    if db_password is None or db_password.startswith("change-me"):
        logging.warning("DB_PASSWORD is missing or placeholder in .env for MySQL mode.")
        db_password = db_password or ""

    encoded_user = urllib.parse.quote_plus(db_user)
    encoded_password = urllib.parse.quote_plus(db_password)

    app.config["SQLALCHEMY_DATABASE_URI"] = (
        f"mysql+pymysql://{encoded_user}:{encoded_password}@{db_host}:{db_port}/{db_name}"
    )

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Initialize database extension
db.init_app(app)

# Jinja helpers for CSRF and global UI state
app.jinja_env.globals["csrf_token"] = generate_csrf_token
app.jinja_env.globals["csrf_input"] = csrf_input


@app.context_processor
def inject_global_template_vars():
    from flask import session
    from models.billing_model import format_inr
    from models.social_model import get_unread_notification_count
    from models.user_model import get_user_by_id
    from models.image_helper import resolve_avatar_url

    uid = session.get("user_id")
    unread_count = 0
    avatar_url = None
    if uid:
        try:
            unread_count = get_unread_notification_count(uid)
            u = get_user_by_id(uid)
            if u and u.get("avatar_filename"):
                avatar_url = resolve_avatar_url(u["avatar_filename"])
        except Exception:
            pass

    return {
        "captcha_enabled": is_captcha_ui_enabled(),
        "unread_notifications_count": unread_count,
        "current_user_avatar": avatar_url,
        "format_inr": format_inr,
    }


@app.before_request
def enforce_csrf():
    validate_csrf_request()


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'",
    )
    return response


# Register blueprints
app.register_blueprint(main_bp)
app.register_blueprint(db_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(manager_bp)
app.register_blueprint(guest_bp)
app.register_blueprint(captcha_bp)


@app.errorhandler(413)
def handle_file_too_large(error):
    """Return a friendly message when an uploaded file exceeds MAX_CONTENT_LENGTH."""
    from models.room_model import ROOM_TYPES, ROOM_STATUS_OPTIONS

    friendly_msg = "Uploaded file is too large. Maximum allowed image size is 2 MB."
    flash(friendly_msg, "error")

    if request.path.startswith("/manager/rooms/add"):
        return (
            render_template(
                "manager_add_room.html",
                room_types=ROOM_TYPES,
                status_options=ROOM_STATUS_OPTIONS,
                room_type="Standard",
                status="Active",
                price_per_night="2000.00",
            ),
            413,
        )

    if request.path.startswith("/manager/rooms/") and request.path.endswith("/edit"):
        return (
            render_template(
                "manager_add_room.html",
                room_types=ROOM_TYPES,
                status_options=ROOM_STATUS_OPTIONS,
                room_type="Standard",
                status="Active",
                price_per_night="2000.00",
            ),
            413,
        )

    return friendly_msg, 413


@app.errorhandler(403)
def handle_forbidden(error):
    return render_template("errors/403.html", message=getattr(error, "description", "")), 403


@app.errorhandler(404)
def handle_not_found(error):
    return render_template("errors/404.html"), 404


@app.errorhandler(500)
def handle_server_error(error):
    return render_template("errors/500.html"), 500


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5001))
    debug = os.getenv("FLASK_DEBUG", "False").lower() in ["1", "true", "yes"]
    app.run(host="127.0.0.1", port=port, debug=debug)
