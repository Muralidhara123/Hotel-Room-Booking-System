import json
from datetime import date, datetime, timedelta
from models.db_helpers import fetch_records, insert_record, update_record
from models.room_model import get_room_records, get_room_by_id
from models.social_model import get_guest_wishlist_ids
from models.billing_model import (
    ADDON_CATALOG,
    _parse_date,
    calculate_stay_nights,
    calculate_stay_cost,
    compute_addons_total,
    compute_effective_multiplier,
    get_default_price_for_room_type,
)


def get_guest_dashboard_stats(guest_id):
    """Returns summary statistics for the guest dashboard."""
    try:
        r_total = fetch_records(
            "SELECT COUNT(*) FROM booking_requests WHERE guest_id = :gid",
            {"gid": guest_id},
        )
        total_requests = r_total[0][0] if r_total else 0

        r_conf = fetch_records(
            "SELECT COUNT(*) FROM booking_requests WHERE guest_id = :gid AND status IN ('Confirmed', 'Approved')",
            {"gid": guest_id},
        )
        confirmed_bookings = r_conf[0][0] if r_conf else 0

        r_comp = fetch_records(
            "SELECT COUNT(*) FROM booking_requests WHERE guest_id = :gid AND status = 'Completed'",
            {"gid": guest_id},
        )
        completed_bookings = r_comp[0][0] if r_comp else 0

        r_act = fetch_records(
            """
            SELECT COUNT(*) FROM booking_requests
            WHERE guest_id = :gid AND status IN ('Pending', 'Confirmed', 'Approved', 'Under Review')
            """,
            {"gid": guest_id},
        )
        active_bookings = r_act[0][0] if r_act else 0

        return {
            "total_requests": total_requests,
            "confirmed_bookings": confirmed_bookings,
            "completed_bookings": completed_bookings,
            "active_bookings": active_bookings,
        }
    except Exception:
        return {
            "total_requests": 0,
            "confirmed_bookings": 0,
            "completed_bookings": 0,
            "active_bookings": 0,
        }


def get_current_booking_status(guest_id):
    """Returns booking rows for the guest dashboard table."""
    try:
        query = """
            SELECT r.room_number, br.booking_date, br.status, br.payment_status
            FROM booking_requests br
            JOIN rooms r ON br.room_id = r.id
            WHERE br.guest_id = :gid
            ORDER BY br.booking_date DESC, br.id DESC
        """
        rows = fetch_records(query, {"gid": guest_id})
        results = []
        for r in rows:
            st = r[2]
            label = "Confirmed" if st == "Approved" else st
            cls = st.lower().replace(" ", "-")
            b_date = r[1]
            date_str = b_date.strftime("%Y-%m-%d") if hasattr(b_date, "strftime") else str(b_date)
            results.append(
                {
                    "room_number": r[0],
                    "booking_date": date_str,
                    "status": st,
                    "status_label": label,
                    "status_class": cls,
                    "payment_status": r[3] or "Unpaid",
                }
            )
        return results
    except Exception:
        return []


def get_guest_requested_room_ids(guest_id):
    """Returns a set of room_id values where this guest already has an active booking."""
    try:
        rows = fetch_records(
            """
            SELECT room_id FROM booking_requests
            WHERE guest_id = :gid AND status IN ('Pending', 'Confirmed', 'Approved', 'Under Review')
            """,
            {"gid": guest_id},
        )
        return {r[0] for r in rows}
    except Exception:
        return set()


def get_browse_room_records(
    guest_id,
    room_number_search="",
    room_type_search="",
    type_filter="all",
    availability_filter="all",
    min_capacity=None,
    max_price=None,
    amenity="",
    check_in=None,
    check_out=None,
    sort_by="default",
    text_query="",
):
    """Return filtered/sorted rooms annotated with guest booking & wishlist state."""
    rooms = get_room_records(
        room_number_search=room_number_search,
        room_type_search=room_type_search,
        type_filter=type_filter,
        availability_filter=availability_filter,
        min_capacity=min_capacity,
        max_price=max_price,
        amenity=amenity,
        check_in=check_in,
        check_out=check_out,
        sort_by=sort_by,
        text_query=text_query,
    )
    booked_room_ids = get_guest_requested_room_ids(guest_id)
    wishlist_ids = get_guest_wishlist_ids(guest_id)

    for r in rooms:
        is_avail = r["status"] == "Available"
        is_bked = r["id"] in booked_room_ids
        can_b = is_avail and not is_bked
        r["is_available"] = is_avail
        r["is_booked"] = is_bked
        r["can_book"] = can_b
        r["can_reserve"] = can_b
        r["is_wishlisted"] = r["id"] in wishlist_ids
    return rooms


def get_rooms_for_booking_select(guest_id):
    """Returns available rooms the guest has not already booked, for the booking form dropdown."""
    booked_ids = get_guest_requested_room_ids(guest_id)
    all_rooms = get_room_records(availability_filter="available")
    options = []
    for r in all_rooms:
        if r["id"] not in booked_ids and r["status"] == "Available":
            options.append(
                {
                    "id": r["id"],
                    "room_label": f"Room {r['room_number']} ({r['room_type']})",
                    "price_per_night": r["price_per_night"],
                    "weekend_multiplier": r.get("weekend_multiplier", 1.0),
                    "seasonal_multiplier": r.get("seasonal_multiplier", 1.0),
                }
            )
    return options


def has_overlapping_booking(room_id, check_in_date, check_out_date):
    """
    Return True when room_id already has an active booking overlapping [check_in_date, check_out_date).
    """
    ci = _parse_date(check_in_date)
    co = _parse_date(check_out_date)
    if not ci:
        return False
    if not co or co <= ci:
        co = ci + timedelta(days=1)

    rows = fetch_records(
        """
        SELECT booking_date, check_out_target_date
        FROM booking_requests
        WHERE room_id = :rid
          AND status IN ('Pending', 'Confirmed', 'Approved', 'Under Review')
        """,
        {"rid": int(room_id)},
    )
    for b_ci, b_co in rows:
        eci = _parse_date(b_ci)
        eco = _parse_date(b_co)
        if not eci:
            continue
        if not eco or eco <= eci:
            eco = eci + timedelta(days=1)
        if ci < eco and co > eci:
            return True
    return False


def validate_booking_request_form(
    guest_id, room_id, booking_purpose, booking_date=None, check_out_target_date=None
):
    """
    Validates booking request form inputs including date ordering and overlap conflicts.
    Returns list of exact error strings.
    """
    errors = []
    if not room_id or str(room_id).strip() == "":
        errors.append("Room is required.")

    if not booking_purpose or str(booking_purpose).strip() == "":
        errors.append("Booking purpose is required.")

    ci_date = date.today()
    date_valid = True
    if booking_date is not None and str(booking_date).strip() != "":
        parsed_ci = _parse_date(booking_date)
        if not parsed_ci:
            errors.append("Invalid check-in date.")
            date_valid = False
        else:
            ci_date = parsed_ci

    effective_co = ci_date + timedelta(days=1)
    if check_out_target_date is not None and str(check_out_target_date).strip() != "":
        parsed_co = _parse_date(check_out_target_date)
        if not parsed_co:
            errors.append("Invalid check-out target date.")
            date_valid = False
        elif parsed_co <= ci_date:
            errors.append("Check-out target date must be after check-in date.")
            date_valid = False
        else:
            effective_co = parsed_co

    if room_id and str(room_id).strip():
        try:
            r_id = int(room_id)
            room = get_room_by_id(r_id)
            if not room:
                errors.append("Selected room not found")
            elif room["status"] != "Available":
                errors.append("Selected room not available")
            else:
                booked_ids = get_guest_requested_room_ids(guest_id)
                if r_id in booked_ids:
                    errors.append("You have already booked this room.")
                elif date_valid and has_overlapping_booking(r_id, ci_date, effective_co):
                    errors.append("Selected room is already booked for overlapping dates.")
        except (ValueError, TypeError):
            errors.append("Selected room not found")

    return errors


def insert_booking_request(
    guest_id,
    room_id,
    booking_purpose,
    booking_date=None,
    check_out_target_date=None,
    addons=None,
    special_requests=None,
):
    """
    Inserts a new booking request with status Pending and optional add-ons / special requests.
    """
    ci_date = _parse_date(booking_date) or date.today()
    co_date = _parse_date(check_out_target_date)
    if not co_date or co_date <= ci_date:
        co_date = ci_date + timedelta(days=1)

    addons_total, valid_addons = compute_addons_total(addons)

    query = """
        INSERT INTO booking_requests (
            guest_id, room_id, booking_date, check_out_target_date, status, booking_purpose,
            payment_status, addons_json, addons_total, special_requests
        )
        VALUES (
            :guest_id, :room_id, :booking_date, :check_out_target_date, 'Pending', :booking_purpose,
            'Unpaid', :addons_json, :addons_total, :special_requests
        )
    """
    return insert_record(
        query,
        {
            "guest_id": guest_id,
            "room_id": int(room_id),
            "booking_date": ci_date.strftime("%Y-%m-%d"),
            "check_out_target_date": co_date.strftime("%Y-%m-%d"),
            "booking_purpose": booking_purpose.strip() if booking_purpose else "",
            "addons_json": json.dumps(valid_addons),
            "addons_total": addons_total,
            "special_requests": (special_requests or "").strip() or None,
        },
    )


def cancel_booking_request(booking_id, guest_id):
    """Allow a guest to cancel their own Pending booking."""
    rows = fetch_records(
        "SELECT id, status, room_id FROM booking_requests WHERE id = :bid AND guest_id = :gid",
        {"bid": booking_id, "gid": guest_id},
    )
    if not rows:
        return False, "Booking not found."
    status = rows[0][1]
    if status != "Pending":
        return False, "Only pending booking requests can be cancelled."
    update_record(
        "UPDATE booking_requests SET status = 'Cancelled' WHERE id = :bid AND guest_id = :gid",
        {"bid": booking_id, "gid": guest_id},
    )
    return True, "Booking request cancelled."


def get_booking_for_payment(booking_id, guest_id):
    """Return booking & billing breakdown for demo payment checkout."""
    rows = fetch_records(
        """
        SELECT br.id, br.room_id, r.room_number, r.room_type, br.booking_date, br.check_out_target_date,
               br.status, br.payment_status, br.payment_last4, br.addons_total, r.price_per_night,
               r.weekend_multiplier, r.seasonal_multiplier
        FROM booking_requests br
        JOIN rooms r ON br.room_id = r.id
        WHERE br.id = :bid AND br.guest_id = :gid
        """,
        {"bid": booking_id, "gid": guest_id},
    )
    if not rows:
        return None
    r = rows[0]
    nights = calculate_stay_nights(r[4], r[5])
    price = float(r[10]) if r[10] is not None else get_default_price_for_room_type(r[3])
    addons_amt = float(r[9] or 0.0)
    mult = compute_effective_multiplier(r[4], r[11], r[12])
    cost = calculate_stay_cost(nights, price, addons_total=addons_amt, multiplier=mult)
    return {
        "id": r[0],
        "booking_code": f"BKG-{r[0]:03d}",
        "room_id": r[1],
        "room_number": r[2],
        "room_type": r[3],
        "booking_date": str(r[4]),
        "check_out_target_date": str(r[5]) if r[5] else "—",
        "status": r[6],
        "payment_status": r[7] or "Unpaid",
        "payment_last4": r[8],
        **cost,
    }


def record_demo_payment(booking_id, guest_id, card_number_raw):
    """
    Demo payment simulation: validates fake card digits in-memory and stores ONLY
    payment_status='Paid', the last 4 digits, and timestamp. Never stores real card data.
    """
    booking = get_booking_for_payment(booking_id, guest_id)
    if not booking:
        return False, "Booking not found."
    if booking["status"] not in ("Confirmed", "Approved"):
        return False, "Only confirmed bookings can be paid."
    if booking["payment_status"] == "Paid":
        return False, "This booking has already been paid."

    digits = "".join(ch for ch in str(card_number_raw or "") if ch.isdigit())
    if len(digits) < 12 or len(digits) > 19:
        return False, "Please enter a valid 12-19 digit demo card number."

    last4 = digits[-4:]
    paid_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    update_record(
        """
        UPDATE booking_requests
        SET payment_status = 'Paid', payment_last4 = :l4, paid_at = :ts
        WHERE id = :bid AND guest_id = :gid
        """,
        {"l4": last4, "ts": paid_at, "bid": booking_id, "gid": guest_id},
    )
    return True, f"Demo payment recorded (Card ending in {last4})."


def get_guest_booking_requests(guest_id):
    """
    Joins booking_requests with rooms.
    Includes billing fields, payment status, timeline state, add-ons, and rejection reason.
    """
    query = """
        SELECT br.id, r.room_number, r.room_type, br.booking_date, br.status,
               br.check_out_target_date, r.price_per_night,
               br.payment_status, br.payment_last4, br.addons_total, br.addons_json,
               br.special_requests, br.rejection_reason, r.id,
               r.weekend_multiplier, r.seasonal_multiplier
        FROM booking_requests br
        JOIN rooms r ON br.room_id = r.id
        WHERE br.guest_id = :gid
        ORDER BY br.booking_date DESC, br.id DESC
    """
    rows = fetch_records(query, {"gid": guest_id})
    results = []
    for r in rows:
        st = r[4]
        label = "Confirmed" if st == "Approved" else st
        cls = st.lower().replace(" ", "-")
        b_date = r[3]
        date_str = b_date.strftime("%Y-%m-%d") if hasattr(b_date, "strftime") else str(b_date)

        co_target = r[5]
        co_target_str = (
            co_target.strftime("%Y-%m-%d")
            if co_target and hasattr(co_target, "strftime")
            else (str(co_target) if co_target else "—")
        )
        price = float(r[6]) if r[6] is not None else get_default_price_for_room_type(r[2])
        addons_amt = float(r[9] or 0.0)
        mult = compute_effective_multiplier(b_date, r[14], r[15])
        nights = calculate_stay_nights(b_date, co_target)
        cost = calculate_stay_cost(nights, price, addons_total=addons_amt, multiplier=mult)

        try:
            addon_keys = json.loads(r[10]) if r[10] else []
        except Exception:
            addon_keys = []
        addons_labels = [ADDON_CATALOG[k]["label"] for k in addon_keys if k in ADDON_CATALOG]

        pay_status = r[7] or "Unpaid"
        step_index = 1
        if st in ("Confirmed", "Approved"):
            step_index = 3 if pay_status == "Paid" else 2
        elif st == "Completed":
            step_index = 4
        elif st in ("Rejected", "Cancelled"):
            step_index = 0

        results.append(
            {
                "id": r[0],
                "booking_code": f"BKG-{r[0]:03d}",
                "room_id": r[13],
                "room_number": r[1],
                "room_type": r[2],
                "booking_date": date_str,
                "check_out_target_date": co_target_str,
                "status": st,
                "status_label": label,
                "status_class": cls,
                "payment_status": pay_status,
                "payment_last4": r[8],
                "addons_labels": addons_labels,
                "special_requests": r[11] or "",
                "rejection_reason": r[12] or "",
                "can_cancel": st == "Pending",
                "can_pay": st in ("Confirmed", "Approved") and pay_status != "Paid",
                "step_index": step_index,
                "nights": cost["nights"],
                "price_per_night": cost["price_per_night"],
                "subtotal": cost["subtotal"],
                "gst_amount": cost["gst_amount"],
                "total_cost": cost["total_cost"],
            }
        )
    return results
