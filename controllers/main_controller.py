import os
from flask import Blueprint, current_app, redirect, render_template, url_for
from models.room_model import get_room_records
from models.social_model import get_recent_reviews

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    # GET / redirects to /login using redirect(url_for("auth.login"))
    return redirect(url_for("auth.login"))


@main_bp.route("/about")
def about():
    """Public hotel overview page featuring amenities and guest testimonials."""
    featured_rooms = get_room_records(availability_filter="available")[:4]
    testimonials = get_recent_reviews(limit=4)
    return render_template(
        "about.html",
        featured_rooms=featured_rooms,
        testimonials=testimonials,
    )


@main_bp.route("/rooms-preview")
def rooms_preview():
    """Public showcase of available rooms linked from login/register."""
    rooms = get_room_records(availability_filter="available")
    return render_template("rooms_preview.html", rooms=rooms)


@main_bp.route("/photo-credits")
def photo_credits():
    """Render local photo attribution & license credits from static/img/CREDITS.md."""
    credits_path = os.path.join(current_app.root_path, "static", "img", "CREDITS.md")
    rows = []
    if os.path.isfile(credits_path):
        with open(credits_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("| `"):
                    parts = [p.strip() for p in line.strip("|").split("|")]
                    if len(parts) == 3:
                        rows.append({
                            "file": parts[0].strip("`"),
                            "title": parts[1],
                            "credit": parts[2],
                        })
    return render_template("photo_credits.html", credit_rows=rows)
