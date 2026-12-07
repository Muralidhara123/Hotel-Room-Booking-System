import os
import uuid
from io import BytesIO
from flask import current_app
from PIL import Image
from werkzeug.utils import secure_filename

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_PIL_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_IMAGES_PER_ROOM = 6

PLACEHOLDER_BY_TYPE = {
    "Standard": "img/placeholders/standard.svg",
    "Deluxe": "img/placeholders/deluxe.svg",
    "Suite": "img/placeholders/suite.svg",
    "Family": "img/placeholders/family.svg",
    "Presidential": "img/placeholders/presidential.svg",
}


def get_avatar_upload_dir():
    """Return the absolute path to static/uploads/avatars and ensure it exists."""
    upload_dir = os.path.join(current_app.root_path, "static", "uploads", "avatars")
    os.makedirs(upload_dir, exist_ok=True)
    return upload_dir


def resolve_avatar_url(avatar_filename):
    if avatar_filename:
        cleaned = str(avatar_filename).strip().replace("\\", "/")
        return f"uploads/avatars/{cleaned}"
    return None


def delete_avatar_file(avatar_filename):
    if not avatar_filename or "/" in str(avatar_filename):
        return
    target_dir = os.path.abspath(get_avatar_upload_dir())
    candidate = os.path.abspath(os.path.join(target_dir, str(avatar_filename).strip()))
    if candidate.startswith(target_dir + os.sep) and os.path.isfile(candidate):
        try:
            os.remove(candidate)
        except OSError:
            pass


def get_room_upload_dir():
    """Return the absolute path to static/uploads/rooms and ensure it exists."""
    upload_dir = os.path.join(current_app.root_path, "static", "uploads", "rooms")
    os.makedirs(upload_dir, exist_ok=True)
    return upload_dir


def resolve_room_image_url(image_filename, room_type):
    """
    Return the static-relative path for a room image or its type-based local placeholder.
    """
    if image_filename:
        cleaned = str(image_filename).strip().replace("\\", "/")
        if cleaned.startswith(("placeholders/", "rooms/", "hero/", "amenities/")):
            return f"img/{cleaned}"
        return f"uploads/rooms/{cleaned}"
    return PLACEHOLDER_BY_TYPE.get(room_type, "img/placeholders/standard.svg")


def resolve_room_thumb_url(image_filename, room_type):
    """
    Return thumbnail path for local static room photos if available, otherwise full image URL.
    """
    if image_filename:
        cleaned = str(image_filename).strip().replace("\\", "/")
        if cleaned.startswith("rooms/"):
            fname = os.path.basename(cleaned)
            thumb_rel = f"img/rooms/thumbs/{fname}"
            try:
                thumb_abs = os.path.join(current_app.root_path, "static", thumb_rel)
                if os.path.isfile(thumb_abs):
                    return thumb_rel
            except RuntimeError:
                pass
            return f"img/{cleaned}"
    return resolve_room_image_url(image_filename, room_type)


def validate_and_save_room_image(file_storage, upload_dir=None):
    """
    Validate an optional uploaded FileStorage object and save it under a UUID filename.
    Returns (saved_filename, error_message).
    """
    if not file_storage or not getattr(file_storage, "filename", None):
        return None, None

    raw_name = str(file_storage.filename).strip()
    if not raw_name:
        return None, None

    safe_original = secure_filename(raw_name)
    _, ext = os.path.splitext(safe_original)
    ext_lower = ext.lower()
    if ext_lower not in ALLOWED_IMAGE_EXTENSIONS:
        return None, "Invalid image type. Allowed formats: jpg, jpeg, png, webp."

    data = file_storage.read()
    if not data:
        return None, "Uploaded image file is empty."

    if len(data) > MAX_IMAGE_BYTES:
        return None, "Uploaded image is too large. Maximum allowed size is 2 MB."

    try:
        with Image.open(BytesIO(data)) as img:
            img.verify()
            img_format = img.format
        if img_format not in ALLOWED_PIL_FORMATS:
            return None, "Invalid image content. Allowed formats: jpg, jpeg, png, webp."
    except Exception:
        return None, "Uploaded file is not a valid image."

    safe_ext = secure_filename(ext_lower.lstrip(".")).lower()
    if not safe_ext:
        return None, "Invalid image extension."

    target_dir = upload_dir or get_room_upload_dir()
    os.makedirs(target_dir, exist_ok=True)

    new_filename = f"{uuid.uuid4().hex}.{safe_ext}"
    dest_path = os.path.join(target_dir, new_filename)
    with open(dest_path, "wb") as f:
        f.write(data)

    return new_filename, None


def validate_and_save_multiple_images(file_storages, existing_count=0, max_images=MAX_IMAGES_PER_ROOM, upload_dir=None):
    """
    Validate and save multiple optional room images.
    Enforces max_images total per room. Rolls back saved batch on any validation error.
    Returns (saved_filenames_list, error_message_or_none).
    """
    non_empty = [f for f in (file_storages or []) if f and getattr(f, "filename", "") and f.filename.strip()]
    if not non_empty:
        return [], None

    if existing_count + len(non_empty) > max_images:
        return [], f"A room can have at most {max_images} photos."

    saved = []
    for f in non_empty:
        fn, err = validate_and_save_room_image(f, upload_dir=upload_dir)
        if err:
            for s in saved:
                delete_room_image_file(s, upload_dir=upload_dir)
            return [], err
        if fn:
            saved.append(fn)
    return saved, None


def delete_room_image_file(image_filename, upload_dir=None):
    """
    Safely delete an uploaded room image file from static/uploads/rooms.
    Ignores None, empty values, or shared static img references.
    """
    if not image_filename:
        return
    cleaned = str(image_filename).strip().replace("\\", "/")
    if not cleaned or cleaned.startswith(("placeholders/", "rooms/", "hero/", "amenities/")) or "/" in cleaned:
        return

    target_dir = os.path.abspath(upload_dir or get_room_upload_dir())
    candidate = os.path.abspath(os.path.join(target_dir, cleaned))
    if not candidate.startswith(target_dir + os.sep):
        return

    if os.path.isfile(candidate):
        try:
            os.remove(candidate)
        except OSError:
            pass
