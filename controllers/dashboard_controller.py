from flask import Blueprint, render_template, session
from controllers.auth_helpers import manager_required, guest_required
from models.manager_model import get_manager_dashboard_stats, get_recent_booking_requests
from models.guest_model import get_guest_dashboard_stats, get_current_booking_status
from models.analytics_model import get_manager_analytics

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/manager/dashboard")
@manager_required
def manager_dashboard():
    stats = get_manager_dashboard_stats()
    recent_bookings = get_recent_booking_requests(limit=5)
    analytics = get_manager_analytics()
    return render_template(
        "manager_dashboard.html",
        stats=stats,
        recent_bookings=recent_bookings,
        analytics=analytics,
    )


@dashboard_bp.route("/guest/dashboard")
@guest_required
def guest_dashboard():
    user_id = session.get("user_id")
    user_name = session.get("user_name", "Guest")
    stats = get_guest_dashboard_stats(user_id)
    current_bookings = get_current_booking_status(user_id)
    return render_template(
        "guest_dashboard.html",
        stats=stats,
        current_bookings=current_bookings,
        user_name=user_name,
    )
