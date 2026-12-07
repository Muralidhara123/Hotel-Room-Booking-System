# Hotel Room Booking System

A polished, full-stack Flask MVC web application for hotel room discovery, reservation workflows, billing/GST invoicing, analytics, and role-based hotel management (`Hotel Manager` and `Guest`).

---

## Features by Role

### Hotel Manager
- **Analytics Dashboard**: Live summary metrics, occupancy rate, confirmed revenue, top rooms, monthly bookings SVG bar chart, room-type popularity, and booking status donut chart.
- **Room & Gallery Management**: Add/Edit/Delete rooms with optional multi-image drag-and-drop uploads (up to 6 photos per room, max 2 MB each, Pillow verified, UUID filenames), cover selection, reordering, amenities multi-select, floor/bed metadata, and optional weekend/seasonal pricing multipliers, plus bulk activate/deactivate.
- **Booking Workflow & Calendar**: Confirm/reject requests (with optional rejection reason and bulk actions), process check-outs, and inspect the interactive monthly **Availability Calendar**.
- **History, Export & Reports**: Filterable history table, CSV export (`/manager/history/export`), and print-ready revenue report (`/manager/history/report`).
- **Guests, Reviews & Security Audit**: Guest directory with booking history & account activation toggle, review moderation, global search bar, and filterable **Security & Audit Logs** (`/manager/audit-logs`).

### Guest
- **Browse & Room Detail**: Search and filter by room number, keyword, type, capacity, max price, amenity, date-range availability, and sort order (9 rooms/page pagination). Full `/guest/rooms/<id>` detail page with photo gallery, keyboard-accessible lightbox, reviews, and live 18% GST price calculator.
- **Booking, Add-Ons & Conflict Prevention**: Date-overlap prevention across active bookings, optional stay add-ons (Breakfast, Airport Pickup, Extra Bed), and special requests.
- **My Bookings, Timeline & Demo Payment**: Visual stepper (`Requested -> Confirmed -> Paid -> Checked-out`), cancel pending requests, and **Demo Payment Simulation** (stores only `Paid` status + last 4 digits — never real card data).
- **History, Invoices & Reviews**: Download itemized 18% GST PDF invoices (ReportLab) and submit 1–5 star reviews after completed stays.
- **Wishlist, Notifications & Profile**: Heart toggle for favourites (`/guest/wishlist`), in-app notification bell + unread counter (`/guest/notifications`), and profile editor with avatar upload and password strength meter (`/guest/profile`).

### Security & UI
- **Self-Hosted Captcha**: Pillow PNG image captcha (`GET /captcha`) + accessible arithmetic mode (`GET /captcha/math`), salted session hashes, single-use `hmac.compare_digest` verification, 3-minute expiry, and brute-force lockout countdown after 5 failed logins in 10 minutes.
- **Hardening**: Werkzeug password hashing with silent legacy upgrade, session CSRF protection on all POST forms, security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `CSP`), `HttpOnly`/`SameSite=Lax` cookies, and custom `403`/`404`/`500` error pages.
- **Offline Maroon, Cream & Gold Design System**: Local CSS (`static/css/style.css`) + modular vanilla JS (`static/js/main.js`), responsive across mobile (360px) to wide desktop (1920px), persistent Dark Mode (`localStorage`), and zero external CDNs at runtime.

---

## Screenshots

- *Add screenshots of Login split-screen, Guest Browse Rooms / Room Detail Lightbox, Manager Analytics Dashboard, and Availability Calendar in `docs/screenshots/`.*

---

## Default Accounts

| Role | Email | Password |
|---|---|---|
| **Hotel Manager** | `admin@example.com` | `admin123` |
| **Guest** | `end_user@example.com` | `user123` |

*(Additional seeded demo guests: `ananya@example.com` / `guest123`, `rahul@example.com` / `guest123`.)*

---

## Setup & Running

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```
Dependencies: `Flask`, `Flask-SQLAlchemy`, `PyMySQL`, `python-dotenv`, `reportlab`, `Pillow`.

### 2. Configure Environment (`.env`)
Copy `.env.example` to `.env` and update secrets before running:
```bash
cp .env.example .env
```
Key variables:
- `DB_ENGINE`: `sqlite` (default zero-config local DB) or `mysql`
- `SQLITE_DB_PATH`: `database/hotel_booking.db`
- `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`: MySQL connection settings (when `DB_ENGINE=mysql`)
- `SECRET_KEY`: Random session signing key (if omitted, an ephemeral key is generated with a startup warning)
- `CAPTCHA_ENABLED`: `true` by default (automatically bypassed when `app.config["TESTING"]` is `True` or `CAPTCHA_ENABLED=false`)
- `MAX_UPLOAD_BYTES`: `2097152` (2 MB max request upload size)
- `SESSION_COOKIE_SECURE`: `false` for local HTTP, `true` in HTTPS production

### 3. Fetch Local Media Assets (One-Time Setup)
Downloads and compresses royalty-free photos into `static/img/` with 400px thumbnails and `static/img/CREDITS.md` (falls back cleanly to Pillow-generated local artwork if offline):
```bash
python scripts/fetch_photos.py
```

### 4. Initialize / Migrate Database
Idempotent setup & migration script (safe on both fresh and existing MySQL/SQLite databases without losing data):
```bash
python database/init_db.py
```

### 5. Run the Application
```bash
python app.py
```
Open:
- App / Login: [http://127.0.0.1:5001/](http://127.0.0.1:5001/)
- Health Check: [http://127.0.0.1:5001/health](http://127.0.0.1:5001/health)
- DB Test: [http://127.0.0.1:5001/test-db](http://127.0.0.1:5001/test-db)

### 6. Run the Test Suite
```bash
python test_app.py -v
```

---

## Project Structure

```text
Hotel-Room-Booking-System/
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
├── test_app.py
├── scripts/
│   └── fetch_photos.py
├── database/
│   ├── schema.sql
│   └── init_db.py
├── controllers/
│   ├── auth_controller.py
│   ├── auth_helpers.py
│   ├── captcha.py
│   ├── dashboard_controller.py
│   ├── db_controller.py
│   ├── guest_controller.py
│   ├── main_controller.py
│   ├── manager_controller.py
│   └── security_helpers.py
├── models/
│   ├── analytics_model.py
│   ├── audit_model.py
│   ├── billing_model.py
│   ├── db_helpers.py
│   ├── guest_model.py
│   ├── history_model.py
│   ├── image_helper.py
│   ├── manager_model.py
│   ├── pagination.py
│   ├── room_model.py
│   ├── social_model.py
│   └── user_model.py
├── static/
│   ├── css/style.css
│   ├── js/main.js
│   ├── img/
│   │   ├── CREDITS.md
│   │   ├── hero/
│   │   ├── rooms/
│   │   ├── amenities/
│   │   └── placeholders/
│   └── uploads/
│       ├── rooms/.gitkeep
│       └── avatars/.gitkeep
└── templates/
    ├── errors/ (403.html, 404.html, 500.html)
    ├── login.html, register.html, about.html, rooms_preview.html, photo_credits.html
    ├── guest_*.html
    └── manager_*.html
```
