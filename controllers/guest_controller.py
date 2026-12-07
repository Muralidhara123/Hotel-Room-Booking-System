from datetime import date, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_file, jsonify
from controllers.auth_helpers import guest_required
from models.room_model import (
    AMENITY_OPTIONS,
    ROOM_TYPES,
    AVAILABILITY_FILTER_OPTIONS,
    get_room_by_id,
    get_room_images,
)
from models.guest_model import (
    get_browse_room_records,
    get_rooms_for_booking_select,
    get_guest_requested_room_ids,
    validate_booking_request_form,
    insert_booking_request,
    cancel_booking_request,
    get_booking_for_payment,
    record_demo_payment,
    get_guest_booking_requests,
)
from models.history_model import (
    HISTORY_STATUS_OPTIONS,
    get_guest_booking_history,
    get_booking_invoice_data,
)
from models.billing_model import ADDON_CATALOG, generate_invoice_pdf
from models.audit_model import log_audit
from models.pagination import paginate_items
from models.social_model import (
    add_review,
    create_notification,
    get_guest_wishlist_ids,
    get_room_reviews,
    get_user_notifications,
    get_wishlist_rooms,
    mark_all_notifications_read,
    mark_notification_read,
    toggle_wishlist,
)
from models.user_model import (
    change_user_password,
    get_user_by_id,
    update_user_avatar,
    update_user_profile,
)
from models.image_helper import (
    delete_avatar_file,
    get_avatar_upload_dir,
    resolve_avatar_url,
    validate_and_save_room_image,
)

guest_bp = Blueprint("guest", __name__, url_prefix="/guest")


@guest_bp.route("/rooms", methods=["GET"])
@guest_required
def rooms():
    user_id = session.get("user_id")
    search_room_number = request.args.get("search_room_number", "")
    search_room_type = request.args.get("search_room_type", "")
    text_query = request.args.get("q", "")
    room_type = request.args.get("room_type", "all")
    availability = request.args.get("availability", "all")
    min_capacity = request.args.get("min_capacity", "")
    max_price = request.args.get("max_price", "")
    amenity = request.args.get("amenity", "all")
    check_in = request.args.get("check_in", "")
    check_out = request.args.get("check_out", "")
    sort_by = request.args.get("sort", "default")
    page = request.args.get("page", 1)

    browse_rooms = get_browse_room_records(
        guest_id=user_id,
        room_number_search=search_room_number,
        room_type_search=search_room_type,
        type_filter=room_type,
        availability_filter=availability,
        min_capacity=min_capacity,
        max_price=max_price,
        amenity=amenity,
        check_in=check_in,
        check_out=check_out,
        sort_by=sort_by,
        text_query=text_query,
    )
    paged = paginate_items(browse_rooms, page=page, per_page=9)

    return render_template(
        "guest_rooms.html",
        rooms=paged["items"],
        pagination=paged,
        room_types=ROOM_TYPES,
        amenity_options=AMENITY_OPTIONS,
        availability_options=AVAILABILITY_FILTER_OPTIONS,
        search_room_number=search_room_number,
        search_room_type=search_room_type,
        text_query=text_query,
        selected_room_type=room_type,
        selected_availability=availability,
        min_capacity=min_capacity,
        max_price=max_price,
        selected_amenity=amenity,
        check_in=check_in,
        check_out=check_out,
        selected_sort=sort_by,
    )


@guest_bp.route("/rooms/<int:room_id>", methods=["GET"])
@guest_required
def room_detail(room_id):
    user_id = session.get("user_id")
    room = get_room_by_id(room_id)
    if not room:
        flash("Room not found.", "error")
        return redirect(url_for("guest.rooms"))

    gallery = get_room_images(room_id)
    if not gallery:
        gallery = [{"id": 0, "url": room["image_url"], "thumb_url": room["thumb_url"], "is_cover": True}]

    booked_ids = get_guest_requested_room_ids(user_id)
    wishlist_ids = get_guest_wishlist_ids(user_id)
    is_booked = room_id in booked_ids
    can_book = (room["status"] == "Available") and (not is_booked)
    reviews = get_room_reviews(room_id)
    today_str = date.today().strftime("%Y-%m-%d")
    tomorrow_str = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")

    return render_template(
        "guest_room_detail.html",
        room=room,
        gallery=gallery,
        reviews=reviews,
        is_wishlisted=room_id in wishlist_ids,
        is_booked=is_booked,
        can_book=can_book,
        today_str=today_str,
        tomorrow_str=tomorrow_str,
    )


@guest_bp.route("/rooms/book", methods=["GET", "POST"])
@guest_required
def book_room():
    user_id = session.get("user_id")
    room_options = get_rooms_for_booking_select(user_id)
    today_str = date.today().strftime("%Y-%m-%d")
    tomorrow_str = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")

    if request.method == "POST":
        room_id = request.form.get("room_id", "").strip()
        booking_purpose = request.form.get("booking_purpose", "").strip()
        booking_date = request.form.get("booking_date", "").strip() or None
        check_out_target_date = request.form.get("check_out_target_date", "").strip() or None
        addons = request.form.getlist("addons")
        special_requests = request.form.get("special_requests", "").strip()

        errors = validate_booking_request_form(
            user_id,
            room_id,
            booking_purpose,
            booking_date=booking_date,
            check_out_target_date=check_out_target_date,
        )
        if errors:
            for err in errors:
                flash(err, "error")
            return render_template(
                "guest_booking_request.html",
                room_options=room_options,
                addon_catalog=ADDON_CATALOG,
                selected_addons=addons,
                special_requests=special_requests,
                selected_room_id=room_id,
                booking_purpose=booking_purpose,
                booking_date=booking_date or today_str,
                check_out_target_date=check_out_target_date or tomorrow_str,
            ), 400

        new_bid = insert_booking_request(
            user_id,
            room_id,
            booking_purpose,
            booking_date=booking_date,
            check_out_target_date=check_out_target_date,
            addons=addons,
            special_requests=special_requests,
        )
        log_audit("booking_create", entity="booking", entity_id=new_bid, details=f"Guest {user_id} requested room {room_id}")
        flash("Booking request submitted successfully.", "success")
        return redirect(url_for("guest.bookings")), 302

    preselected_room_id = request.args.get("room_id", "")
    return render_template(
        "guest_booking_request.html",
        room_options=room_options,
        addon_catalog=ADDON_CATALOG,
        selected_addons=[],
        special_requests="",
        selected_room_id=preselected_room_id,
        booking_purpose="",
        booking_date=today_str,
        check_out_target_date=tomorrow_str,
    )


@guest_bp.route("/bookings", methods=["GET"])
@guest_required
def bookings():
    user_id = session.get("user_id")
    guest_bookings = get_guest_booking_requests(user_id)
    return render_template("guest_bookings.html", bookings=guest_bookings)


@guest_bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@guest_required
def cancel_booking(booking_id):
    user_id = session.get("user_id")
    ok, msg = cancel_booking_request(booking_id, user_id)
    if ok:
        log_audit("booking_cancel", entity="booking", entity_id=booking_id, details="Guest cancelled pending booking")
        create_notification(
            user_id,
            f"Booking Cancelled - BKG-{booking_id:03d}",
            "Your pending booking request has been cancelled.",
            link="/guest/history",
        )
        flash(msg, "success")
    else:
        flash(msg, "error")
    return redirect(url_for("guest.bookings"))


@guest_bp.route("/bookings/<int:booking_id>/pay", methods=["GET", "POST"])
@guest_required
def pay_booking(booking_id):
    user_id = session.get("user_id")
    booking = get_booking_for_payment(booking_id, user_id)
    if not booking:
        flash("Booking not found.", "error")
        return redirect(url_for("guest.bookings"))

    if request.method == "POST":
        card_number = request.form.get("demo_card_number", "")
        ok, msg = record_demo_payment(booking_id, user_id, card_number)
        if ok:
            log_audit("payment_demo", entity="booking", entity_id=booking_id, details=msg)
            create_notification(
                user_id,
                f"Payment Received - {booking['booking_code']}",
                f"{msg} Amount: ₹{booking['total_cost']:.2f}.",
                link="/guest/bookings",
            )
            flash(msg, "success")
            return redirect(url_for("guest.bookings"))
        flash(msg, "error")

    return render_template("guest_pay.html", booking=booking)


@guest_bp.route("/bookings/<int:booking_id>/review", methods=["POST"])
@guest_required
def submit_review(booking_id):
    user_id = session.get("user_id")
    rating = request.form.get("rating", "")
    comment = request.form.get("comment", "")
    ok, msg = add_review(booking_id, user_id, rating, comment)
    if ok:
        log_audit("review_create", entity="booking", entity_id=booking_id, details=f"Submitted {rating}-star review")
        flash(msg, "success")
    else:
        flash(msg, "error")
    return redirect(url_for("guest.history"))


@guest_bp.route("/wishlist", methods=["GET"])
@guest_required
def wishlist():
    user_id = session.get("user_id")
    rooms_saved = get_wishlist_rooms(user_id)
    return render_template("guest_wishlist.html", rooms=rooms_saved)


@guest_bp.route("/wishlist/<int:room_id>/toggle", methods=["POST"])
@guest_required
def toggle_room_wishlist(room_id):
    user_id = session.get("user_id")
    saved = toggle_wishlist(user_id, room_id)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
        return jsonify({"saved": saved, "room_id": room_id})
    flash("Added to favourites." if saved else "Removed from favourites.", "success")
    return redirect(request.referrer or url_for("guest.rooms"))


@guest_bp.route("/notifications", methods=["GET"])
@guest_required
def notifications():
    user_id = session.get("user_id")
    items = get_user_notifications(user_id)
    return render_template("guest_notifications.html", notifications=items)


@guest_bp.route("/notifications/<int:notification_id>/read", methods=["POST"])
@guest_required
def read_notification(notification_id):
    user_id = session.get("user_id")
    mark_notification_read(notification_id, user_id)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({"ok": True})
    return redirect(url_for("guest.notifications"))


@guest_bp.route("/notifications/read-all", methods=["POST"])
@guest_required
def read_all_notifications():
    user_id = session.get("user_id")
    mark_all_notifications_read(user_id)
    flash("All notifications marked as read.", "success")
    return redirect(url_for("guest.notifications"))


@guest_bp.route("/profile", methods=["GET", "POST"])
@guest_required
def profile():
    user_id = session.get("user_id")
    user = get_user_by_id(user_id)
    if not user:
        return redirect(url_for("auth.logout"))

    if request.method == "POST":
        action = request.form.get("action", "profile")
        if action == "password":
            cur_pw = request.form.get("current_password", "")
            new_pw = request.form.get("new_password", "")
            ok, msg = change_user_password(user_id, cur_pw, new_pw)
            if ok:
                log_audit("password_change", entity="user", entity_id=user_id, details="Guest updated password")
                flash(msg, "success")
            else:
                flash(msg, "error")
        else:
            name = request.form.get("name", "").strip()
            phone = request.form.get("phone_number", "").strip()
            if not name:
                flash("Name is required.", "error")
            else:
                avatar_file = request.files.get("avatar")
                if avatar_file and avatar_file.filename and avatar_file.filename.strip():
                    saved_av, av_err = validate_and_save_room_image(avatar_file, upload_dir=get_avatar_upload_dir())
                    if av_err:
                        flash(av_err, "error")
                        return render_template(
                            "guest_profile.html",
                            user=user,
                            avatar_url=resolve_avatar_url(user.get("avatar_filename")),
                        )
                    old_av = user.get("avatar_filename")
                    update_user_avatar(user_id, saved_av)
                    if old_av:
                        delete_avatar_file(old_av)

                update_user_profile(user_id, name, phone)
                session["user_name"] = name
                log_audit("profile_update", entity="user", entity_id=user_id, details="Updated guest profile")
                flash("Profile updated successfully.", "success")
                return redirect(url_for("guest.profile"))

        user = get_user_by_id(user_id)

    return render_template(
        "guest_profile.html",
        user=user,
        avatar_url=resolve_avatar_url(user.get("avatar_filename")),
    )


@guest_bp.route("/history", methods=["GET"])
@guest_required
def history():
    user_id = session.get("user_id")
    date_filter = request.args.get("date", "").strip() or None
    status_filter = request.args.get("status", "all").strip()

    history_rows = get_guest_booking_history(
        guest_id=user_id,
        date_filter=date_filter,
        status_filter=status_filter,
    )
    return render_template(
        "guest_history.html",
        history_rows=history_rows,
        selected_date=date_filter or "",
        selected_status=status_filter,
        status_options=HISTORY_STATUS_OPTIONS,
    )


@guest_bp.route("/history/<int:booking_id>/invoice", methods=["GET"])
@guest_required
def download_invoice(booking_id):
    user_id = session.get("user_id")
    invoice_data = get_booking_invoice_data(booking_id, guest_id=user_id)
    if not invoice_data or invoice_data["status"] in ("Rejected", "Cancelled"):
        flash("Invoice is not available for this booking.", "error")
        return redirect(url_for("guest.history"))

    pdf_buffer = generate_invoice_pdf(invoice_data)
    return send_file(
        pdf_buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{invoice_data['invoice_number']}.pdf",
    )
