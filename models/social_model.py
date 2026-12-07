from datetime import datetime
from models.db_helpers import delete_record, fetch_records, insert_record, update_record
from models.image_helper import resolve_room_image_url, resolve_room_thumb_url


# ==============================================================================
# Reviews & Ratings
# ==============================================================================

def get_guest_reviewed_booking_ids(guest_id):
    rows = fetch_records(
        "SELECT booking_id FROM reviews WHERE guest_id = :gid",
        {"gid": guest_id},
    )
    return {r[0] for r in rows}


def can_guest_review_booking(booking_id, guest_id):
    """
    Allow a guest to review a booking only when:
    - The booking belongs to that guest
    - Its status is Completed
    - No review exists yet for that booking
    """
    rows = fetch_records(
        "SELECT room_id, status FROM booking_requests WHERE id = :bid AND guest_id = :gid",
        {"bid": booking_id, "gid": guest_id},
    )
    if not rows:
        return False, None, "Booking not found."
    room_id, status = rows[0]
    if status != "Completed":
        return False, None, "Reviews can only be submitted after check-out is completed."
    existing = fetch_records("SELECT id FROM reviews WHERE booking_id = :bid", {"bid": booking_id})
    if existing:
        return False, None, "You have already reviewed this booking."
    return True, room_id, None


def add_review(booking_id, guest_id, rating, comment):
    """Validate and insert a guest review for a completed booking."""
    ok, room_id, err = can_guest_review_booking(booking_id, guest_id)
    if not ok:
        return False, err

    try:
        rating_int = int(rating)
    except (ValueError, TypeError):
        return False, "Rating must be between 1 and 5."
    if rating_int < 1 or rating_int > 5:
        return False, "Rating must be between 1 and 5."

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    insert_record(
        """
        INSERT INTO reviews (booking_id, room_id, guest_id, rating, comment, created_at)
        VALUES (:bid, :rid, :gid, :rating, :comment, :created_at)
        """,
        {
            "bid": booking_id,
            "rid": room_id,
            "gid": guest_id,
            "rating": rating_int,
            "comment": (comment or "").strip(),
            "created_at": now_str,
        },
    )
    return True, "Thank you for sharing your review!"


def get_room_reviews(room_id):
    """Return all reviews for a given room ordered newest first."""
    rows = fetch_records(
        """
        SELECT rv.id, rv.rating, rv.comment, rv.created_at, u.name, rv.guest_id
        FROM reviews rv
        JOIN users u ON rv.guest_id = u.id
        WHERE rv.room_id = :rid
        ORDER BY rv.id DESC
        """,
        {"rid": room_id},
    )
    return [
        {
            "id": r[0],
            "rating": int(r[1]),
            "comment": r[2] or "",
            "created_at": str(r[3]),
            "guest_name": r[4],
            "guest_id": r[5],
        }
        for r in rows
    ]


def get_room_rating_map():
    """Return {room_id: {'avg_rating': float, 'review_count': int}} across all rooms."""
    rows = fetch_records(
        "SELECT room_id, AVG(rating), COUNT(*) FROM reviews GROUP BY room_id"
    )
    return {
        r[0]: {"avg_rating": round(float(r[1] or 0.0), 1), "review_count": int(r[2] or 0)}
        for r in rows
    }


def get_recent_reviews(limit=6):
    """Return recent guest reviews for public showcase / testimonials."""
    rows = fetch_records(
        """
        SELECT rv.id, rv.rating, rv.comment, rv.created_at, u.name, r.room_number, r.room_type
        FROM reviews rv
        JOIN users u ON rv.guest_id = u.id
        JOIN rooms r ON rv.room_id = r.id
        ORDER BY rv.id DESC
        LIMIT :lim
        """,
        {"lim": int(limit)},
    )
    return [
        {
            "id": r[0],
            "rating": int(r[1]),
            "comment": r[2] or "",
            "created_at": str(r[3]),
            "guest_name": r[4],
            "room_number": r[5],
            "room_type": r[6],
        }
        for r in rows
    ]


def get_all_reviews_for_manager():
    """Return all reviews for manager moderation."""
    rows = fetch_records(
        """
        SELECT rv.id, rv.rating, rv.comment, rv.created_at, u.name, r.room_number, r.room_type
        FROM reviews rv
        JOIN users u ON rv.guest_id = u.id
        JOIN rooms r ON rv.room_id = r.id
        ORDER BY rv.id DESC
        """
    )
    return [
        {
            "id": r[0],
            "rating": int(r[1]),
            "comment": r[2] or "",
            "created_at": str(r[3]),
            "guest_name": r[4],
            "room_number": r[5],
            "room_type": r[6],
        }
        for r in rows
    ]


def delete_review(review_id):
    return delete_record("DELETE FROM reviews WHERE id = :id", {"id": review_id})


# ==============================================================================
# Wishlist / Favourites
# ==============================================================================

def get_guest_wishlist_ids(guest_id):
    rows = fetch_records("SELECT room_id FROM wishlists WHERE guest_id = :gid", {"gid": guest_id})
    return {r[0] for r in rows}


def toggle_wishlist(guest_id, room_id):
    """Toggle room in guest's wishlist. Returns True if now saved, False if removed."""
    existing = fetch_records(
        "SELECT id FROM wishlists WHERE guest_id = :gid AND room_id = :rid",
        {"gid": guest_id, "rid": room_id},
    )
    if existing:
        delete_record("DELETE FROM wishlists WHERE id = :id", {"id": existing[0][0]})
        return False
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    insert_record(
        "INSERT INTO wishlists (guest_id, room_id, created_at) VALUES (:gid, :rid, :ts)",
        {"gid": guest_id, "rid": room_id, "ts": now_str},
    )
    return True


def get_wishlist_rooms(guest_id):
    """Return full room dicts for a guest's saved wishlist rooms."""
    rows = fetch_records(
        """
        SELECT r.id, r.room_number, r.room_type, r.capacity, r.status, r.price_per_night, r.image_filename
        FROM wishlists w
        JOIN rooms r ON w.room_id = r.id
        WHERE w.guest_id = :gid
        ORDER BY w.id DESC
        """,
        {"gid": guest_id},
    )
    rating_map = get_room_rating_map()
    results = []
    for r in rows:
        rm = rating_map.get(r[0], {"avg_rating": 0.0, "review_count": 0})
        results.append(
            {
                "id": r[0],
                "room_number": r[1],
                "room_type": r[2],
                "capacity": int(r[3]),
                "status": r[4],
                "availability": "Available" if r[4] == "Available" else "Unavailable",
                "price_per_night": float(r[5]),
                "image_url": resolve_room_image_url(r[6], r[2]),
                "thumb_url": resolve_room_thumb_url(r[6], r[2]),
                "avg_rating": rm["avg_rating"],
                "review_count": rm["review_count"],
                "is_wishlisted": True,
            }
        )
    return results


# ==============================================================================
# In-App Notifications
# ==============================================================================

def create_notification(user_id, title, message, link=None):
    """Create an unread in-app notification for a user."""
    if not user_id:
        return None
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return insert_record(
        """
        INSERT INTO notifications (user_id, title, message, link, is_read, created_at)
        VALUES (:uid, :title, :msg, :link, 0, :ts)
        """,
        {"uid": user_id, "title": title[:150], "msg": message, "link": link, "ts": now_str},
    )


def get_user_notifications(user_id, limit=50):
    rows = fetch_records(
        """
        SELECT id, title, message, link, is_read, created_at
        FROM notifications
        WHERE user_id = :uid
        ORDER BY id DESC
        LIMIT :lim
        """,
        {"uid": user_id, "lim": int(limit)},
    )
    return [
        {
            "id": r[0],
            "title": r[1],
            "message": r[2],
            "link": r[3] or "",
            "is_read": bool(r[4]),
            "created_at": str(r[5]),
        }
        for r in rows
    ]


def get_unread_notification_count(user_id):
    if not user_id:
        return 0
    rows = fetch_records(
        "SELECT COUNT(*) FROM notifications WHERE user_id = :uid AND is_read = 0",
        {"uid": user_id},
    )
    return int(rows[0][0]) if rows else 0


def mark_notification_read(notification_id, user_id):
    return update_record(
        "UPDATE notifications SET is_read = 1 WHERE id = :nid AND user_id = :uid",
        {"nid": notification_id, "uid": user_id},
    )


def mark_all_notifications_read(user_id):
    return update_record(
        "UPDATE notifications SET is_read = 1 WHERE user_id = :uid AND is_read = 0",
        {"uid": user_id},
    )
