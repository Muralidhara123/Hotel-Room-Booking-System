from datetime import date
from models.db_helpers import fetch_records, insert_record, update_record
from models.social_model import create_notification


def get_manager_dashboard_stats():
    """Returns summary statistics for the manager dashboard."""
    r_total = fetch_records("SELECT COUNT(*) FROM rooms")
    total_rooms = r_total[0][0] if r_total else 0

    r_avail = fetch_records("SELECT COUNT(*) FROM rooms WHERE status = 'Available'")
    available_rooms = r_avail[0][0] if r_avail else 0

    r_pend = fetch_records("SELECT COUNT(*) FROM booking_requests WHERE status = 'Pending'")
    pending_bookings = r_pend[0][0] if r_pend else 0

    r_conf = fetch_records("SELECT COUNT(*) FROM booking_requests WHERE status IN ('Confirmed', 'Approved')")
    active_bookings = r_conf[0][0] if r_conf else 0

    return {
        "total_rooms": total_rooms,
        "available_rooms": available_rooms,
        "pending_bookings": pending_bookings,
        "active_bookings": active_bookings,
    }


def get_recent_booking_requests(limit=5):
    """Returns recent booking requests joined with guest and room info."""
    query = """
        SELECT br.id, u.name, r.room_number, br.booking_date, br.status, br.payment_status
        FROM booking_requests br
        JOIN users u ON br.guest_id = u.id
        JOIN rooms r ON br.room_id = r.id
        ORDER BY br.booking_date DESC, br.id DESC
        LIMIT :limit
    """
    rows = fetch_records(query, {"limit": limit})
    results = []
    for row in rows:
        b_id = row[0]
        raw_status = row[4]
        status_label = "Confirmed" if raw_status == "Approved" else raw_status
        status_class = raw_status.lower().replace(" ", "-")
        b_date = row[3]
        date_str = b_date.strftime("%Y-%m-%d") if hasattr(b_date, "strftime") else str(b_date)
        results.append(
            {
                "id": b_id,
                "booking_id": f"BKG-{b_id:03d}",
                "guest_name": row[1],
                "room_number": row[2],
                "booking_date": date_str,
                "status": raw_status,
                "status_label": status_label,
                "status_class": status_class,
                "payment_status": row[5] or "Unpaid",
            }
        )
    return results


def get_all_booking_requests():
    """Returns all booking requests joined with guest and room info."""
    query = """
        SELECT br.id, u.name, r.room_number, br.booking_date, br.status, br.payment_status, br.rejection_reason
        FROM booking_requests br
        JOIN users u ON br.guest_id = u.id
        JOIN rooms r ON br.room_id = r.id
        ORDER BY br.booking_date DESC, br.id DESC
    """
    rows = fetch_records(query)
    results = []
    for row in rows:
        b_id = row[0]
        raw_status = row[4]
        status_label = "Confirmed" if raw_status == "Approved" else raw_status
        status_class = raw_status.lower().replace(" ", "-")
        b_date = row[3]
        date_str = b_date.strftime("%Y-%m-%d") if hasattr(b_date, "strftime") else str(b_date)
        results.append(
            {
                "id": b_id,
                "booking_id": f"BKG-{b_id:03d}",
                "guest_name": row[1],
                "room_number": row[2],
                "booking_date": date_str,
                "status": raw_status,
                "status_label": status_label,
                "status_class": status_class,
                "payment_status": row[5] or "Unpaid",
                "rejection_reason": row[6] or "",
            }
        )
    return results


def get_booking_request_by_id(booking_id):
    """Fetch a single booking request by id."""
    rows = fetch_records(
        """
        SELECT br.id, br.guest_id, br.room_id, br.booking_date, br.status, r.room_number
        FROM booking_requests br
        JOIN rooms r ON br.room_id = r.id
        WHERE br.id = :id
        """,
        {"id": booking_id},
    )
    if not rows:
        return None
    r = rows[0]
    return {
        "id": r[0],
        "guest_id": r[1],
        "room_id": r[2],
        "booking_date": r[3],
        "status": r[4],
        "room_number": r[5],
    }


def can_confirm_or_reject_booking(status):
    return status in ["Pending", "Under Review"]


def confirm_booking_request(booking_id):
    """
    Changes status from Pending / Under Review to Confirmed and notifies the guest.
    Returns (True, "confirmed") or (False, reason).
    """
    booking = get_booking_request_by_id(booking_id)
    if not booking:
        return False, "not_found"
    if booking["status"] == "Completed":
        return False, "completed"
    if not can_confirm_or_reject_booking(booking["status"]):
        return False, "locked"
    try:
        update_record(
            "UPDATE booking_requests SET status = 'Confirmed' WHERE id = :id",
            {"id": booking_id},
        )
        create_notification(
            booking["guest_id"],
            f"Booking Confirmed - Room {booking['room_number']}",
            f"Your booking BKG-{booking_id:03d} for Room {booking['room_number']} has been confirmed.",
            link="/guest/bookings",
        )
        return True, "confirmed"
    except Exception:
        return False, "error"


def reject_booking_request(booking_id, reason=None):
    """
    Changes status from Pending / Under Review to Rejected (with optional reason) and notifies the guest.
    Returns (True, "rejected") or (False, reason).
    """
    booking = get_booking_request_by_id(booking_id)
    if not booking:
        return False, "not_found"
    if booking["status"] == "Completed":
        return False, "completed"
    if not can_confirm_or_reject_booking(booking["status"]):
        return False, "locked"
    cleaned_reason = (reason or "").strip() or None
    try:
        update_record(
            "UPDATE booking_requests SET status = 'Rejected', rejection_reason = :reason WHERE id = :id",
            {"id": booking_id, "reason": cleaned_reason},
        )
        msg = f"Your booking BKG-{booking_id:03d} for Room {booking['room_number']} was rejected."
        if cleaned_reason:
            msg += f" Reason: {cleaned_reason}"
        create_notification(
            booking["guest_id"],
            f"Booking Rejected - Room {booking['room_number']}",
            msg,
            link="/guest/history",
        )
        return True, "rejected"
    except Exception:
        return False, "error"


def bulk_process_bookings(booking_ids, action, reason=None):
    """Bulk confirm or reject pending booking IDs."""
    processed = 0
    for bid in booking_ids or []:
        try:
            bid_int = int(bid)
        except (ValueError, TypeError):
            continue
        if action == "confirm":
            ok, _ = confirm_booking_request(bid_int)
        elif action == "reject":
            ok, _ = reject_booking_request(bid_int, reason=reason)
        else:
            ok = False
        if ok:
            processed += 1
    return processed


def get_confirmed_booking_requests():
    """Returns confirmed or approved booking requests for checkout processing."""
    query = """
        SELECT br.id, u.name, r.room_number, br.booking_date, br.status, br.payment_status
        FROM booking_requests br
        JOIN users u ON br.guest_id = u.id
        JOIN rooms r ON br.room_id = r.id
        WHERE br.status IN ('Confirmed', 'Approved')
        ORDER BY br.booking_date DESC, br.id DESC
    """
    rows = fetch_records(query)
    results = []
    for row in rows:
        b_id = row[0]
        raw_status = row[4]
        b_date = row[3]
        date_str = b_date.strftime("%Y-%m-%d") if hasattr(b_date, "strftime") else str(b_date)
        results.append(
            {
                "id": b_id,
                "booking_id": f"BKG-{b_id:03d}",
                "guest_name": row[1],
                "room_number": row[2],
                "booking_date": date_str,
                "status": raw_status,
                "status_label": raw_status,
                "status_class": raw_status.lower().replace(" ", "-"),
                "payment_status": row[5] or "Unpaid",
            }
        )
    return results


def process_booking_checkout(booking_id):
    """
    Process check-out for a confirmed booking, insert into booking_history, and notify guest.
    """
    booking = get_booking_request_by_id(booking_id)
    if not booking:
        return False, "not_found"
    if booking["status"] == "Completed":
        return False, "completed"
    if booking["status"] not in ["Confirmed", "Approved"]:
        return False, "locked"

    today_str = date.today().strftime("%Y-%m-%d")
    b_date = booking["booking_date"]
    check_in_str = b_date.strftime("%Y-%m-%d") if hasattr(b_date, "strftime") else str(b_date)

    try:
        update_record(
            "UPDATE booking_requests SET status = 'Completed' WHERE id = :id",
            {"id": booking_id},
        )
        insert_record(
            """
            INSERT INTO booking_history (guest_id, room_id, check_in_date, check_out_date, status)
            VALUES (:guest_id, :room_id, :check_in, :check_out, 'Completed')
            """,
            {
                "guest_id": booking["guest_id"],
                "room_id": booking["room_id"],
                "check_in": check_in_str,
                "check_out": today_str,
            },
        )
        create_notification(
            booking["guest_id"],
            f"Checked Out - Room {booking['room_number']}",
            f"Thank you for staying in Room {booking['room_number']}. You can now download your invoice or leave a review.",
            link="/guest/history",
        )
        return True, "completed"
    except Exception:
        return False, "error"
