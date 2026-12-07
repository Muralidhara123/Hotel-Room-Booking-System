from functools import wraps
from flask import session, redirect, url_for

def manager_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login"))
        if session.get("role") != "Hotel Manager":
            return redirect(url_for("dashboard.guest_dashboard"))
        return f(*args, **kwargs)
    return decorated_function

def guest_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login"))
        if session.get("role") != "Guest":
            return redirect(url_for("dashboard.manager_dashboard"))
        return f(*args, **kwargs)
    return decorated_function
