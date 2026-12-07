import csv
from io import StringIO
from flask import Blueprint, Response, render_template, request, redirect, url_for, flash
from controllers.auth_helpers import manager_required
from models.room_model import (
    AMENITY_OPTIONS,
    BED_TYPE_OPTIONS,
    ROOM_TYPES,
    ROOM_STATUS_OPTIONS,
    AVAILABILITY_FILTER_OPTIONS,
    validate_room_form,
    get_room_by_number,
    get_room_by_id,
    get_room_images,
    add_room_images,
    set_room_cover_image,
    reorder_room_image,
    delete_room_image_record,
    insert_room_record,
    update_room_record,
    bulk_update_room_status,
    delete_room,
    get_room_records,
)
from models.image_helper import (
    validate_and_save_multiple_images,
    delete_room_image_file,
)
from models.manager_model import (
    get_all_booking_requests,
    confirm_booking_request,
    reject_booking_request,
    bulk_process_bookings,
    get_confirmed_booking_requests,
    process_booking_checkout,
)
from models.history_model import (
    HISTORY_STATUS_OPTIONS,
    get_manager_booking_history,
)
from models.audit_model import (
    log_audit,
    get_audit_logs,
    get_audit_filter_options,
)
from models.analytics_model import (
    get_availability_calendar,
    global_manager_search,
)
from models.social_model import (
    delete_review,
    get_all_reviews_for_manager,
)
from models.user_model import (
    get_all_guests,
    get_user_by_id,
    toggle_user_active,
)
from models.pagination import paginate_items

manager_bp = Blueprint("manager", __name__, url_prefix="/manager")


@manager_bp.route("/rooms", methods=["GET"])
@manager_required
def rooms():
    search_room_number = request.args.get("search_room_number", "")
    search_room_type = request.args.get("search_room_type", "")
    room_type = request.args.get("room_type", "all")
    availability = request.args.get("availability", "all")
    page = request.args.get("page", 1)

    room_list = get_room_records(
        room_number_search=search_room_number,
        room_type_search=search_room_type,
        type_filter=room_type,
        availability_filter=availability,
    )
    paged = paginate_items(room_list, page=page, per_page=9)

    return render_template(
        "manager_rooms.html",
        rooms=paged["items"],
        pagination=paged,
        room_types=ROOM_TYPES,
        availability_options=AVAILABILITY_FILTER_OPTIONS,
        search_room_number=search_room_number,
        search_room_type=search_room_type,
        selected_room_type=room_type,
        selected_availability=availability,
    )


@manager_bp.route("/rooms/bulk", methods=["POST"])
@manager_required
def bulk_rooms():
    room_ids = request.form.getlist("room_ids")
    action = request.form.get("bulk_action", "")
    if not room_ids or action not in ("activate", "deactivate"):
        flash("Select rooms and a valid bulk action.", "error")
        return redirect(url_for("manager.rooms"))

    make_active = action == "activate"
    updated = bulk_update_room_status(room_ids, make_active=make_active)
    log_audit("room_bulk_status", entity="room", details=f"{action} applied to {updated} room(s)")
    flash(f"Updated {updated} room(s).", "success")
    return redirect(url_for("manager.rooms"))


@manager_bp.route("/rooms/add", methods=["GET", "POST"])
@manager_required
def add_room():
    if request.method == "POST":
        room_number = request.form.get("room_number", "").strip()
        room_type = request.form.get("room_type", "").strip()
        capacity = request.form.get("capacity", "").strip()
        status = request.form.get("status", "").strip()
        price_per_night = request.form.get("price_per_night", "").strip()
        description = request.form.get("description", "").strip()
        amenities = request.form.getlist("amenities")
        floor = request.form.get("floor", "1").strip()
        bed_type = request.form.get("bed_type", "Queen").strip()
        weekend_multiplier = request.form.get("weekend_multiplier", "1.00").strip()
        seasonal_multiplier = request.form.get("seasonal_multiplier", "1.00").strip()

        errors = validate_room_form(
            room_number,
            room_type,
            capacity,
            status,
            price_per_night=price_per_night if price_per_night else None,
        )
        if errors:
            for err in errors:
                flash(err, "error")
            return render_template(
                "manager_add_room.html",
                room_types=ROOM_TYPES,
                status_options=ROOM_STATUS_OPTIONS,
                amenity_options=AMENITY_OPTIONS,
                bed_type_options=BED_TYPE_OPTIONS,
                room_number=room_number,
                room_type=room_type,
                capacity=capacity,
                status=status,
                price_per_night=price_per_night,
                description=description,
                selected_amenities=amenities,
                floor=floor,
                bed_type=bed_type,
                weekend_multiplier=weekend_multiplier,
                seasonal_multiplier=seasonal_multiplier,
            ), 200

        existing = get_room_by_number(room_number)
        if existing:
            flash("Room number already exists.", "error")
            return render_template(
                "manager_add_room.html",
                room_types=ROOM_TYPES,
                status_options=ROOM_STATUS_OPTIONS,
                amenity_options=AMENITY_OPTIONS,
                bed_type_options=BED_TYPE_OPTIONS,
                room_number=room_number,
                room_type=room_type,
                capacity=capacity,
                status=status,
                price_per_night=price_per_night,
                description=description,
                selected_amenities=amenities,
                floor=floor,
                bed_type=bed_type,
                weekend_multiplier=weekend_multiplier,
                seasonal_multiplier=seasonal_multiplier,
            ), 200

        uploaded_files = request.files.getlist("room_images") + request.files.getlist("room_image")
        saved_filenames, img_error = validate_and_save_multiple_images(uploaded_files, existing_count=0)
        if img_error:
            flash(img_error, "error")
            return render_template(
                "manager_add_room.html",
                room_types=ROOM_TYPES,
                status_options=ROOM_STATUS_OPTIONS,
                amenity_options=AMENITY_OPTIONS,
                bed_type_options=BED_TYPE_OPTIONS,
                room_number=room_number,
                room_type=room_type,
                capacity=capacity,
                status=status,
                price_per_night=price_per_night,
                description=description,
                selected_amenities=amenities,
                floor=floor,
                bed_type=bed_type,
                weekend_multiplier=weekend_multiplier,
                seasonal_multiplier=seasonal_multiplier,
            ), 200

        cover_idx = 0
        try:
            cover_idx = int(request.form.get("cover_index", 0))
        except (ValueError, TypeError):
            cover_idx = 0
        if saved_filenames and 0 <= cover_idx < len(saved_filenames):
            ordered_files = [saved_filenames[cover_idx]] + [
                fn for i, fn in enumerate(saved_filenames) if i != cover_idx
            ]
        else:
            ordered_files = saved_filenames

        cover_fn = ordered_files[0] if ordered_files else None
        room_id = insert_room_record(
            room_number,
            room_type,
            capacity,
            status,
            price_per_night=price_per_night if price_per_night else None,
            image_filename=cover_fn,
            description=description,
            amenities=amenities,
            floor=floor,
            bed_type=bed_type,
            weekend_multiplier=weekend_multiplier,
            seasonal_multiplier=seasonal_multiplier,
        )
        if room_id and len(ordered_files) > 1:
            add_room_images(room_id, ordered_files[1:], set_first_as_cover=False)
        log_audit("room_create", entity="room", entity_id=room_id, details=f"Added Room {room_number} ({room_type})")
        flash("Room added successfully.", "success")
        return redirect(url_for("manager.rooms")), 302

    return render_template(
        "manager_add_room.html",
        room_types=ROOM_TYPES,
        status_options=ROOM_STATUS_OPTIONS,
        amenity_options=AMENITY_OPTIONS,
        bed_type_options=BED_TYPE_OPTIONS,
        room_type="Standard",
        status="Active",
        price_per_night="2000.00",
        selected_amenities=["WiFi", "AC", "TV"],
        floor="1",
        bed_type="Queen",
        weekend_multiplier="1.00",
        seasonal_multiplier="1.00",
    )


@manager_bp.route("/rooms/<int:id>/edit", methods=["GET", "POST"])
@manager_required
def edit_room(id):
    room = get_room_by_id(id)
    if not room:
        flash("Room not found.", "error")
        return redirect(url_for("manager.rooms")), 302

    gallery = get_room_images(id)

    if request.method == "POST":
        room_number = request.form.get("room_number", "").strip()
        room_type = request.form.get("room_type", "").strip()
        capacity = request.form.get("capacity", "").strip()
        status = request.form.get("status", "").strip()
        price_per_night = request.form.get("price_per_night", "").strip()
        description = request.form.get("description", None)
        amenities = request.form.getlist("amenities") if "amenities_submitted" in request.form else None
        floor = request.form.get("floor", None)
        bed_type = request.form.get("bed_type", None)
        weekend_multiplier = request.form.get("weekend_multiplier", None)
        seasonal_multiplier = request.form.get("seasonal_multiplier", None)

        errors = validate_room_form(
            room_number,
            room_type,
            capacity,
            status,
            price_per_night=price_per_night if price_per_night else None,
        )
        if errors:
            for err in errors:
                flash(err, "error")
            return render_template(
                "manager_edit_room.html",
                room=room,
                gallery=gallery,
                room_types=ROOM_TYPES,
                status_options=ROOM_STATUS_OPTIONS,
                amenity_options=AMENITY_OPTIONS,
                bed_type_options=BED_TYPE_OPTIONS,
                room_number=room_number,
                room_type=room_type,
                capacity=capacity,
                form_status=status,
                price_per_night=price_per_night,
            ), 200

        existing = get_room_by_number(room_number)
        if existing and existing["id"] != id:
            flash("Room number already exists.", "error")
            return render_template(
                "manager_edit_room.html",
                room=room,
                gallery=gallery,
                room_types=ROOM_TYPES,
                status_options=ROOM_STATUS_OPTIONS,
                amenity_options=AMENITY_OPTIONS,
                bed_type_options=BED_TYPE_OPTIONS,
                room_number=room_number,
                room_type=room_type,
                capacity=capacity,
                form_status=status,
                price_per_night=price_per_night,
            ), 200

        single_uploads = request.files.getlist("room_image")
        multi_uploads = request.files.getlist("room_images")
        has_single = any(f and f.filename and f.filename.strip() for f in single_uploads)
        has_multi = any(f and f.filename and f.filename.strip() for f in multi_uploads)

        if has_single and not has_multi and len(gallery) <= 1:
            saved_filenames, img_error = validate_and_save_multiple_images(single_uploads, existing_count=0)
            if img_error:
                flash(img_error, "error")
                return render_template(
                    "manager_edit_room.html",
                    room=room,
                    gallery=gallery,
                    room_types=ROOM_TYPES,
                    status_options=ROOM_STATUS_OPTIONS,
                    amenity_options=AMENITY_OPTIONS,
                    bed_type_options=BED_TYPE_OPTIONS,
                    room_number=room_number,
                    room_type=room_type,
                    capacity=capacity,
                    form_status=status,
                    price_per_night=price_per_night,
                ), 200

            old_filename = room.get("image_filename")
            update_room_record(
                id,
                room_number,
                room_type,
                capacity,
                status,
                price_per_night=price_per_night if price_per_night else None,
                image_filename=saved_filenames[0],
                replace_image=True,
                description=description,
                amenities=amenities,
                floor=floor,
                bed_type=bed_type,
                weekend_multiplier=weekend_multiplier,
                seasonal_multiplier=seasonal_multiplier,
            )
            if gallery:
                delete_room_image_record(id, gallery[0]["id"])
            add_room_images(id, saved_filenames, set_first_as_cover=True)
            if old_filename:
                delete_room_image_file(old_filename)
        else:
            all_uploads = multi_uploads + single_uploads
            saved_filenames, img_error = validate_and_save_multiple_images(
                all_uploads, existing_count=len(gallery)
            )
            if img_error:
                flash(img_error, "error")
                return render_template(
                    "manager_edit_room.html",
                    room=room,
                    gallery=gallery,
                    room_types=ROOM_TYPES,
                    status_options=ROOM_STATUS_OPTIONS,
                    amenity_options=AMENITY_OPTIONS,
                    bed_type_options=BED_TYPE_OPTIONS,
                    room_number=room_number,
                    room_type=room_type,
                    capacity=capacity,
                    form_status=status,
                    price_per_night=price_per_night,
                ), 200

            update_room_record(
                id,
                room_number,
                room_type,
                capacity,
                status,
                price_per_night=price_per_night if price_per_night else None,
                description=description,
                amenities=amenities,
                floor=floor,
                bed_type=bed_type,
                weekend_multiplier=weekend_multiplier,
                seasonal_multiplier=seasonal_multiplier,
            )
            if saved_filenames:
                add_room_images(id, saved_filenames, set_first_as_cover=(len(gallery) == 0))

        log_audit("room_update", entity="room", entity_id=id, details=f"Updated Room {room_number} ({room_type})")
        flash("Room updated successfully.", "success")
        return redirect(url_for("manager.rooms")), 302

    return render_template(
        "manager_edit_room.html",
        room=room,
        gallery=gallery,
        room_types=ROOM_TYPES,
        status_options=ROOM_STATUS_OPTIONS,
        amenity_options=AMENITY_OPTIONS,
        bed_type_options=BED_TYPE_OPTIONS,
        room_number=room["room_number"],
        room_type=room["room_type"],
        capacity=room["capacity"],
        form_status=room["form_status"],
        price_per_night=f"{room['price_per_night']:.2f}",
    )


@manager_bp.route("/rooms/<int:id>/images/<int:image_id>/cover", methods=["POST"])
@manager_required
def set_room_image_cover(id, image_id):
    if set_room_cover_image(id, image_id):
        flash("Cover photo updated.", "success")
    else:
        flash("Photo not found.", "error")
    return redirect(url_for("manager.edit_room", id=id))


@manager_bp.route("/rooms/<int:id>/images/<int:image_id>/move/<string:direction>", methods=["POST"])
@manager_required
def move_room_image(id, image_id, direction):
    if direction in ("up", "down") and reorder_room_image(id, image_id, direction):
        flash("Gallery order updated.", "success")
    return redirect(url_for("manager.edit_room", id=id))


@manager_bp.route("/rooms/<int:id>/images/<int:image_id>/delete", methods=["POST"])
@manager_required
def delete_room_image(id, image_id):
    if delete_room_image_record(id, image_id):
        flash("Photo removed.", "success")
    else:
        flash("Photo not found.", "error")
    return redirect(url_for("manager.edit_room", id=id))


@manager_bp.route("/rooms/<int:id>/delete", methods=["POST"])
@manager_required
def delete_room_action(id):
    room = get_room_by_id(id)
    if not room:
        flash("Room not found.", "error")
        return redirect(url_for("manager.rooms")), 302

    count, status = delete_room(id)
    if status == "blocked":
        flash("Cannot delete room involved in an active booking request. Set status to Inactive instead.", "error")
    else:
        delete_room_image_file(room.get("image_filename"))
        log_audit("room_delete", entity="room", entity_id=id, details=f"Deleted Room {room['room_number']}")
        flash("Room deleted successfully.", "success")
    return redirect(url_for("manager.rooms")), 302


@manager_bp.route("/booking-requests", methods=["GET"])
@manager_required
def booking_requests():
    requests_list = get_all_booking_requests()
    return render_template("manager_booking_requests.html", requests=requests_list)


@manager_bp.route("/booking-requests/bulk", methods=["POST"])
@manager_required
def bulk_booking_requests():
    booking_ids = request.form.getlist("booking_ids")
    action = request.form.get("bulk_action", "")
    reason = request.form.get("bulk_reason", "").strip()
    if not booking_ids or action not in ("confirm", "reject"):
        flash("Select booking requests and an action.", "error")
        return redirect(url_for("manager.booking_requests"))

    count = bulk_process_bookings(booking_ids, action, reason=reason)
    log_audit("booking_bulk", entity="booking", details=f"Bulk {action} applied to {count} booking(s)")
    flash(f"Processed {count} booking request(s).", "success")
    return redirect(url_for("manager.booking_requests"))


@manager_bp.route("/booking-requests/<int:booking_id>/confirm", methods=["POST"])
@manager_required
def confirm_booking(booking_id):
    success, reason = confirm_booking_request(booking_id)
    if success:
        log_audit("booking_confirm", entity="booking", entity_id=booking_id, details="Confirmed booking request")
        flash("Booking request confirmed.", "success")
    else:
        if reason == "completed":
            flash("Completed bookings cannot be modified.", "error")
        else:
            flash("This booking can no longer be modified.", "error")
    return redirect(url_for("manager.booking_requests"))


@manager_bp.route("/booking-requests/<int:booking_id>/reject", methods=["POST"])
@manager_required
def reject_booking(booking_id):
    rej_reason = request.form.get("rejection_reason", "").strip()
    success, reason = reject_booking_request(booking_id, reason=rej_reason)
    if success:
        log_audit("booking_reject", entity="booking", entity_id=booking_id, details=f"Rejected booking ({rej_reason or 'no reason'})")
        flash("Booking request rejected.", "success")
    else:
        if reason == "completed":
            flash("Completed bookings cannot be modified.", "error")
        else:
            flash("This booking can no longer be modified.", "error")
    return redirect(url_for("manager.booking_requests"))


@manager_bp.route("/booking-processing", methods=["GET"])
@manager_required
def booking_processing():
    confirmed_bookings = get_confirmed_booking_requests()
    return render_template("manager_booking_processing.html", confirmed_bookings=confirmed_bookings)


@manager_bp.route("/booking-processing/<int:booking_id>/checkout", methods=["POST"])
@manager_required
def checkout_booking(booking_id):
    success, reason = process_booking_checkout(booking_id)
    if success:
        log_audit("booking_checkout", entity="booking", entity_id=booking_id, details="Processed check-out")
        flash("Check-out processed successfully.", "success")
    else:
        flash("Could not process check-out.", "error")
    return redirect(url_for("manager.booking_processing"))


@manager_bp.route("/history", methods=["GET"])
@manager_required
def history():
    date_filter = request.args.get("date", "").strip() or None
    status_filter = request.args.get("status", "all").strip()
    page = request.args.get("page", 1)

    history_rows = get_manager_booking_history(date_filter=date_filter, status_filter=status_filter)
    paged = paginate_items(history_rows, page=page, per_page=15)
    return render_template(
        "manager_history.html",
        history_rows=paged["items"],
        pagination=paged,
        selected_date=date_filter or "",
        selected_status=status_filter,
        status_options=HISTORY_STATUS_OPTIONS,
    )


@manager_bp.route("/history/export", methods=["GET"])
@manager_required
def export_history_csv():
    """Export filtered booking/revenue history as CSV."""
    date_filter = request.args.get("date", "").strip() or None
    status_filter = request.args.get("status", "all").strip()
    rows = get_manager_booking_history(date_filter=date_filter, status_filter=status_filter)

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Booking Code", "Room Number", "Room Type", "Guest", "Check-In", "Check-Out", "Nights", "Subtotal", "GST (18%)", "Total Cost", "Payment Status", "Status"])
    for h in rows:
        writer.writerow([
            h["booking_code"],
            h["room_number"],
            h["room_type"],
            h["guest_name"],
            h["booking_date_display"],
            h["check_out_date_display"],
            h["nights"],
            f"{h['subtotal']:.2f}",
            f"{h['gst_amount']:.2f}",
            f"{h['total_cost']:.2f}",
            h["payment_status"],
            h["status_label"],
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=hotel_booking_history.csv"},
    )


@manager_bp.route("/history/report", methods=["GET"])
@manager_required
def printable_report():
    date_filter = request.args.get("date", "").strip() or None
    status_filter = request.args.get("status", "all").strip()
    rows = get_manager_booking_history(date_filter=date_filter, status_filter=status_filter)
    total_rev = sum(h["total_cost"] for h in rows if h["status"] in ("Confirmed", "Approved", "Completed"))
    return render_template(
        "manager_report.html",
        history_rows=rows,
        total_revenue=round(total_rev, 2),
        selected_date=date_filter or "All Dates",
        selected_status=status_filter,
    )


@manager_bp.route("/calendar", methods=["GET"])
@manager_required
def calendar_view():
    month_param = request.args.get("month", "").strip()
    year, month = None, None
    if "-" in month_param:
        parts = month_param.split("-")
        try:
            year = int(parts[0])
            month = int(parts[1])
        except (ValueError, IndexError):
            year, month = None, None
    cal = get_availability_calendar(year=year, month=month)
    return render_template("manager_calendar.html", cal=cal)


@manager_bp.route("/guests", methods=["GET"])
@manager_required
def guests():
    search = request.args.get("q", "").strip()
    guest_list = get_all_guests(search=search)
    return render_template("manager_guests.html", guests=guest_list, search_q=search)


@manager_bp.route("/guests/<int:guest_id>", methods=["GET"])
@manager_required
def guest_detail(guest_id):
    guest = get_user_by_id(guest_id)
    if not guest or guest["role"] != "Guest":
        flash("Guest account not found.", "error")
        return redirect(url_for("manager.guests"))
    from models.guest_model import get_guest_booking_requests
    bookings = get_guest_booking_requests(guest_id)
    return render_template("manager_guest_detail.html", guest=guest, bookings=bookings)


@manager_bp.route("/guests/<int:guest_id>/toggle-active", methods=["POST"])
@manager_required
def toggle_guest_active(guest_id):
    new_state = toggle_user_active(guest_id)
    if new_state is None:
        flash("Guest account not found.", "error")
    else:
        log_audit("guest_status_toggle", entity="user", entity_id=guest_id, details=f"Set active={new_state}")
        flash("Guest account activated." if new_state else "Guest account deactivated.", "success")
    return redirect(request.referrer or url_for("manager.guests"))


@manager_bp.route("/reviews", methods=["GET"])
@manager_required
def reviews():
    all_reviews = get_all_reviews_for_manager()
    return render_template("manager_reviews.html", reviews=all_reviews)


@manager_bp.route("/reviews/<int:review_id>/delete", methods=["POST"])
@manager_required
def delete_review_action(review_id):
    delete_review(review_id)
    log_audit("review_delete", entity="review", entity_id=review_id, details="Manager removed review")
    flash("Review deleted.", "success")
    return redirect(request.referrer or url_for("manager.reviews"))


@manager_bp.route("/search", methods=["GET"])
@manager_required
def global_search():
    q = request.args.get("q", "").strip()
    results = global_manager_search(q)
    return render_template("manager_search.html", query=q, results=results)


@manager_bp.route("/audit-logs", methods=["GET"])
@manager_required
def audit_logs():
    action_filter = request.args.get("action", "all").strip()
    entity_filter = request.args.get("entity", "all").strip()
    search = request.args.get("q", "").strip()
    logs = get_audit_logs(action_filter=action_filter, entity_filter=entity_filter, search=search)
    action_opts, entity_opts = get_audit_filter_options()
    return render_template(
        "manager_audit_logs.html",
        logs=logs,
        action_options=action_opts,
        entity_options=entity_opts,
        selected_action=action_filter,
        selected_entity=entity_filter,
        search_q=search,
    )
