import calendar
from collections import Counter, defaultdict
from datetime import date, timedelta
from models.db_helpers import fetch_records
from models.billing_model import _parse_date, calculate_stay_nights, calculate_stay_cost, compute_effective_multiplier


def get_manager_analytics():
    """
    Compute dashboard analytics for pure SVG / vanilla JS charts:
    - bookings_by_month: last 6 months [{month, count, revenue}]
    - occupancy_rate: % of rooms currently occupied/confirmed vs total rooms
    - room_type_popularity: [{room_type, count}]
    - top_rooms: [{room_number, room_type, bookings, revenue}]
    - status_breakdown: [{status, count, color}]
    - total_revenue: float
    """
    rows = fetch_records(
        """
        SELECT br.id, br.booking_date, br.check_out_target_date, br.status,
               r.id, r.room_number, r.room_type, r.price_per_night,
               br.addons_total, r.weekend_multiplier, r.seasonal_multiplier
        FROM booking_requests br
        JOIN rooms r ON br.room_id = r.id
        """
    )
    rooms_rows = fetch_records("SELECT id, status FROM rooms")
    total_rooms = len(rooms_rows)

    month_counts = defaultdict(int)
    month_revenue = defaultdict(float)
    type_counts = Counter()
    status_counts = Counter()
    room_stats = defaultdict(lambda: {"room_number": "", "room_type": "", "bookings": 0, "revenue": 0.0})
    total_revenue = 0.0
    occupied_room_ids = set()

    for bid, b_date, co_date, status, rid, rnum, rtype, price, addons, wk_m, sea_m in rows:
        ci = _parse_date(b_date)
        m_key = ci.strftime("%Y-%m") if ci else "Unknown"
        nights = calculate_stay_nights(b_date, co_date)
        mult = compute_effective_multiplier(b_date, wk_m or 1.0, sea_m or 1.0)
        cost = calculate_stay_cost(nights, price or 2000.0, addons_total=addons or 0.0, multiplier=mult)

        norm_status = "Confirmed" if status == "Approved" else status
        status_counts[norm_status] += 1
        type_counts[rtype] += 1
        month_counts[m_key] += 1

        room_stats[rid]["room_number"] = rnum
        room_stats[rid]["room_type"] = rtype
        room_stats[rid]["bookings"] += 1

        if norm_status in ("Confirmed", "Completed"):
            month_revenue[m_key] += cost["total_cost"]
            total_revenue += cost["total_cost"]
            room_stats[rid]["revenue"] += cost["total_cost"]

        if norm_status == "Confirmed":
            occupied_room_ids.add(rid)

    # Last 6 months timeline
    today = date.today()
    months = []
    y, m = today.year, today.month
    for _ in range(6):
        months.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months.reverse()

    bookings_by_month = [
        {"month": mk, "count": month_counts.get(mk, 0), "revenue": round(month_revenue.get(mk, 0.0), 2)}
        for mk in months
    ]

    occupancy_rate = round((len(occupied_room_ids) / total_rooms) * 100, 1) if total_rooms > 0 else 0.0

    room_type_popularity = [
        {"room_type": rt, "count": cnt}
        for rt, cnt in type_counts.most_common()
    ]

    top_rooms = sorted(room_stats.values(), key=lambda x: (x["bookings"], x["revenue"]), reverse=True)[:5]

    palette = {
        "Pending": "#D97706",
        "Confirmed": "#15803D",
        "Completed": "#4F46E5",
        "Rejected": "#B91C1C",
        "Cancelled": "#64748B",
    }
    status_breakdown = [
        {"status": st, "count": cnt, "color": palette.get(st, "#8B2332")}
        for st, cnt in status_counts.items()
    ]

    return {
        "bookings_by_month": bookings_by_month,
        "occupancy_rate": occupancy_rate,
        "room_type_popularity": room_type_popularity,
        "top_rooms": top_rooms,
        "status_breakdown": status_breakdown,
        "total_revenue": round(total_revenue, 2),
        "total_bookings_count": len(rows),
    }


def get_availability_calendar(year=None, month=None):
    """
    Build a monthly room occupancy grid for the manager availability calendar.
    """
    today = date.today()
    y = int(year or today.year)
    m = int(month or today.month)
    if m < 1:
        m = 1
    elif m > 12:
        m = 12

    num_days = calendar.monthrange(y, m)[1]
    days = [date(y, m, d) for d in range(1, num_days + 1)]

    rooms = fetch_records("SELECT id, room_number, room_type, status FROM rooms ORDER BY room_number ASC")
    bookings = fetch_records(
        """
        SELECT br.id, br.room_id, u.name, br.booking_date, br.check_out_target_date, br.status, br.booking_purpose
        FROM booking_requests br
        JOIN users u ON br.guest_id = u.id
        WHERE br.status IN ('Pending', 'Confirmed', 'Approved', 'Completed')
        """
    )

    # Map (room_id, day_iso) -> booking detail dict
    cell_map = {}
    for bid, rid, g_name, b_ci, b_co, status, purpose in bookings:
        ci = _parse_date(b_ci)
        co = _parse_date(b_co)
        if not ci:
            continue
        if not co or co <= ci:
            co = ci + timedelta(days=1)
        cur = ci
        while cur < co:
            if cur.year == y and cur.month == m:
                cell_map[(rid, cur.strftime("%Y-%m-%d"))] = {
                    "id": bid,
                    "booking_code": f"BKG-{bid:03d}",
                    "guest_name": g_name,
                    "check_in": ci.strftime("%Y-%m-%d"),
                    "check_out": co.strftime("%Y-%m-%d"),
                    "status": "Confirmed" if status == "Approved" else status,
                    "purpose": purpose or "",
                }
            cur += timedelta(days=1)

    grid_rows = []
    for rid, rnum, rtype, rstatus in rooms:
        row_cells = []
        for d in days:
            d_iso = d.strftime("%Y-%m-%d")
            row_cells.append({
                "date": d_iso,
                "day": d.day,
                "booking": cell_map.get((rid, d_iso)),
            })
        grid_rows.append({
            "room_id": rid,
            "room_number": rnum,
            "room_type": rtype,
            "room_status": rstatus,
            "cells": row_cells,
        })

    prev_y, prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
    next_y, next_m = (y + 1, 1) if m == 12 else (y, m + 1)

    return {
        "year": y,
        "month": m,
        "month_label": date(y, m, 1).strftime("%B %Y"),
        "days": [d.day for d in days],
        "grid_rows": grid_rows,
        "prev_month": f"{prev_y:04d}-{prev_m:02d}",
        "next_month": f"{next_y:04d}-{next_m:02d}",
    }


def global_manager_search(query):
    """Search across rooms, bookings, and guests for the manager search bar."""
    q = (query or "").strip().lower()
    if not q:
        return {"rooms": [], "bookings": [], "guests": []}

    like_q = f"%{q}%"
    room_rows = fetch_records(
        """
        SELECT id, room_number, room_type, price_per_night, status
        FROM rooms
        WHERE LOWER(room_number) LIKE :q OR LOWER(room_type) LIKE :q OR LOWER(COALESCE(description, '')) LIKE :q
        ORDER BY room_number ASC
        LIMIT 25
        """,
        {"q": like_q},
    )
    booking_rows = fetch_records(
        """
        SELECT br.id, u.name, r.room_number, br.booking_date, br.status
        FROM booking_requests br
        JOIN users u ON br.guest_id = u.id
        JOIN rooms r ON br.room_id = r.id
        WHERE LOWER(u.name) LIKE :q OR LOWER(r.room_number) LIKE :q OR LOWER(br.status) LIKE :q OR LOWER(COALESCE(br.booking_purpose, '')) LIKE :q
        ORDER BY br.id DESC
        LIMIT 25
        """,
        {"q": like_q},
    )
    guest_rows = fetch_records(
        """
        SELECT id, name, email, phone_number, is_active
        FROM users
        WHERE role = 'Guest' AND (LOWER(name) LIKE :q OR LOWER(email) LIKE :q OR LOWER(COALESCE(phone_number, '')) LIKE :q)
        ORDER BY id DESC
        LIMIT 25
        """,
        {"q": like_q},
    )

    return {
        "rooms": [
            {"id": r[0], "room_number": r[1], "room_type": r[2], "price_per_night": float(r[3]), "status": r[4]}
            for r in room_rows
        ],
        "bookings": [
            {"id": b[0], "booking_code": f"BKG-{b[0]:03d}", "guest_name": b[1], "room_number": b[2], "booking_date": str(b[3]), "status": b[4]}
            for b in booking_rows
        ],
        "guests": [
            {"id": g[0], "name": g[1], "email": g[2], "phone_number": g[3] or "—", "is_active": bool(g[4]) if g[4] is not None else True}
            for g in guest_rows
        ],
    }
