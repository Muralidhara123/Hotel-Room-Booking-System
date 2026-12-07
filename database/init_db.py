import json
import logging
import os
import sqlite3
from datetime import date, timedelta
import pymysql
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv()

SAMPLE_ROOMS = [
    ("101", "Standard", 2, "Available", 2000.00, ["rooms/standard-1.jpg", "rooms/standard-2.jpg"],
     "Cozy queen room overlooking the courtyard with a dedicated workspace.", "WiFi,AC,TV", 1, "Queen", 1.00, 1.00),
    ("102", "Standard", 2, "Available", 2200.00, ["rooms/standard-2.jpg", "rooms/standard-1.jpg"],
     "Bright twin-bed accommodation ideal for business and short leisure stays.", "WiFi,AC,TV,Parking", 1, "Twin", 1.00, 1.00),
    ("103", "Standard", 1, "Available", 1800.00, ["rooms/standard-1.jpg"],
     "Quiet single retreat featuring artisanal linens and rainfall shower.", "WiFi,AC,TV", 1, "Single", 1.00, 1.00),
    ("201", "Deluxe", 2, "Available", 3500.00, ["rooms/deluxe-1.jpg", "rooms/deluxe-2.jpg"],
     "Spacious king room with plush lounge armchair and curated mini bar.", "WiFi,AC,TV,Breakfast,Mini bar", 2, "King", 1.10, 1.00),
    ("202", "Deluxe", 3, "Available", 3800.00, ["rooms/deluxe-2.jpg", "rooms/deluxe-1.jpg"],
     "Corner deluxe sanctuary bathed in natural light with private balcony.", "WiFi,AC,TV,Breakfast,Balcony,Mini bar", 2, "King", 1.10, 1.00),
    ("203", "Deluxe", 2, "Inactive", 3600.00, ["rooms/deluxe-1.jpg"],
     "Refreshed deluxe room with garden vista currently scheduled for maintenance.", "WiFi,AC,TV,Balcony", 2, "Queen", 1.00, 1.00),
    ("301", "Suite", 4, "Available", 6000.00, ["rooms/suite-1.jpg", "rooms/suite-2.jpg"],
     "Executive suite with separate parlor, marble bath, and pool access.", "WiFi,AC,TV,Breakfast,Pool access,Balcony,Mini bar,Parking", 3, "King", 1.15, 1.05),
    ("302", "Suite", 3, "Available", 6400.00, ["rooms/suite-2.jpg", "rooms/suite-1.jpg"],
     "Heritage wing suite featuring hand-crafted woodwork and deep soaking tub.", "WiFi,AC,TV,Breakfast,Pool access,Mini bar", 3, "King", 1.15, 1.00),
    ("303", "Family", 4, "Available", 4500.00, ["rooms/family-1.jpg", "rooms/family-2.jpg"],
     "Designed for families with interconnected sleeping zones and generous seating.", "WiFi,AC,TV,Breakfast,Parking", 3, "Queen + Twin", 1.05, 1.00),
    ("304", "Family", 5, "Available", 5000.00, ["rooms/family-2.jpg", "rooms/family-1.jpg"],
     "Large family suite accommodating up to five guests with complimentary breakfast.", "WiFi,AC,TV,Breakfast,Balcony,Parking", 3, "Double Queen", 1.10, 1.00),
    ("401", "Presidential", 6, "Available", 12000.00, ["rooms/presidential-1.jpg", "rooms/presidential-2.jpg"],
     "Flagship presidential suite with panoramic terrace, private dining, and butler care.", "WiFi,AC,TV,Breakfast,Pool access,Balcony,Mini bar,Parking", 4, "King + Lounge", 1.20, 1.10),
    ("402", "Presidential", 4, "Available", 11000.00, ["rooms/presidential-2.jpg", "rooms/presidential-1.jpg"],
     "Penthouse sanctuary offering private spa bath, terrace, and VIP airport lounge.", "WiFi,AC,TV,Breakfast,Pool access,Balcony,Mini bar,Parking", 4, "King", 1.20, 1.05),
]


def _seed_common(cur, placeholder):
    """Idempotently seed sample users, rooms, galleries, bookings, reviews, and notifications."""
    default_users = [
        ("Hotel Manager", "admin@example.com", "admin123", "Hotel Manager", "+91-9800000001"),
        ("Guest User", "end_user@example.com", "user123", "Guest", "+91-9800000002"),
        ("Ananya Sharma", "ananya@example.com", "guest123", "Guest", "+91-9811122233"),
        ("Rahul Verma", "rahul@example.com", "guest123", "Guest", "+91-9822233344"),
    ]
    user_ids = {}
    for name, email, password, role, phone in default_users:
        cur.execute(f"SELECT id FROM users WHERE email = {placeholder}", (email,))
        row = cur.fetchone()
        if not row:
            cur.execute(
                f"""
                INSERT INTO users (name, email, password, role, phone_number, is_active)
                VALUES ({placeholder}, {placeholder}, {placeholder}, {placeholder}, {placeholder}, 1)
                """,
                (name, email, generate_password_hash(password), role, phone),
            )
            user_ids[email] = cur.lastrowid
        else:
            user_ids[email] = row[0]

    room_ids = {}
    for (
        room_number, room_type, capacity, status, price, gallery,
        desc, amenities, floor, bed_type, wk_mult, sea_mult
    ) in SAMPLE_ROOMS:
        cover_fn = gallery[0] if gallery else None
        cur.execute(f"SELECT id, image_filename FROM rooms WHERE room_number = {placeholder}", (room_number,))
        row = cur.fetchone()
        if not row:
            cur.execute(
                f"""
                INSERT INTO rooms (
                    room_number, room_type, capacity, status, price_per_night, image_filename,
                    description, amenities, floor, bed_type, weekend_multiplier, seasonal_multiplier
                )
                VALUES ({', '.join([placeholder]*12)})
                """,
                (room_number, room_type, capacity, status, price, cover_fn, desc, amenities, floor, bed_type, wk_mult, sea_mult),
            )
            room_id = cur.lastrowid
        else:
            room_id = row[0]
            if row[1] is None or str(row[1]).startswith("placeholders/"):
                cur.execute(
                    f"""
                    UPDATE rooms
                    SET image_filename = {placeholder}, room_type = {placeholder}, price_per_night = {placeholder},
                        description = COALESCE(description, {placeholder}),
                        amenities = COALESCE(amenities, {placeholder}),
                        floor = COALESCE(floor, {placeholder}),
                        bed_type = COALESCE(bed_type, {placeholder})
                    WHERE id = {placeholder}
                    """,
                    (cover_fn, room_type, price, desc, amenities, floor, bed_type, room_id),
                )
        room_ids[room_number] = room_id

        cur.execute(f"SELECT COUNT(*) FROM room_images WHERE room_id = {placeholder}", (room_id,))
        if cur.fetchone()[0] == 0 and gallery:
            for idx, fn in enumerate(gallery):
                cur.execute(
                    f"""
                    INSERT INTO room_images (room_id, filename, is_cover, sort_order)
                    VALUES ({placeholder}, {placeholder}, {placeholder}, {placeholder})
                    """,
                    (room_id, fn, 1 if idx == 0 else 0, idx),
                )

    # Seed sample bookings only if booking_requests is currently empty
    cur.execute("SELECT COUNT(*) FROM booking_requests")
    if cur.fetchone()[0] == 0:
        today = date.today()
        g_ananya = user_ids.get("ananya@example.com")
        g_rahul = user_ids.get("rahul@example.com")
        g_main = user_ids.get("end_user@example.com")

        sample_bookings = [
            (g_ananya, room_ids["201"], (today - timedelta(days=25)).strftime("%Y-%m-%d"),
             (today - timedelta(days=22)).strftime("%Y-%m-%d"), "Completed", "Anniversary getaway",
             "Paid", "4242", (today - timedelta(days=24)).strftime("%Y-%m-%d 14:30:00"),
             json.dumps(["breakfast"]), 500.00, "Rose petals if possible", None),
            (g_rahul, room_ids["301"], (today - timedelta(days=12)).strftime("%Y-%m-%d"),
             (today - timedelta(days=10)).strftime("%Y-%m-%d"), "Completed", "Executive offsite",
             "Paid", "8811", (today - timedelta(days=11)).strftime("%Y-%m-%d 11:15:00"),
             json.dumps(["airport_pickup"]), 1200.00, "Late arrival around 10 PM", None),
            (g_ananya, room_ids["401"], (today + timedelta(days=3)).strftime("%Y-%m-%d"),
             (today + timedelta(days=5)).strftime("%Y-%m-%d"), "Confirmed", "Family celebration",
             "Unpaid", None, None, json.dumps(["breakfast", "extra_bed"]), 1300.00, "High floor preferred", None),
            (g_rahul, room_ids["101"], (today + timedelta(days=7)).strftime("%Y-%m-%d"),
             (today + timedelta(days=9)).strftime("%Y-%m-%d"), "Pending", "Business trip",
             "Unpaid", None, None, "[]", 0.00, "Quiet room away from elevator", None),
            (g_rahul, room_ids["202"], (today - timedelta(days=5)).strftime("%Y-%m-%d"),
             (today - timedelta(days=4)).strftime("%Y-%m-%d"), "Rejected", "Weekend stay",
             "Unpaid", None, None, "[]", 0.00, "", "Room undergoing scheduled floor maintenance."),
            (g_main, room_ids["303"], (today + timedelta(days=14)).strftime("%Y-%m-%d"),
             (today + timedelta(days=16)).strftime("%Y-%m-%d"), "Cancelled", "Rescheduled travel",
             "Unpaid", None, None, "[]", 0.00, "", None),
        ]

        created_bids = []
        for row in sample_bookings:
            cur.execute(
                f"""
                INSERT INTO booking_requests (
                    guest_id, room_id, booking_date, check_out_target_date, status, booking_purpose,
                    payment_status, payment_last4, paid_at, addons_json, addons_total, special_requests, rejection_reason
                ) VALUES ({', '.join([placeholder]*13)})
                """,
                row,
            )
            created_bids.append((cur.lastrowid, row))

        for bid, b_row in created_bids:
            if b_row[4] == "Completed":
                cur.execute(
                    f"""
                    INSERT INTO booking_history (guest_id, room_id, check_in_date, check_out_date, status)
                    VALUES ({placeholder}, {placeholder}, {placeholder}, {placeholder}, 'Completed')
                    """,
                    (b_row[0], b_row[1], b_row[2], b_row[3]),
                )

        # Seed reviews for the 2 completed stays
        completed_ids = [bid for bid, r in created_bids if r[4] == "Completed"]
        if len(completed_ids) >= 2:
            cur.execute(
                f"""
                INSERT INTO reviews (booking_id, room_id, guest_id, rating, comment, created_at)
                VALUES ({placeholder}, {placeholder}, {placeholder}, 5, {placeholder}, {placeholder})
                """,
                (completed_ids[0], room_ids["201"], g_ananya,
                 "Warm hospitality, spotless Deluxe King room, and an effortless check-in experience.",
                 (today - timedelta(days=21)).strftime("%Y-%m-%d 10:00:00")),
            )
            cur.execute(
                f"""
                INSERT INTO reviews (booking_id, room_id, guest_id, rating, comment, created_at)
                VALUES ({placeholder}, {placeholder}, {placeholder}, 4, {placeholder}, {placeholder})
                """,
                (completed_ids[1], room_ids["301"], g_rahul,
                 "Spacious executive suite with reliable WiFi and quick room service.",
                 (today - timedelta(days=9)).strftime("%Y-%m-%d 09:30:00")),
            )

        # Seed sample notifications
        cur.execute(
            f"""
            INSERT INTO notifications (user_id, title, message, link, is_read, created_at)
            VALUES ({placeholder}, {placeholder}, {placeholder}, {placeholder}, 0, {placeholder})
            """,
            (g_main, "Welcome to Grand Horizon Hotel",
             "Browse our newly photographed suites and book your upcoming stay.", "/guest/rooms",
             today.strftime("%Y-%m-%d 09:00:00")),
        )
        cur.execute(
            f"""
            INSERT INTO notifications (user_id, title, message, link, is_read, created_at)
            VALUES ({placeholder}, {placeholder}, {placeholder}, {placeholder}, 0, {placeholder})
            """,
            (g_ananya, "Booking Confirmed - Room 401",
             "Your Presidential Suite reservation has been confirmed. Complete demo payment when ready.",
             "/guest/bookings", today.strftime("%Y-%m-%d 10:00:00")),
        )


def init_sqlite():
    """Initialize and migrate the local SQLite database."""
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sqlite_rel_path = os.getenv("SQLITE_DB_PATH", "database/hotel_booking.db")
    sqlite_abs_path = (
        sqlite_rel_path
        if os.path.isabs(sqlite_rel_path)
        else os.path.normpath(os.path.join(base_dir, sqlite_rel_path))
    )
    os.makedirs(os.path.dirname(sqlite_abs_path), exist_ok=True)

    conn = sqlite3.connect(sqlite_abs_path)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON")

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(100) NOT NULL,
            email VARCHAR(100) NOT NULL UNIQUE,
            password VARCHAR(255) NOT NULL,
            role VARCHAR(50) NOT NULL,
            phone_number VARCHAR(20),
            avatar_filename VARCHAR(255),
            is_active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_number VARCHAR(50) NOT NULL,
            room_type VARCHAR(100) NOT NULL,
            capacity INTEGER NOT NULL,
            status VARCHAR(20) NOT NULL,
            price_per_night DECIMAL(10, 2) NOT NULL DEFAULT 2000.00,
            image_filename VARCHAR(255),
            description TEXT,
            amenities VARCHAR(500),
            floor INTEGER DEFAULT 1,
            bed_type VARCHAR(60),
            weekend_multiplier DECIMAL(4, 2) NOT NULL DEFAULT 1.00,
            seasonal_multiplier DECIMAL(4, 2) NOT NULL DEFAULT 1.00
        );

        CREATE TABLE IF NOT EXISTS room_images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER NOT NULL,
            filename VARCHAR(255) NOT NULL,
            is_cover INTEGER NOT NULL DEFAULT 0,
            sort_order INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS booking_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guest_id INTEGER NOT NULL,
            room_id INTEGER NOT NULL,
            booking_date DATE NOT NULL,
            check_out_target_date DATE,
            status VARCHAR(20) NOT NULL,
            booking_purpose TEXT,
            payment_status VARCHAR(20) NOT NULL DEFAULT 'Unpaid',
            payment_last4 VARCHAR(4),
            paid_at VARCHAR(30),
            addons_json TEXT,
            addons_total DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
            special_requests TEXT,
            rejection_reason TEXT,
            FOREIGN KEY (guest_id) REFERENCES users(id),
            FOREIGN KEY (room_id) REFERENCES rooms(id)
        );

        CREATE TABLE IF NOT EXISTS booking_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guest_id INTEGER NOT NULL,
            room_id INTEGER NOT NULL,
            check_in_date DATE NOT NULL,
            check_out_date DATE,
            status VARCHAR(20) NOT NULL,
            FOREIGN KEY (guest_id) REFERENCES users(id),
            FOREIGN KEY (room_id) REFERENCES rooms(id)
        );

        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL UNIQUE,
            room_id INTEGER NOT NULL,
            guest_id INTEGER NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT,
            created_at VARCHAR(30) NOT NULL,
            FOREIGN KEY (booking_id) REFERENCES booking_requests(id) ON DELETE CASCADE,
            FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE CASCADE,
            FOREIGN KEY (guest_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS wishlists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guest_id INTEGER NOT NULL,
            room_id INTEGER NOT NULL,
            created_at VARCHAR(30) NOT NULL,
            UNIQUE(guest_id, room_id),
            FOREIGN KEY (guest_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title VARCHAR(150) NOT NULL,
            message TEXT NOT NULL,
            link VARCHAR(255),
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at VARCHAR(30) NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action VARCHAR(80) NOT NULL,
            entity VARCHAR(60),
            entity_id INTEGER,
            details VARCHAR(500),
            ip VARCHAR(45),
            created_at VARCHAR(30) NOT NULL
        );
        """
    )

    migrations = [
        ("users", "phone_number", "ALTER TABLE users ADD COLUMN phone_number VARCHAR(20)"),
        ("users", "avatar_filename", "ALTER TABLE users ADD COLUMN avatar_filename VARCHAR(255)"),
        ("users", "is_active", "ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1"),
        ("rooms", "price_per_night", "ALTER TABLE rooms ADD COLUMN price_per_night DECIMAL(10, 2) NOT NULL DEFAULT 2000.00"),
        ("rooms", "image_filename", "ALTER TABLE rooms ADD COLUMN image_filename VARCHAR(255)"),
        ("rooms", "description", "ALTER TABLE rooms ADD COLUMN description TEXT"),
        ("rooms", "amenities", "ALTER TABLE rooms ADD COLUMN amenities VARCHAR(500)"),
        ("rooms", "floor", "ALTER TABLE rooms ADD COLUMN floor INTEGER DEFAULT 1"),
        ("rooms", "bed_type", "ALTER TABLE rooms ADD COLUMN bed_type VARCHAR(60)"),
        ("rooms", "weekend_multiplier", "ALTER TABLE rooms ADD COLUMN weekend_multiplier DECIMAL(4, 2) NOT NULL DEFAULT 1.00"),
        ("rooms", "seasonal_multiplier", "ALTER TABLE rooms ADD COLUMN seasonal_multiplier DECIMAL(4, 2) NOT NULL DEFAULT 1.00"),
        ("booking_requests", "booking_purpose", "ALTER TABLE booking_requests ADD COLUMN booking_purpose TEXT"),
        ("booking_requests", "check_out_target_date", "ALTER TABLE booking_requests ADD COLUMN check_out_target_date DATE"),
        ("booking_requests", "payment_status", "ALTER TABLE booking_requests ADD COLUMN payment_status VARCHAR(20) NOT NULL DEFAULT 'Unpaid'"),
        ("booking_requests", "payment_last4", "ALTER TABLE booking_requests ADD COLUMN payment_last4 VARCHAR(4)"),
        ("booking_requests", "paid_at", "ALTER TABLE booking_requests ADD COLUMN paid_at VARCHAR(30)"),
        ("booking_requests", "addons_json", "ALTER TABLE booking_requests ADD COLUMN addons_json TEXT"),
        ("booking_requests", "addons_total", "ALTER TABLE booking_requests ADD COLUMN addons_total DECIMAL(10, 2) NOT NULL DEFAULT 0.00"),
        ("booking_requests", "special_requests", "ALTER TABLE booking_requests ADD COLUMN special_requests TEXT"),
        ("booking_requests", "rejection_reason", "ALTER TABLE booking_requests ADD COLUMN rejection_reason TEXT"),
    ]

    for table_name, col_name, alter_sql in migrations:
        cur.execute(f"PRAGMA table_info({table_name})")
        existing_cols = {row[1] for row in cur.fetchall()}
        if col_name not in existing_cols:
            cur.execute(alter_sql)
            print(f"Added column {col_name} to {table_name}.")
            if table_name == "rooms" and col_name == "price_per_night":
                cur.execute(
                    """
                    UPDATE rooms
                    SET price_per_night = CASE room_type
                        WHEN 'Standard' THEN 2000.00
                        WHEN 'Deluxe' THEN 3500.00
                        WHEN 'Suite' THEN 6000.00
                        WHEN 'Family' THEN 4500.00
                        WHEN 'Presidential' THEN 12000.00
                        ELSE 2000.00
                    END
                    """
                )

    _seed_common(cur, "?")
    conn.commit()
    conn.close()
    print(f"SQLite database initialized at {sqlite_abs_path}!")


def init_mysql():
    """Initialize and migrate the MySQL database."""
    host = os.getenv("DB_HOST", "127.0.0.1")
    port = int(os.getenv("DB_PORT", 3306))
    user = os.getenv("DB_USER", "root")
    password = os.getenv("DB_PASSWORD")
    db_name = os.getenv("DB_NAME", "hotel_booking")
    if password is None:
        logging.warning("DB_PASSWORD is not set in environment; attempting empty password.")
        password = ""

    conn = pymysql.connect(host=host, port=port, user=user, password=password)
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}`")
    cur.execute(f"USE `{db_name}`")

    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as f:
        sql_content = f.read()

    statements = [s.strip() for s in sql_content.split(";") if s.strip()]
    for stmt in statements:
        cur.execute(stmt)

    migrations = [
        ("users", "phone_number", "ALTER TABLE users ADD COLUMN phone_number VARCHAR(20)"),
        ("users", "avatar_filename", "ALTER TABLE users ADD COLUMN avatar_filename VARCHAR(255)"),
        ("users", "is_active", "ALTER TABLE users ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1"),
        ("rooms", "price_per_night", "ALTER TABLE rooms ADD COLUMN price_per_night DECIMAL(10, 2) NOT NULL DEFAULT 2000.00"),
        ("rooms", "image_filename", "ALTER TABLE rooms ADD COLUMN image_filename VARCHAR(255)"),
        ("rooms", "description", "ALTER TABLE rooms ADD COLUMN description TEXT"),
        ("rooms", "amenities", "ALTER TABLE rooms ADD COLUMN amenities VARCHAR(500)"),
        ("rooms", "floor", "ALTER TABLE rooms ADD COLUMN floor INT DEFAULT 1"),
        ("rooms", "bed_type", "ALTER TABLE rooms ADD COLUMN bed_type VARCHAR(60)"),
        ("rooms", "weekend_multiplier", "ALTER TABLE rooms ADD COLUMN weekend_multiplier DECIMAL(4, 2) NOT NULL DEFAULT 1.00"),
        ("rooms", "seasonal_multiplier", "ALTER TABLE rooms ADD COLUMN seasonal_multiplier DECIMAL(4, 2) NOT NULL DEFAULT 1.00"),
        ("booking_requests", "booking_purpose", "ALTER TABLE booking_requests ADD COLUMN booking_purpose TEXT"),
        ("booking_requests", "check_out_target_date", "ALTER TABLE booking_requests ADD COLUMN check_out_target_date DATE"),
        ("booking_requests", "payment_status", "ALTER TABLE booking_requests ADD COLUMN payment_status VARCHAR(20) NOT NULL DEFAULT 'Unpaid'"),
        ("booking_requests", "payment_last4", "ALTER TABLE booking_requests ADD COLUMN payment_last4 VARCHAR(4)"),
        ("booking_requests", "paid_at", "ALTER TABLE booking_requests ADD COLUMN paid_at VARCHAR(30)"),
        ("booking_requests", "addons_json", "ALTER TABLE booking_requests ADD COLUMN addons_json TEXT"),
        ("booking_requests", "addons_total", "ALTER TABLE booking_requests ADD COLUMN addons_total DECIMAL(10, 2) NOT NULL DEFAULT 0.00"),
        ("booking_requests", "special_requests", "ALTER TABLE booking_requests ADD COLUMN special_requests TEXT"),
        ("booking_requests", "rejection_reason", "ALTER TABLE booking_requests ADD COLUMN rejection_reason TEXT"),
    ]

    for table_name, col_name, alter_sql in migrations:
        cur.execute(
            """
            SELECT COUNT(*) FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s
            """,
            (db_name, table_name, col_name),
        )
        if cur.fetchone()[0] == 0:
            cur.execute(alter_sql)
            print(f"Added column {col_name} to {table_name}.")
            if table_name == "rooms" and col_name == "price_per_night":
                cur.execute(
                    """
                    UPDATE rooms
                    SET price_per_night = CASE room_type
                        WHEN 'Standard' THEN 2000.00
                        WHEN 'Deluxe' THEN 3500.00
                        WHEN 'Suite' THEN 6000.00
                        WHEN 'Family' THEN 4500.00
                        WHEN 'Presidential' THEN 12000.00
                        ELSE 2000.00
                    END
                    """
                )

    _seed_common(cur, "%s")
    conn.commit()
    print("Database initialized and schema migrated successfully!")
    conn.close()


if __name__ == "__main__":
    db_engine = os.getenv("DB_ENGINE", "mysql").strip().lower()
    if db_engine == "sqlite":
        init_sqlite()
    else:
        init_mysql()
