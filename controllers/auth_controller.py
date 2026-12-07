import time
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, current_app
from models.user_model import get_user_by_email, create_user, authenticate_user
from models.audit_model import log_audit
from controllers.captcha import (
    should_enforce_captcha,
    validate_captcha_submission,
    issue_math_captcha,
    get_lockout_remaining_seconds,
    is_login_rate_limited,
    record_failed_login,
    clear_failed_logins,
)

auth_bp = Blueprint("auth", __name__)


def _auth_challenge_context(challenge_mode):
    ctx = {"challenge_mode": challenge_mode, "math_question": None}
    if challenge_mode == "math":
        ctx["math_question"] = issue_math_captcha()
    return ctx


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    challenge_mode = request.values.get("challenge", "image")
    if challenge_mode not in ("image", "math"):
        challenge_mode = "image"

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()
        phone_number = request.form.get("phone_number", "").strip()
        captcha_input = request.form.get("captcha", "")

        # Captcha check BEFORE account validation
        if should_enforce_captcha():
            valid_captcha, captcha_err = validate_captcha_submission(captcha_input)
            if not valid_captcha:
                flash(captcha_err, "error")
                return render_template(
                    "register.html",
                    name=name,
                    email=email,
                    phone_number=phone_number,
                    **_auth_challenge_context(challenge_mode),
                )

        # Validation 1: Empty or missing fields
        if not name or not email or not password or not phone_number:
            flash("All fields are required.", "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                phone_number=phone_number,
                **_auth_challenge_context(challenge_mode),
            )

        # Validation 2: Email without @
        if "@" not in email:
            flash("Please enter a valid email address.", "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                phone_number=phone_number,
                **_auth_challenge_context(challenge_mode),
            )

        # Validation 3: Duplicate email
        existing_user = get_user_by_email(email)
        if existing_user:
            flash("Email already registered.", "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                phone_number=phone_number,
                **_auth_challenge_context(challenge_mode),
            )

        # Success
        new_uid = create_user(name, email, password, phone_number, role="Guest")
        log_audit("register", entity="user", entity_id=new_uid, details=f"Registered guest {email}", user_id=new_uid)
        flash("Registration successful. Please <strong>login</strong> to continue.", "success")
        return render_template("register.html", **_auth_challenge_context(challenge_mode))

    return render_template("register.html", **_auth_challenge_context(challenge_mode))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    challenge_mode = request.values.get("challenge", "image")
    if challenge_mode not in ("image", "math"):
        challenge_mode = "image"

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()
        captcha_input = request.form.get("captcha", "")

        # Brute-force protection: after 5 failed logins within 10 minutes
        remaining = get_lockout_remaining_seconds()
        if remaining > 0:
            session.pop("captcha_data", None)
            session.modified = True
            delay = float(current_app.config.get("BRUTE_FORCE_DELAY", 0.5))
            if delay > 0:
                time.sleep(delay)
            log_audit("login_locked", entity="user", details=f"Rate-limited login attempt for {email or 'unknown'}")
            flash(
                f"Too many failed login attempts. Please wait {remaining} seconds and solve a fresh captcha.",
                "error",
            )
            return (
                render_template(
                    "login.html",
                    email=email,
                    lockout_seconds=remaining,
                    **_auth_challenge_context(challenge_mode),
                ),
                429,
            )

        # Validation 0: Check captcha BEFORE verifying credentials
        if should_enforce_captcha():
            valid_captcha, captcha_err = validate_captcha_submission(captcha_input)
            if not valid_captcha:
                flash(captcha_err, "error")
                return render_template(
                    "login.html",
                    email=email,
                    **_auth_challenge_context(challenge_mode),
                )

        # Validation 1: Empty email or password
        if not email or not password:
            flash("Email and password are required.", "error")
            return render_template(
                "login.html",
                email=email,
                **_auth_challenge_context(challenge_mode),
            )

        # Validation 2: Authenticate user
        user = authenticate_user(email, password)
        if not user:
            record_failed_login()
            if is_login_rate_limited():
                session.pop("captcha_data", None)
                session.modified = True
            log_audit("login_failed", entity="user", details=f"Failed login for {email}")
            flash("Invalid email or password.", "error")
            return render_template(
                "login.html",
                email=email,
                lockout_seconds=get_lockout_remaining_seconds(),
                **_auth_challenge_context(challenge_mode),
            )

        if not user.get("is_active", True):
            log_audit("login_blocked_inactive", entity="user", entity_id=user["id"], details=f"Inactive account login attempt {email}")
            flash("Your account has been deactivated. Please contact the hotel manager.", "error")
            return render_template(
                "login.html",
                email=email,
                **_auth_challenge_context(challenge_mode),
            ), 403

        # Success: clear failed login history & set session
        clear_failed_logins()
        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        session["role"] = user["role"]
        log_audit("login_success", entity="user", entity_id=user["id"], details=f"Signed in as {user['role']}", user_id=user["id"])

        if user["role"] == "Hotel Manager":
            return redirect(url_for("dashboard.manager_dashboard"))
        elif user["role"] == "Guest":
            return redirect(url_for("dashboard.guest_dashboard"))
        else:
            return redirect(url_for("auth.login"))

    return render_template(
        "login.html",
        lockout_seconds=get_lockout_remaining_seconds(),
        **_auth_challenge_context(challenge_mode),
    )


@auth_bp.route("/logout", methods=["GET"])
def logout():
    uid = session.get("user_id")
    if uid:
        log_audit("logout", entity="user", entity_id=uid, details="User signed out", user_id=uid)
    session.clear()
    session.modified = True
    return redirect(url_for("auth.login"))
