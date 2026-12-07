from datetime import date, timedelta
from models.db_helpers import fetch_records, insert_record, update_record, delete_record
from models.billing_model import get_default_price_for_room_type, _parse_date
from models.image_helper import resolve_room_image_url, resolve_room_thumb_url, delete_room_image_file
from models.social_model import get_room_rating_map

ROOM_TYPES = ["Standard", "Deluxe", "Suite", "Family", "Presidential"]
ROOM_STATUS_OPTIONS = ["Active", "Inactive"]
AVAILABILITY_FILTER_OPTIONS = ["All Availability", "Available", "Unavailable"]
AMENITY_OPTIONS = ["WiFi", "AC", "TV", "Breakfast", "Pool access", "Balcony", "Mini bar", "Parking"]
BED_TYPE_OPTIONS = ["Single", "Twin", "Queen", "King", "Queen + Twin", "Double Queen", "King + Lounge"]


def validate_room_form(room_number, room_type, capacity, status, price_per_night=None):
    """
    Validate room form input.
    Returns list of error messages (empty list if valid).
    """
    errors = []
    if not room_number or not str(room_number).strip():
        errors.append("Room number is required.")

    if not room_type or not str(room_type).strip():
        errors.append("Room type is required.")
    elif room_type not in ROOM_TYPES:
        errors.append("Please select a valid room type.")

    if capacity is None or str(capacity).strip() == "":
        errors.append("Capacity is required.")
    else:
        try:
            cap = int(capacity)
            if cap < 1:
                errors.append("Capacity must be at least 1.")
        except (ValueError, TypeError):
            errors.append("Capacity must be at least 1.")

    if not status or not str(status).strip():
        errors.append("Status is required.")
    elif status not in ROOM_STATUS_OPTIONS:
        errors.append("Please select a valid status.")

    if price_per_night is not None and str(price_per_night).strip() != "":
        try:
            price = float(price_per_night)
            if price <= 0:
                errors.append("Price per night must be greater than 0.")
        except (ValueError, TypeError):
            errors.append("Price per night must be a valid number.")

    return errors


def _format_room_row(r, rating_map=None):
    """Build a room dictionary from a database row tuple."""
    db_status = r[4]
    form_status = "Active" if db_status == "Available" else "Inactive"
    avail = "Available" if db_status == "Available" else "Unavailable"
    price = float(r[5]) if r[5] is not None else get_default_price_for_room_type(r[2])
    img_filename = r[6] if len(r) > 6 else None
    desc = r[7] if len(r) > 7 else ""
    amenities_raw = r[8] if len(r) > 8 else ""
    floor = int(r[9]) if len(r) > 9 and r[9] is not None else 1
    bed_type = r[10] if len(r) > 10 and r[10] else "Queen"
    wk_mult = float(r[11]) if len(r) > 11 and r[11] is not None else 1.0
    sea_mult = float(r[12]) if len(r) > 12 and r[12] is not None else 1.0

    amenities_list = [a.strip() for a in str(amenities_raw or "").split(",") if a.strip()]
    rm = (rating_map or {}).get(r[0], {"avg_rating": 0.0, "review_count": 0})

    return {
        "id": r[0],
        "room_number": r[1],
        "room_type": r[2],
        "capacity": int(r[3]),
        "status": db_status,
        "db_status": db_status,
        "form_status": form_status,
        "availability": avail,
        "price_per_night": price,
        "image_filename": img_filename,
        "image_url": resolve_room_image_url(img_filename, r[2]),
        "thumb_url": resolve_room_thumb_url(img_filename, r[2]),
        "description": desc or "",
        "amenities": amenities_raw or "",
        "amenities_list": amenities_list,
        "floor": floor,
        "bed_type": bed_type,
        "weekend_multiplier": wk_mult,
        "seasonal_multiplier": sea_mult,
        "avg_rating": rm["avg_rating"],
        "review_count": rm["review_count"],
    }


_ROOM_SELECT = """
    SELECT id, room_number, room_type, capacity, status, price_per_night, image_filename,
           description, amenities, floor, bed_type, weekend_multiplier, seasonal_multiplier
    FROM rooms
"""


def get_room_by_number(room_number):
    rows = fetch_records(
        f"{_ROOM_SELECT} WHERE room_number = :room_number",
        {"room_number": room_number},
    )
    if not rows:
        return None
    return _format_room_row(rows[0], get_room_rating_map())


def get_room_by_id(room_id):
    rows = fetch_records(
        f"{_ROOM_SELECT} WHERE id = :id",
        {"id": room_id},
    )
    if not rows:
        return None
    return _format_room_row(rows[0], get_room_rating_map())


def get_room_images(room_id):
    """Return all gallery images for a room ordered by cover first, then sort_order."""
    rows = fetch_records(
        """
        SELECT id, room_id, filename, is_cover, sort_order
        FROM room_images
        WHERE room_id = :rid
        ORDER BY is_cover DESC, sort_order ASC, id ASC
        """,
        {"rid": room_id},
    )
    return [
        {
            "id": r[0],
            "room_id": r[1],
            "filename": r[2],
            "url": resolve_room_image_url(r[2], "Standard"),
            "thumb_url": resolve_room_thumb_url(r[2], "Standard"),
            "is_cover": bool(r[3]),
            "sort_order": int(r[4] or 0),
        }
        for r in rows
    ]


def _sync_room_cover_column(room_id):
    imgs = get_room_images(room_id)
    cover_fn = imgs[0]["filename"] if imgs else None
    update_record(
        "UPDATE rooms SET image_filename = :fn WHERE id = :rid",
        {"fn": cover_fn, "rid": room_id},
    )
    return cover_fn


def add_room_images(room_id, filenames, set_first_as_cover=False):
    if not filenames:
        return
    existing = get_room_images(room_id)
    has_cover = any(img["is_cover"] for img in existing)
    next_order = max((img["sort_order"] for img in existing), default=-1) + 1

    for idx, fn in enumerate(filenames):
        is_cov = 1 if ((set_first_as_cover and idx == 0) or (not has_cover and idx == 0)) else 0
        if is_cov and has_cover:
            update_record("UPDATE room_images SET is_cover = 0 WHERE room_id = :rid", {"rid": room_id})
        if is_cov:
            has_cover = True
        insert_record(
            """
            INSERT INTO room_images (room_id, filename, is_cover, sort_order)
            VALUES (:rid, :fn, :cov, :ord)
            """,
            {"rid": room_id, "fn": fn, "cov": is_cov, "ord": next_order + idx},
        )
    _sync_room_cover_column(room_id)


def set_room_cover_image(room_id, image_id):
    rows = fetch_records(
        "SELECT id FROM room_images WHERE id = :iid AND room_id = :rid",
        {"iid": image_id, "rid": room_id},
    )
    if not rows:
        return False
    update_record("UPDATE room_images SET is_cover = 0 WHERE room_id = :rid", {"rid": room_id})
    update_record(
        "UPDATE room_images SET is_cover = 1 WHERE id = :iid AND room_id = :rid",
        {"iid": image_id, "rid": room_id},
    )
    _sync_room_cover_column(room_id)
    return True


def reorder_room_image(room_id, image_id, direction):
    imgs = fetch_records(
        "SELECT id, sort_order FROM room_images WHERE room_id = :rid ORDER BY sort_order ASC, id ASC",
        {"rid": room_id},
    )
    ids = [r[0] for r in imgs]
    if image_id not in ids:
        return False
    idx = ids.index(image_id)
    if direction == "up" and idx > 0:
        ids[idx - 1], ids[idx] = ids[idx], ids[idx - 1]
    elif direction == "down" and idx < len(ids) - 1:
        ids[idx + 1], ids[idx] = ids[idx], ids[idx + 1]
    else:
        return False

    for new_ord, iid in enumerate(ids):
        update_record(
            "UPDATE room_images SET sort_order = :ord WHERE id = :iid AND room_id = :rid",
            {"ord": new_ord, "iid": iid, "rid": room_id},
        )
    _sync_room_cover_column(room_id)
    return True


def delete_room_image_record(room_id, image_id):
    rows = fetch_records(
        "SELECT filename FROM room_images WHERE id = :iid AND room_id = :rid",
        {"iid": image_id, "rid": room_id},
    )
    if not rows:
        return False
    filename = rows[0][0]
    delete_record(
        "DELETE FROM room_images WHERE id = :iid AND room_id = :rid",
        {"iid": image_id, "rid": room_id},
    )
    delete_room_image_file(filename)

    remaining = get_room_images(room_id)
    if remaining and not any(img["is_cover"] for img in remaining):
        update_record(
            "UPDATE room_images SET is_cover = 1 WHERE id = :iid",
            {"iid": remaining[0]["id"]},
        )
    _sync_room_cover_column(room_id)
    return True


def _safe_float(val, default):
    try:
        v = float(val)
        return v if v > 0 else default
    except (ValueError, TypeError):
        return default


def _safe_int(val, default):
    try:
        return int(val)
    except (ValueError, TypeError):
        return default


def insert_room_record(
    room_number,
    room_type,
    capacity,
    status,
    price_per_night=None,
    image_filename=None,
    description=None,
    amenities=None,
    floor=1,
    bed_type=None,
    weekend_multiplier=1.0,
    seasonal_multiplier=1.0,
):
    """Insert a new room. Active maps to Available in the database."""
    db_status = "Available" if status == "Active" else "Inactive"
    if price_per_night is None or str(price_per_night).strip() == "":
        price_val = get_default_price_for_room_type(room_type)
    else:
        price_val = round(float(price_per_night), 2)

    if isinstance(amenities, (list, tuple)):
        amenities_str = ",".join(a.strip() for a in amenities if a and a.strip())
    else:
        amenities_str = (amenities or "").strip()

    query = """
        INSERT INTO rooms (
            room_number, room_type, capacity, status, price_per_night, image_filename,
            description, amenities, floor, bed_type, weekend_multiplier, seasonal_multiplier
        )
        VALUES (
            :room_number, :room_type, :capacity, :status, :price_per_night, :image_filename,
            :description, :amenities, :floor, :bed_type, :weekend_multiplier, :seasonal_multiplier
        )
    """
    room_id = insert_record(
        query,
        {
            "room_number": str(room_number).strip(),
            "room_type": room_type,
            "capacity": int(capacity),
            "status": db_status,
            "price_per_night": price_val,
            "image_filename": image_filename,
            "description": (description or "").strip() or None,
            "amenities": amenities_str or None,
            "floor": _safe_int(floor, 1),
            "bed_type": (bed_type or "").strip() or "Queen",
            "weekend_multiplier": round(_safe_float(weekend_multiplier, 1.0), 2),
            "seasonal_multiplier": round(_safe_float(seasonal_multiplier, 1.0), 2),
        },
    )
    if room_id and image_filename:
        add_room_images(room_id, [image_filename], set_first_as_cover=True)
    return room_id


def update_room_record(
    room_id,
    room_number,
    room_type,
    capacity,
    status,
    price_per_night=None,
    image_filename=None,
    replace_image=False,
    description=None,
    amenities=None,
    floor=None,
    bed_type=None,
    weekend_multiplier=None,
    seasonal_multiplier=None,
):
    """Update an existing room. Active maps to Available, Inactive maps to Inactive."""
    db_status = "Available" if status == "Active" else "Inactive"
    existing = get_room_by_id(room_id)
    if price_per_night is None or str(price_per_night).strip() == "":
        price_val = existing["price_per_night"] if existing else get_default_price_for_room_type(room_type)
    else:
        price_val = round(float(price_per_night), 2)

    final_image = image_filename if replace_image else (existing["image_filename"] if existing else None)

    if amenities is None:
        amenities_str = existing["amenities"] if existing else ""
    elif isinstance(amenities, (list, tuple)):
        amenities_str = ",".join(a.strip() for a in amenities if a and a.strip())
    else:
        amenities_str = str(amenities).strip()

    final_desc = (description.strip() if description is not None else (existing["description"] if existing else ""))
    final_floor = _safe_int(floor, existing["floor"] if existing else 1) if floor is not None else (existing["floor"] if existing else 1)
    final_bed = (bed_type.strip() if bed_type else (existing["bed_type"] if existing else "Queen"))
    final_wk = round(_safe_float(weekend_multiplier, existing["weekend_multiplier"] if existing else 1.0), 2) if weekend_multiplier is not None else (existing["weekend_multiplier"] if existing else 1.0)
    final_sea = round(_safe_float(seasonal_multiplier, existing["seasonal_multiplier"] if existing else 1.0), 2) if seasonal_multiplier is not None else (existing["seasonal_multiplier"] if existing else 1.0)

    query = """
        UPDATE rooms
        SET room_number = :room_number, room_type = :room_type, capacity = :capacity,
            status = :status, price_per_night = :price_per_night, image_filename = :image_filename,
            description = :description, amenities = :amenities, floor = :floor,
            bed_type = :bed_type, weekend_multiplier = :weekend_multiplier, seasonal_multiplier = :seasonal_multiplier
        WHERE id = :id
    """
    return update_record(
        query,
        {
            "id": room_id,
            "room_number": str(room_number).strip(),
            "room_type": room_type,
            "capacity": int(capacity),
            "status": db_status,
            "price_per_night": price_val,
            "image_filename": final_image,
            "description": final_desc or None,
            "amenities": amenities_str or None,
            "floor": final_floor,
            "bed_type": final_bed,
            "weekend_multiplier": final_wk,
            "seasonal_multiplier": final_sea,
        },
    )


def bulk_update_room_status(room_ids, make_active=True):
    """Bulk activate ('Available') or deactivate ('Inactive') selected rooms."""
    new_status = "Available" if make_active else "Inactive"
    updated = 0
    for rid in room_ids or []:
        try:
            updated += update_record(
                "UPDATE rooms SET status = :st WHERE id = :rid",
                {"st": new_status, "rid": int(rid)},
            )
        except (ValueError, TypeError):
            continue
    return updated


def room_has_active_booking(room_id):
    rows = fetch_records(
        """
        SELECT COUNT(*) FROM booking_requests
        WHERE room_id = :room_id AND status IN ('Pending', 'Confirmed', 'Under Review', 'Approved')
        """,
        {"room_id": room_id},
    )
    return rows[0][0] > 0 if rows else False


def delete_room(room_id):
    if room_has_active_booking(room_id):
        return 0, "blocked"
    room = get_room_by_id(room_id)
    gallery = get_room_images(room_id)
    count = delete_record("DELETE FROM rooms WHERE id = :id", {"id": room_id})
    for img in gallery:
        delete_room_image_file(img["filename"])
    if room and room.get("image_filename"):
        delete_room_image_file(room["image_filename"])
    return count, "deleted"


def _get_overlapping_booked_room_ids(check_in_str, check_out_str):
    """Return room IDs with Pending/Confirmed/Approved/Under Review bookings overlapping [check_in, check_out)."""
    ci = _parse_date(check_in_str)
    co = _parse_date(check_out_str)
    if not ci:
        return set()
    if not co or co <= ci:
        co = ci + timedelta(days=1)

    rows = fetch_records(
        """
        SELECT room_id, booking_date, check_out_target_date
        FROM booking_requests
        WHERE status IN ('Pending', 'Confirmed', 'Approved', 'Under Review')
        """
    )
    blocked = set()
    for rid, b_ci, b_co in rows:
        eci = _parse_date(b_ci)
        eco = _parse_date(b_co)
        if not eci:
            continue
        if not eco or eco <= eci:
            eco = eci + timedelta(days=1)
        if ci < eco and co > eci:
            blocked.add(rid)
    return blocked


def get_room_records(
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
    """
    Fetch filtered & sorted room records.
    """
    sql = f"{_ROOM_SELECT} WHERE 1=1"
    params = {}

    if text_query and str(text_query).strip():
        sql += " AND (LOWER(room_number) LIKE :tq OR LOWER(room_type) LIKE :tq OR LOWER(COALESCE(description, '')) LIKE :tq OR LOWER(COALESCE(amenities, '')) LIKE :tq)"
        params["tq"] = f"%{str(text_query).strip().lower()}%"

    if room_number_search and str(room_number_search).strip():
        sql += " AND room_number LIKE :r_num"
        params["r_num"] = f"%{str(room_number_search).strip()}%"

    if room_type_search and str(room_type_search).strip():
        sql += " AND room_type LIKE :r_type_s"
        params["r_type_s"] = f"%{str(room_type_search).strip()}%"

    if type_filter and type_filter != "all":
        sql += " AND room_type = :r_type"
        params["r_type"] = type_filter

    if availability_filter and availability_filter.lower() == "available":
        sql += " AND status = 'Available'"
    elif availability_filter and availability_filter.lower() == "unavailable":
        sql += " AND status != 'Available'"

    if min_capacity not in (None, ""):
        try:
            sql += " AND capacity >= :min_cap"
            params["min_cap"] = int(min_capacity)
        except (ValueError, TypeError):
            pass

    if max_price not in (None, ""):
        try:
            sql += " AND price_per_night <= :max_pr"
            params["max_pr"] = float(max_price)
        except (ValueError, TypeError):
            pass

    if amenity and str(amenity).strip() and amenity != "all":
        sql += " AND LOWER(COALESCE(amenities, '')) LIKE :amen"
        params["amen"] = f"%{str(amenity).strip().lower()}%"

    sql += " ORDER BY id ASC"
    rows = fetch_records(sql, params)

    rating_map = get_room_rating_map()
    rooms = [_format_room_row(r, rating_map) for r in rows]

    if check_in:
        blocked_ids = _get_overlapping_booked_room_ids(check_in, check_out)
        rooms = [r for r in rooms if r["id"] not in blocked_ids and r["status"] == "Available"]

    if sort_by == "price_asc":
        rooms.sort(key=lambda r: r["price_per_night"])
    elif sort_by == "price_desc":
        rooms.sort(key=lambda r: r["price_per_night"], reverse=True)
    elif sort_by == "rating_desc":
        rooms.sort(key=lambda r: (r["avg_rating"], r["review_count"]), reverse=True)
    elif sort_by == "capacity_desc":
        rooms.sort(key=lambda r: r["capacity"], reverse=True)

    return rooms
