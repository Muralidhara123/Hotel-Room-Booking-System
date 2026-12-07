import hashlib
import hmac
import math
import os
import random
import secrets
import time
from io import BytesIO

from flask import Blueprint, Response, current_app, jsonify, request, session
from PIL import Image, ImageDraw, ImageFilter, ImageFont

captcha_bp = Blueprint("captcha", __name__)

# Exclude ambiguous characters: 0, O, 1, I, l
CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CAPTCHA_EXPIRY_SECONDS = 180  # 3 minutes
BRUTE_FORCE_WINDOW_SECONDS = 600  # 10 minutes
BRUTE_FORCE_MAX_FAILURES = 5
BRUTE_FORCE_LOCKOUT_SECONDS = 60  # countdown after 5 failures

# In-memory IP tracker: {ip_str: [timestamp, ...]}
_FAILED_LOGINS_BY_IP = {}


def is_captcha_ui_enabled():
    """Return True if captcha UI should be displayed based on CAPTCHA_ENABLED config/env."""
    val = current_app.config.get("CAPTCHA_ENABLED")
    if val is None:
        val = os.getenv("CAPTCHA_ENABLED", "true")
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def should_enforce_captcha():
    """
    Determine whether captcha validation should be enforced on this request.
    Skips validation when app.config['TESTING'] is True or CAPTCHA_ENABLED=false,
    unless app.config['FORCE_CAPTCHA'] is explicitly True.
    """
    if current_app.config.get("FORCE_CAPTCHA"):
        return True
    if current_app.config.get("TESTING"):
        return False
    return is_captcha_ui_enabled()


def _hash_answer(salt, answer):
    """Compute a salted SHA-256 hash of the normalized captcha answer."""
    secret = str(current_app.config.get("SECRET_KEY", "captcha-secret"))
    payload = f"{salt}:{secret}:{answer.strip().lower()}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _load_captcha_font(size=30):
    """Try loading a system TTF font, falling back to Pillow's default font."""
    font_candidates = [
        "arial.ttf",
        "DejaVuSans-Bold.ttf",
        "segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in font_candidates:
        try:
            return ImageFont.truetype(path, size)
        except (OSError, IOError):
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def generate_captcha_image(text):
    """
    Render a distorted 5-6 character captcha PNG with noise lines, dots,
    and per-character rotation/offset.
    """
    width, height = 210, 68
    bg_color = (250, 247, 242)
    image = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(image)

    for _ in range(7):
        x1, y1 = random.randint(0, width), random.randint(0, height)
        x2, y2 = random.randint(0, width), random.randint(0, height)
        line_color = (
            random.randint(175, 220),
            random.randint(155, 195),
            random.randint(155, 195),
        )
        draw.line([(x1, y1), (x2, y2)], fill=line_color, width=random.randint(1, 2))

    for _ in range(160):
        dx, dy = random.randint(0, width - 1), random.randint(0, height - 1)
        dot_color = (
            random.randint(145, 205),
            random.randint(120, 180),
            random.randint(120, 180),
        )
        draw.point((dx, dy), fill=dot_color)

    font = _load_captcha_font(size=30)
    char_step = (width - 28) // max(len(text), 1)

    for idx, ch in enumerate(text):
        char_img = Image.new("RGBA", (42, 52), (0, 0, 0, 0))
        char_draw = ImageDraw.Draw(char_img)
        text_color = (
            random.randint(105, 155),
            random.randint(20, 48),
            random.randint(32, 65),
        )
        char_draw.text((8, 6), ch, font=font, fill=text_color)

        angle = random.randint(-20, 20)
        rotated = char_img.rotate(angle, resample=Image.BICUBIC, expand=True)

        x_pos = 12 + idx * char_step + random.randint(-3, 4)
        y_pos = random.randint(4, 14)
        image.paste(rotated, (x_pos, y_pos), rotated)

    distorted = Image.new("RGB", (width, height), bg_color)
    src_px = image.load()
    dst_px = distorted.load()
    amplitude = random.uniform(1.5, 2.8)
    period = random.uniform(22.0, 34.0)
    phase = random.uniform(0, 3.14)

    for y in range(height):
        shift = int(amplitude * math.sin(y / period * 2 * math.pi + phase))
        for x in range(width):
            sx = min(max(x + shift, 0), width - 1)
            dst_px[x, y] = src_px[sx, y]

    fg_draw = ImageDraw.Draw(distorted)
    fg_draw.arc(
        [random.randint(0, 30), random.randint(10, 25), width - 10, height - 5],
        start=random.randint(0, 40),
        end=random.randint(140, 200),
        fill=(185, 145, 45),
        width=1,
    )
    distorted = distorted.filter(ImageFilter.SMOOTH_MORE)

    buf = BytesIO()
    distorted.save(buf, format="PNG")
    buf.seek(0)
    return buf


def _store_captcha_answer(answer):
    salt = secrets.token_hex(16)
    session["captcha_data"] = {
        "salt": salt,
        "hash": _hash_answer(salt, str(answer)),
        "ts": time.time(),
    }
    session.modified = True


def issue_new_captcha():
    """Generate a new image captcha answer, store only its salted hash + timestamp in session, and return PNG buffer."""
    length = secrets.choice([5, 6])
    answer = "".join(secrets.choice(CAPTCHA_ALPHABET) for _ in range(length))
    _store_captcha_answer(answer)
    return generate_captcha_image(answer)


def issue_math_captcha():
    """
    Generate an accessible arithmetic captcha ('What is A + B?' or 'A - B?'),
    store its salted hash in session, and return the question string.
    """
    a = secrets.randbelow(18) + 2
    b = secrets.randbelow(12) + 1
    if secrets.choice([True, False]):
        question = f"What is {a} + {b}?"
        answer = str(a + b)
    else:
        if a < b:
            a, b = b, a
        question = f"What is {a} - {b}?"
        answer = str(a - b)
    _store_captcha_answer(answer)
    return question


def validate_captcha_submission(submitted_text):
    """
    Validate submitted captcha answer.
    Always single-use: invalidates any stored captcha on every attempt.
    Returns (is_valid, error_message).
    """
    captcha_data = session.pop("captcha_data", None)
    session.modified = True

    cleaned = (submitted_text or "").strip()
    if not cleaned:
        return False, "Captcha is required."

    if not captcha_data:
        return False, "Captcha expired. Please try again."

    issued_ts = captcha_data.get("ts", 0)
    if (time.time() - issued_ts) > CAPTCHA_EXPIRY_SECONDS:
        return False, "Captcha expired. Please try again."

    expected_hash = captcha_data.get("hash", "")
    salt = captcha_data.get("salt", "")
    actual_hash = _hash_answer(salt, cleaned)

    if not hmac.compare_digest(actual_hash, expected_hash):
        return False, "Incorrect captcha. Please try again."

    return True, None


def _get_client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def _prune_timestamps(timestamps, now):
    cutoff = now - BRUTE_FORCE_WINDOW_SECONDS
    return [ts for ts in timestamps if ts >= cutoff]


def get_lockout_remaining_seconds():
    """
    Return remaining lockout seconds (>0) if session or IP has >= 5 failed logins in the last 10 minutes
    and the temporary lockout cooldown is active; otherwise 0.
    """
    now = time.time()
    sess_attempts = _prune_timestamps(session.get("failed_login_attempts", []), now)
    session["failed_login_attempts"] = sess_attempts

    ip = _get_client_ip()
    ip_attempts = _prune_timestamps(_FAILED_LOGINS_BY_IP.get(ip, []), now)
    _FAILED_LOGINS_BY_IP[ip] = ip_attempts

    latest = 0.0
    if len(sess_attempts) >= BRUTE_FORCE_MAX_FAILURES:
        latest = max(latest, sess_attempts[-1])
    if len(ip_attempts) >= BRUTE_FORCE_MAX_FAILURES:
        latest = max(latest, ip_attempts[-1])

    if latest == 0.0:
        return 0

    elapsed = now - latest
    if elapsed < BRUTE_FORCE_LOCKOUT_SECONDS:
        return max(1, int(math.ceil(BRUTE_FORCE_LOCKOUT_SECONDS - elapsed)))
    return 0


def is_login_rate_limited():
    """Return True when temporary login lockout is active."""
    return get_lockout_remaining_seconds() > 0


def record_failed_login():
    """Record a failed login timestamp for the current session and IP."""
    now = time.time()
    sess_attempts = _prune_timestamps(session.get("failed_login_attempts", []), now)
    sess_attempts.append(now)
    session["failed_login_attempts"] = sess_attempts

    ip = _get_client_ip()
    ip_attempts = _prune_timestamps(_FAILED_LOGINS_BY_IP.get(ip, []), now)
    ip_attempts.append(now)
    _FAILED_LOGINS_BY_IP[ip] = ip_attempts
    session.modified = True


def clear_failed_logins():
    """Clear failed login tracking after a successful login."""
    session.pop("failed_login_attempts", None)
    ip = _get_client_ip()
    _FAILED_LOGINS_BY_IP.pop(ip, None)
    session.modified = True


def reset_brute_force_tracker():
    """Reset in-memory IP brute-force state (intended for tests)."""
    _FAILED_LOGINS_BY_IP.clear()


@captcha_bp.route("/captcha", methods=["GET"])
def get_captcha():
    """Serve a freshly generated PNG captcha image with no-cache headers."""
    img_buf = issue_new_captcha()
    resp = Response(img_buf.getvalue(), mimetype="image/png")
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@captcha_bp.route("/captcha/math", methods=["GET"])
def get_math_captcha():
    """Serve an accessible arithmetic captcha challenge with no-cache headers."""
    question = issue_math_captcha()
    resp = jsonify({"question": question})
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp
