from datetime import timedelta
from models.db_helpers import fetch_records
from models.social_model import get_guest_reviewed_booking_ids
from models.billing_model import (
    _parse_date,
    calculate_stay_nights,
    calculate_stay_cost,
    compute_effective_multiplier,
    get_default_price_for_room_type,
)

HISTORY_STATUS_OPTIONS = ["all", "pending", "confirmed", "rejected", "cancelled", "completed"]


def _resolve_stay_billing(
    b_date,
    check_out_target,
    hist_checkout,
    raw_status,
    price_per_night,
    addons_total=0.0,
    weekend_mult=1.0,
    seasonal_mult=1.0,
):
    """Determine billed nights and itemized cost for a booking row."""
    ci = _parse_date(b_date)
    co_target = _parse_date(check_out_target)
    co_actual = _parse_date(hist_checkout) if raw_status == "Completed" else None

    if co_actual and ci and (co_actual - ci).days >= 1:
        nights = calculate_stay_nights(ci, co_actual)
    elif co_target and ci:
        nights = calculate_stay_nights(ci, co_target)
    else:
        nights = 1

    mult = compute_effective_multiplier(b_date, weekend_mult, seasonal_mult)
    return calculate_stay_cost(nights, price_per_night, addons_total=addons_total, multiplier=mult)


def get_guest_booking_history(guest_id, date_filter=None, status_filter="all"):
    """
    Returns booking tracking rows for one guest.
    Note: Customer history rows intentionally exclude guest_name.
    """
    sql = """
        SELECT br.id, br.guest_id, br.room_id, r.room_number, r.room_type, br.booking_date, br.status,
               (SELECT bh.check_out_date FROM booking_history bh
                WHERE bh.guest_id = br.guest_id AND bh.room_id = br.room_id
                ORDER BY bh.id DESC LIMIT 1) AS hist_checkout,
               (SELECT bh.check_in_date FROM booking_history bh
                WHERE bh.guest_id = br.guest_id AND bh.room_id = br.room_id
                ORDER BY bh.id DESC LIMIT 1) AS hist_checkin,
               br.check_out_target_date,
               r.price_per_night,
               br.payment_status,
               br.payment_last4,
               br.addons_total,
               br.rejection_reason,
               r.weekend_multiplier,
               r.seasonal_multiplier
        FROM booking_requests br
        JOIN rooms r ON br.room_id = r.id
        WHERE br.guest_id = :gid
    """
    params = {"gid": guest_id}

    if status_filter and status_filter.lower() != "all":
        s_low = status_filter.lower()
        if s_low == "confirmed":
            sql += " AND br.status IN ('Confirmed', 'Approved')"
        else:
            sql += " AND LOWER(br.status) = :st"
            params["st"] = s_low

    if date_filter and str(date_filter).strip():
        d_val = str(date_filter).strip()
        sql += """ AND (
            br.booking_date = :d_val OR
            EXISTS (
                SELECT 1 FROM booking_history bh
                WHERE bh.guest_id = br.guest_id AND bh.room_id = br.room_id
                  AND (bh.check_in_date = :d_val OR bh.check_out_date = :d_val)
            )
        )"""
        params["d_val"] = d_val

    sql += " ORDER BY br.booking_date DESC, br.id DESC"
    rows = fetch_records(sql, params)
    reviewed_ids = get_guest_reviewed_booking_ids(guest_id)

    results = []
    for r in rows:
        raw_status = r[6]
        status_label = "Confirmed" if raw_status == "Approved" else raw_status
        status_class = raw_status.lower().replace(" ", "-")
        b_date = r[5]
        b_date_str = b_date.strftime("%Y-%m-%d") if hasattr(b_date, "strftime") else str(b_date)

        hist_checkout = r[7]
        if raw_status == "Completed" and hist_checkout:
            checkout_str = hist_checkout.strftime("%Y-%m-%d") if hasattr(hist_checkout, "strftime") else str(hist_checkout)
        else:
            checkout_str = "—"

        check_out_target = r[9]
        price = float(r[10]) if r[10] is not None else get_default_price_for_room_type(r[4])
        addons_amt = float(r[13] or 0.0)
        cost = _resolve_stay_billing(
            b_date, check_out_target, hist_checkout, raw_status, price,
            addons_total=addons_amt, weekend_mult=r[15] or 1.0, seasonal_mult=r[16] or 1.0
        )

        results.append(
            {
                "id": r[0],
                "room_id": r[2],
                "booking_code": f"BKG-{r[0]:03d}",
                "room_number": r[3],
                "room_type": r[4],
                "booking_date_display": b_date_str,
                "check_out_date_display": checkout_str,
                "status": raw_status,
                "status_label": status_label,
                "status_class": status_class,
                "payment_status": r[11] or "Unpaid",
                "payment_last4": r[12],
                "rejection_reason": r[14] or "",
                "nights": cost["nights"],
                "price_per_night": cost["price_per_night"],
                "subtotal": cost["subtotal"],
                "gst_amount": cost["gst_amount"],
                "total_cost": cost["total_cost"],
                "can_download_invoice": raw_status not in ("Rejected", "Cancelled"),
                "can_review": raw_status == "Completed" and r[0] not in reviewed_ids,
                "has_reviewed": r[0] in reviewed_ids,
            }
        )
    return results


def get_manager_booking_history(date_filter=None, status_filter="all"):
    """Returns booking tracking rows for all guests."""
    sql = """
        SELECT br.id, br.guest_id, br.room_id, r.room_number, u.name, br.booking_date, br.status,
               (SELECT bh.check_out_date FROM booking_history bh
                WHERE bh.guest_id = br.guest_id AND bh.room_id = br.room_id
                ORDER BY bh.id DESC LIMIT 1) AS hist_checkout,
               (SELECT bh.check_in_date FROM booking_history bh
                WHERE bh.guest_id = br.guest_id AND bh.room_id = br.room_id
                ORDER BY bh.id DESC LIMIT 1) AS hist_checkin,
               br.check_out_target_date,
               r.price_per_night,
               r.room_type,
               br.payment_status,
               br.addons_total,
               br.rejection_reason,
               r.weekend_multiplier,
               r.seasonal_multiplier
        FROM booking_requests br
        JOIN rooms r ON br.room_id = r.id
        JOIN users u ON br.guest_id = u.id
        WHERE 1=1
    """
    params = {}

    if status_filter and status_filter.lower() != "all":
        s_low = status_filter.lower()
        if s_low == "confirmed":
            sql += " AND br.status IN ('Confirmed', 'Approved')"
        else:
            sql += " AND LOWER(br.status) = :st"
            params["st"] = s_low

    if date_filter and str(date_filter).strip():
        d_val = str(date_filter).strip()
        sql += """ AND (
            br.booking_date = :d_val OR
            EXISTS (
                SELECT 1 FROM booking_history bh
                WHERE bh.guest_id = br.guest_id AND bh.room_id = br.room_id
                  AND (bh.check_in_date = :d_val OR bh.check_out_date = :d_val)
            )
        )"""
        params["d_val"] = d_val

    sql += " ORDER BY br.booking_date DESC, br.id DESC"
    rows = fetch_records(sql, params)

    results = []
    for r in rows:
        raw_status = r[6]
        status_label = "Confirmed" if raw_status == "Approved" else raw_status
        status_class = raw_status.lower().replace(" ", "-")
        b_date = r[5]
        b_date_str = b_date.strftime("%Y-%m-%d") if hasattr(b_date, "strftime") else str(b_date)

        hist_checkout = r[7]
        if raw_status == "Completed" and hist_checkout:
            checkout_str = hist_checkout.strftime("%Y-%m-%d") if hasattr(hist_checkout, "strftime") else str(hist_checkout)
        else:
            checkout_str = "—"

        check_out_target = r[9]
        price = float(r[10]) if r[10] is not None else get_default_price_for_room_type(r[11])
        addons_amt = float(r[13] or 0.0)
        cost = _resolve_stay_billing(
            b_date, check_out_target, hist_checkout, raw_status, price,
            addons_total=addons_amt, weekend_mult=r[15] or 1.0, seasonal_mult=r[16] or 1.0
        )

        results.append(
            {
                "id": r[0],
                "booking_code": f"BKG-{r[0]:03d}",
                "room_number": r[3],
                "room_type": r[11],
                "guest_name": r[4],
                "booking_date_display": b_date_str,
                "check_out_date_display": checkout_str,
                "status": raw_status,
                "status_label": status_label,
                "status_class": status_class,
                "payment_status": r[12] or "Unpaid",
                "rejection_reason": r[14] or "",
                "nights": cost["nights"],
                "price_per_night": cost["price_per_night"],
                "subtotal": cost["subtotal"],
                "gst_amount": cost["gst_amount"],
                "total_cost": cost["total_cost"],
            }
        )
    return results


def get_booking_invoice_data(booking_id, guest_id=None):
    """Fetch full booking, guest, room, and billing information for PDF invoice generation."""
    sql = """
        SELECT br.id, br.guest_id, br.room_id, br.booking_date, br.check_out_target_date,
               br.status, br.booking_purpose,
               u.name, u.email, u.phone_number,
               r.room_number, r.room_type, r.price_per_night,
               (SELECT bh.check_out_date FROM booking_history bh
                WHERE bh.guest_id = br.guest_id AND bh.room_id = br.room_id
                ORDER BY bh.id DESC LIMIT 1) AS hist_checkout,
               br.payment_status,
               br.payment_last4,
               br.addons_total,
               r.weekend_multiplier,
               r.seasonal_multiplier
        FROM booking_requests br
        JOIN users u ON br.guest_id = u.id
        JOIN rooms r ON br.room_id = r.id
        WHERE br.id = :bid
    """
    params = {"bid": booking_id}
    if guest_id is not None:
        sql += " AND br.guest_id = :gid"
        params["gid"] = guest_id

    rows = fetch_records(sql, params)
    if not rows:
        return None

    r = rows[0]
    raw_status = r[5]
    status_label = "Confirmed" if raw_status == "Approved" else raw_status
    b_date = r[3]
    co_target = r[4]
    hist_checkout = r[13]
    price = float(r[12]) if r[12] is not None else get_default_price_for_room_type(r[11])
    addons_amt = float(r[16] or 0.0)

    cost = _resolve_stay_billing(
        b_date, co_target, hist_checkout, raw_status, price,
        addons_total=addons_amt, weekend_mult=r[17] or 1.0, seasonal_mult=r[18] or 1.0
    )

    ci_parsed = _parse_date(b_date)
    co_actual_parsed = _parse_date(hist_checkout) if raw_status == "Completed" else None
    co_target_parsed = _parse_date(co_target)
    if co_actual_parsed and ci_parsed and (co_actual_parsed - ci_parsed).days >= 1:
        effective_co = co_actual_parsed
    elif co_target_parsed:
        effective_co = co_target_parsed
    elif ci_parsed:
        effective_co = ci_parsed + timedelta(days=cost["nights"])
    else:
        effective_co = None

    return {
        "id": r[0],
        "invoice_number": f"INV-BKG-{r[0]:03d}",
        "booking_code": f"BKG-{r[0]:03d}",
        "status": raw_status,
        "status_label": status_label,
        "booking_purpose": r[6] or "",
        "guest_name": r[7],
        "guest_email": r[8],
        "guest_phone": r[9] or "",
        "room_number": r[10],
        "room_type": r[11],
        "check_in_date": ci_parsed.strftime("%Y-%m-%d") if ci_parsed else str(b_date),
        "check_out_date": effective_co.strftime("%Y-%m-%d") if effective_co else "—",
        "payment_status": r[14] or "Unpaid",
        "payment_last4": r[15],
        "nights": cost["nights"],
        "price_per_night": cost["price_per_night"],
        "room_charge": cost["room_charge"],
        "addons_total": cost["addons_total"],
        "subtotal": cost["subtotal"],
        "gst_rate_percent": cost["gst_rate_percent"],
        "gst_amount": cost["gst_amount"],
        "total_cost": cost["total_cost"],
    }
