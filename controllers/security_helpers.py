import hmac
import secrets
from flask import abort, current_app, request, session
from markupsafe import Markup


def should_enforce_csrf():
    """Enforce CSRF on state-changing requests except during tests unless FORCE_CSRF is True."""
    if current_app.config.get("FORCE_CSRF"):
        return True
    if current_app.config.get("TESTING"):
        return False
    return True


def generate_csrf_token():
    """Return the session's CSRF token, creating one if absent."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
        session.modified = True
    return token


def csrf_input():
    """Render a hidden CSRF form input for Jinja templates."""
    token = generate_csrf_token()
    return Markup(f'<input type="hidden" name="csrf_token" value="{token}">')


def validate_csrf_request():
    """Validate CSRF token on POST/PUT/PATCH/DELETE requests."""
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    if not should_enforce_csrf():
        return

    expected = session.get("_csrf_token", "")
    provided = (
        request.form.get("csrf_token")
        or request.headers.get("X-CSRFToken")
        or ""
    )
    if not expected or not provided or not hmac.compare_digest(str(expected), str(provided)):
        abort(403, description="Invalid or missing CSRF token.")
