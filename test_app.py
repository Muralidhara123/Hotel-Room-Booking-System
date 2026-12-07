import unittest
from app import app
from models.db_helpers import db, fetch_records, execute_query

class HotelBookingTestCase(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.app.config["TESTING"] = True
        self.app.config["FORCE_CAPTCHA"] = False
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_01_db_connection(self):
        res = self.client.get("/test-db")
        self.assertEqual(res.status_code, 200)
        json_data = res.get_json()
        self.assertEqual(json_data["status"], "success")
        self.assertEqual(json_data["message"], "Database Connected")

    def test_02_home_redirect(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])

    def test_03_registration_validation(self):
        # Empty fields
        res = self.client.post("/register", data={
            "name": "", "email": "", "password": "", "phone_number": ""
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"All fields are required.", res.data)

        # Email without @
        res = self.client.post("/register", data={
            "name": "Test User", "email": "invalidemail", "password": "pwd", "phone_number": "123456"
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Please enter a valid email address.", res.data)

        # Duplicate email
        res = self.client.post("/register", data={
            "name": "Duplicate User", "email": "admin@example.com", "password": "pwd", "phone_number": "123456"
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Email already registered.", res.data)

    def test_04_login_validation_and_auth(self):
        # Empty email or password
        res = self.client.post("/login", data={"email": "", "password": ""})
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Email and password are required.", res.data)

        # Wrong password
        res = self.client.post("/login", data={"email": "admin@example.com", "password": "wrongpassword"})
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Invalid email or password.", res.data)

        # Manager login
        res = self.client.post("/login", data={"email": "admin@example.com", "password": "admin123"}, follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn("/manager/dashboard", res.headers["Location"])

        # Guest login
        res = self.client.post("/login", data={"email": "end_user@example.com", "password": "user123"}, follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn("/guest/dashboard", res.headers["Location"])

    def test_05_role_based_access(self):
        # Unauthenticated visit to /manager/dashboard -> redirect to /login
        res = self.client.get("/manager/dashboard")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])

        # Unauthenticated visit to /guest/dashboard -> redirect to /login
        res = self.client.get("/guest/dashboard")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])

        # Guest visits /manager/dashboard -> redirect to /guest/dashboard
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"
        res = self.client.get("/manager/dashboard")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/guest/dashboard", res.headers["Location"])

        # Manager visits /guest/dashboard -> redirect to /manager/dashboard
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"
        res = self.client.get("/guest/dashboard")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/manager/dashboard", res.headers["Location"])

        # Logout clears session
        res = self.client.get("/logout")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_06_manager_rooms_flow(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"

        # View rooms page
        res = self.client.get("/manager/rooms")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Manage hotel rooms", res.data)
        self.assertIn(b"Add Room", res.data)

        # Add room validation
        res = self.client.post("/manager/rooms/add", data={
            "room_number": "", "room_type": "Standard", "capacity": "0", "status": "Active"
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Room number is required.", res.data)
        self.assertIn(b"Capacity must be at least 1.", res.data)

        # Add unique room 999
        execute_query("DELETE FROM rooms WHERE room_number = '999'")
        res = self.client.post("/manager/rooms/add", data={
            "room_number": "999", "room_type": "Suite", "capacity": "4", "status": "Active"
        }, follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn("/manager/rooms", res.headers["Location"])

        # Verify added in database with status Available
        rows = fetch_records("SELECT room_number, status, capacity FROM rooms WHERE room_number = '999'")
        self.assertTrue(len(rows) > 0)
        self.assertEqual(rows[0][1], "Available")
        self.assertEqual(rows[0][2], 4)

        # Duplicate room number
        res = self.client.post("/manager/rooms/add", data={
            "room_number": "999", "room_type": "Suite", "capacity": "4", "status": "Active"
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Room number already exists.", res.data)

    def test_07_guest_booking_flow(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"

        # Browse rooms
        res = self.client.get("/guest/rooms")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Browse Rooms", res.data)

        # Fetch room 999 id
        rows = fetch_records("SELECT id FROM rooms WHERE room_number = '999'")
        room_id = rows[0][0]

        # Clean old booking requests for room 999
        execute_query("DELETE FROM booking_requests WHERE room_id = :rid", {"rid": room_id})

        # Submit booking validation error (400)
        res = self.client.post("/guest/rooms/book", data={"room_id": str(room_id), "booking_purpose": ""})
        self.assertEqual(res.status_code, 400)
        self.assertIn(b"Booking purpose is required.", res.data)

        # Valid booking submission
        res = self.client.post("/guest/rooms/book", data={
            "room_id": str(room_id),
            "booking_purpose": "Family vacation"
        }, follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn("/guest/bookings", res.headers["Location"])

        # Check in DB
        b_rows = fetch_records("SELECT id, status, booking_purpose FROM booking_requests WHERE room_id = :rid", {"rid": room_id})
        self.assertTrue(len(b_rows) > 0)
        self.assertEqual(b_rows[0][1], "Pending")
        booking_id = b_rows[0][0]

        # Duplicate active booking error
        res = self.client.post("/guest/rooms/book", data={
            "room_id": str(room_id),
            "booking_purpose": "Another trip"
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn(b"You have already booked this room.", res.data)

    def test_08_manager_workflow_and_checkout(self):
        rows = fetch_records("SELECT id FROM rooms WHERE room_number = '999'")
        room_id = rows[0][0]
        b_rows = fetch_records("SELECT id FROM booking_requests WHERE room_id = :rid AND status = 'Pending'", {"rid": room_id})
        booking_id = b_rows[0][0]

        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"

        # Confirm booking
        res = self.client.post(f"/manager/booking-requests/{booking_id}/confirm", follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        b_conf = fetch_records("SELECT status FROM booking_requests WHERE id = :id", {"id": booking_id})
        self.assertEqual(b_conf[0][0], "Confirmed")

        # Booking processing page shows this booking
        res = self.client.get("/manager/booking-processing")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Process Check-Out", res.data)

        # Process check-out
        res = self.client.post(f"/manager/booking-processing/{booking_id}/checkout", follow_redirects=False)
        self.assertEqual(res.status_code, 302)

        # Booking now Completed
        b_comp = fetch_records("SELECT status FROM booking_requests WHERE id = :id", {"id": booking_id})
        self.assertEqual(b_comp[0][0], "Completed")

        # History row created
        h_rows = fetch_records("SELECT status, check_out_date FROM booking_history WHERE room_id = :rid", {"rid": room_id})
        self.assertTrue(len(h_rows) > 0)
        self.assertEqual(h_rows[0][0], "Completed")

        # Cannot modify completed booking
        res = self.client.post(f"/manager/booking-requests/{booking_id}/confirm", follow_redirects=True)
        self.assertIn(b"Completed bookings cannot be modified.", res.data)

        # Clean up test room 999
        execute_query("DELETE FROM booking_history WHERE room_id = :rid", {"rid": room_id})
        execute_query("DELETE FROM booking_requests WHERE room_id = :rid", {"rid": room_id})
        execute_query("DELETE FROM rooms WHERE id = :rid", {"rid": room_id})

    def test_09_dynamic_pricing_billing_and_pdf_invoice(self):
        from models.billing_model import calculate_stay_nights, calculate_stay_cost

        # Unit check on stay cost formula: 3 nights * 3500 + 18% GST
        self.assertEqual(calculate_stay_nights("2026-12-01", "2026-12-04"), 3)
        cost = calculate_stay_cost(3, 3500.00)
        self.assertEqual(cost["subtotal"], 10500.00)
        self.assertEqual(cost["gst_amount"], 1890.00)
        self.assertEqual(cost["total_cost"], 12390.00)

        # Manager adds room 998 with custom price_per_night = 3500.00
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"

        execute_query("DELETE FROM rooms WHERE room_number = '998'")

        # Invalid negative price check
        res = self.client.post("/manager/rooms/add", data={
            "room_number": "998",
            "room_type": "Deluxe",
            "capacity": "2",
            "status": "Active",
            "price_per_night": "-500"
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Price per night must be greater than 0.", res.data)

        # Valid room with custom price
        res = self.client.post("/manager/rooms/add", data={
            "room_number": "998",
            "room_type": "Deluxe",
            "capacity": "2",
            "status": "Active",
            "price_per_night": "3500.00"
        }, follow_redirects=False)
        self.assertEqual(res.status_code, 302)

        r_rows = fetch_records("SELECT id, price_per_night FROM rooms WHERE room_number = '998'")
        room_id = r_rows[0][0]
        self.assertEqual(float(r_rows[0][1]), 3500.00)

        # Guest books room 998 for 3 nights
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"

        # Invalid date order check
        res = self.client.post("/guest/rooms/book", data={
            "room_id": str(room_id),
            "booking_date": "2026-12-10",
            "check_out_target_date": "2026-12-08",
            "booking_purpose": "Business conference"
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn(b"Check-out target date must be after check-in date.", res.data)

        # Valid multi-night booking
        res = self.client.post("/guest/rooms/book", data={
            "room_id": str(room_id),
            "booking_date": "2026-12-10",
            "check_out_target_date": "2026-12-13",
            "booking_purpose": "Business conference"
        }, follow_redirects=False)
        self.assertEqual(res.status_code, 302)

        b_rows = fetch_records("SELECT id, check_out_target_date FROM booking_requests WHERE room_id = :rid", {"rid": room_id})
        booking_id = b_rows[0][0]
        self.assertEqual(str(b_rows[0][1]), "2026-12-13")

        # Guest History shows total cost (12390.00) and Download Invoice (PDF) button
        res = self.client.get("/guest/history")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"12390.00", res.data)
        self.assertIn(b"Download Invoice (PDF)", res.data)

        # Download PDF invoice endpoint returns valid PDF
        res = self.client.get(f"/guest/history/{booking_id}/invoice")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.mimetype, "application/pdf")
        self.assertTrue(res.data.startswith(b"%PDF-"))

        # Other guest cannot download someone else's invoice
        with self.client.session_transaction() as sess:
            sess["user_id"] = 9999
            sess["user_name"] = "Other Guest"
            sess["role"] = "Guest"
        res = self.client.get(f"/guest/history/{booking_id}/invoice", follow_redirects=True)
        self.assertIn(b"Invoice is not available for this booking.", res.data)

        # Cleanup
        execute_query("DELETE FROM booking_history WHERE room_id = :rid", {"rid": room_id})
        execute_query("DELETE FROM booking_requests WHERE room_id = :rid", {"rid": room_id})
        execute_query("DELETE FROM rooms WHERE id = :rid", {"rid": room_id})

    def test_10_captcha_endpoint_and_enforcement(self):
        import time
        from unittest.mock import patch
        from controllers.captcha import reset_brute_force_tracker

        reset_brute_force_tracker()

        # 1. GET /captcha returns image/png with no-cache headers
        res = self.client.get("/captcha")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.mimetype, "image/png")
        self.assertTrue(res.data.startswith(b"\x89PNG"))
        self.assertIn("no-store", res.headers.get("Cache-Control", ""))

        # Enforce captcha explicitly for auth tests
        self.app.config["FORCE_CAPTCHA"] = True
        try:
            # 2. Login without captcha fails
            res = self.client.post(
                "/login",
                data={"email": "admin@example.com", "password": "admin123", "captcha": ""},
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"Captcha is required.", res.data)

            # 3. Wrong captcha fails (even with valid credentials)
            self.client.get("/captcha")
            res = self.client.post(
                "/login",
                data={"email": "admin@example.com", "password": "admin123", "captcha": "WRONG1"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"Incorrect captcha. Please try again.", res.data)

            # 4. Expired captcha fails
            self.client.get("/captcha")
            with self.client.session_transaction() as sess:
                data = dict(sess["captcha_data"])
                data["ts"] = time.time() - 300
                sess["captcha_data"] = data
            res = self.client.post(
                "/login",
                data={"email": "admin@example.com", "password": "admin123", "captcha": "ANY12"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"Captcha expired. Please try again.", res.data)

            # 5. Correct captcha (case-insensitive) succeeds and cannot be reused
            with patch(
                "controllers.captcha.secrets.choice",
                side_effect=[5, "A", "B", "C", "D", "2"],
            ):
                cap_res = self.client.get("/captcha")
                self.assertEqual(cap_res.status_code, 200)

            with self.client.session_transaction() as sess:
                stored = sess.get("captcha_data", {})
                self.assertNotIn("ABCD2", str(stored))
                self.assertNotIn("abcd2", str(stored))

            res = self.client.post(
                "/login",
                data={"email": "admin@example.com", "password": "admin123", "captcha": "abcd2"},
                follow_redirects=False,
            )
            self.assertEqual(res.status_code, 302)
            self.assertIn("/manager/dashboard", res.headers["Location"])

            # Reusing the exact same captcha answer must fail
            self.client.get("/logout")
            res = self.client.post(
                "/login",
                data={"email": "admin@example.com", "password": "admin123", "captcha": "abcd2"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"Captcha expired. Please try again.", res.data)

            # 6. Register page also enforces captcha
            res = self.client.post(
                "/register",
                data={
                    "name": "Cap Guest",
                    "email": "capguest@example.com",
                    "password": "pwd",
                    "phone_number": "9999999999",
                    "captcha": "",
                },
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"Captcha is required.", res.data)
        finally:
            self.app.config["FORCE_CAPTCHA"] = False
            reset_brute_force_tracker()

    def test_11_login_brute_force_protection(self):
        from controllers.captcha import reset_brute_force_tracker

        reset_brute_force_tracker()
        self.app.config["BRUTE_FORCE_DELAY"] = 0
        try:
            for _ in range(5):
                res = self.client.post(
                    "/login",
                    data={"email": "admin@example.com", "password": "wrongpassword"},
                )
                self.assertEqual(res.status_code, 200)
                self.assertIn(b"Invalid email or password.", res.data)

            # 6th attempt within 10 minutes triggers temporary lockout message
            res = self.client.post(
                "/login",
                data={"email": "admin@example.com", "password": "admin123"},
            )
            self.assertEqual(res.status_code, 429)
            self.assertIn(b"Too many failed login attempts.", res.data)
        finally:
            reset_brute_force_tracker()

    def test_12_room_photo_upload_validation_and_placeholders(self):
        import os
        from io import BytesIO
        from PIL import Image
        from models.image_helper import get_room_upload_dir

        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"

        execute_query("DELETE FROM rooms WHERE room_number IN ('996', '997')")

        # 1. Room without a photo shows local placeholder
        res = self.client.post(
            "/manager/rooms/add",
            data={
                "room_number": "996",
                "room_type": "Deluxe",
                "capacity": "2",
                "status": "Active",
                "price_per_night": "3500.00",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        res = self.client.get("/manager/rooms?search_room_number=996")
        self.assertIn(b"img/placeholders/deluxe.svg", res.data)

        # 2. Non-image file upload is rejected
        res = self.client.post(
            "/manager/rooms/add",
            data={
                "room_number": "997",
                "room_type": "Suite",
                "capacity": "3",
                "status": "Active",
                "price_per_night": "6000.00",
                "room_image": (BytesIO(b"not-a-valid-image"), "evil.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Uploaded file is not a valid image.", res.data)

        # 3. Oversized file (> 2 MB) is rejected with 413 friendly message
        oversized = BytesIO(b"A" * (2 * 1024 * 1024 + 1024))
        res = self.client.post(
            "/manager/rooms/add",
            data={
                "room_number": "997",
                "room_type": "Suite",
                "capacity": "3",
                "status": "Active",
                "price_per_night": "6000.00",
                "room_image": (oversized, "huge.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 413)
        self.assertIn(b"2 MB", res.data)

        # 4. Valid Pillow PNG upload succeeds and displays on manager & guest pages
        img_buf = BytesIO()
        Image.new("RGB", (120, 80), color=(22, 45, 76)).save(img_buf, format="PNG")
        img_buf.seek(0)

        res = self.client.post(
            "/manager/rooms/add",
            data={
                "room_number": "997",
                "room_type": "Suite",
                "capacity": "3",
                "status": "Active",
                "price_per_night": "6000.00",
                "room_image": (img_buf, "suite_photo.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)

        rows = fetch_records("SELECT id, image_filename FROM rooms WHERE room_number = '997'")
        self.assertEqual(len(rows), 1)
        room_997_id, first_filename = rows[0]
        self.assertIsNotNone(first_filename)
        self.assertTrue(first_filename.endswith(".png"))
        self.assertNotIn("suite_photo", first_filename)

        upload_dir = get_room_upload_dir()
        first_path = os.path.join(upload_dir, first_filename)
        self.assertTrue(os.path.isfile(first_path))

        # Verify guest browse rooms shows uploaded image & room 996 placeholder
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"
        res = self.client.get("/guest/rooms?search_room_number=997")
        self.assertEqual(res.status_code, 200)
        self.assertIn(first_filename.encode("utf-8"), res.data)
        res_placeholder = self.client.get("/guest/rooms?search_room_number=996")
        self.assertIn(b"img/placeholders/deluxe.svg", res_placeholder.data)

        # 5. Edit room replaces image and deletes old file
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"

        jpg_buf = BytesIO()
        Image.new("RGB", (120, 80), color=(197, 155, 39)).save(jpg_buf, format="JPEG")
        jpg_buf.seek(0)

        res = self.client.post(
            f"/manager/rooms/{room_997_id}/edit",
            data={
                "room_number": "997",
                "room_type": "Suite",
                "capacity": "4",
                "status": "Active",
                "price_per_night": "6500.00",
                "room_image": (jpg_buf, "updated.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)

        rows2 = fetch_records("SELECT image_filename FROM rooms WHERE id = :id", {"id": room_997_id})
        second_filename = rows2[0][0]
        self.assertTrue(second_filename.endswith(".jpg"))
        self.assertFalse(os.path.isfile(first_path))
        second_path = os.path.join(upload_dir, second_filename)
        self.assertTrue(os.path.isfile(second_path))

        # 6. Deleting room also deletes the uploaded image file
        res = self.client.post(f"/manager/rooms/{room_997_id}/delete", follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertFalse(os.path.isfile(second_path))

        # Clean up room 996
        execute_query("DELETE FROM rooms WHERE room_number = '996'")

    def test_13_date_overlap_review_payment_cancel_and_notifications(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"

        execute_query("DELETE FROM rooms WHERE room_number = '995'")
        self.client.post(
            "/manager/rooms/add",
            data={
                "room_number": "995",
                "room_type": "Deluxe",
                "capacity": "2",
                "status": "Active",
                "price_per_night": "3500.00",
            },
            follow_redirects=False,
        )
        room_id = fetch_records("SELECT id FROM rooms WHERE room_number = '995'")[0][0]
        execute_query("DELETE FROM booking_requests WHERE room_id = :rid", {"rid": room_id})

        # Guest 2 books room 995 for 2026-12-20 -> 2026-12-23
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"

        res = self.client.post(
            "/guest/rooms/book",
            data={
                "room_id": str(room_id),
                "booking_date": "2026-12-20",
                "check_out_target_date": "2026-12-23",
                "booking_purpose": "Winter retreat",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        bid = fetch_records("SELECT id FROM booking_requests WHERE room_id = :rid", {"rid": room_id})[0][0]

        # Another guest (id=3) tries overlapping dates -> blocked
        other_rows = fetch_records("SELECT id FROM users WHERE role = 'Guest' AND id != 2 LIMIT 1")
        other_gid = other_rows[0][0] if other_rows else 3
        with self.client.session_transaction() as sess:
            sess["user_id"] = other_gid
            sess["user_name"] = "Other Guest"
            sess["role"] = "Guest"

        res = self.client.post(
            "/guest/rooms/book",
            data={
                "room_id": str(room_id),
                "booking_date": "2026-12-21",
                "check_out_target_date": "2026-12-24",
                "booking_purpose": "Overlap check",
            },
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn(b"Selected room is already booked for overlapping dates.", res.data)

        # Review BEFORE completion is rejected
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"

        res = self.client.post(
            f"/guest/bookings/{bid}/review",
            data={"rating": "5", "comment": "Too early"},
            follow_redirects=True,
        )
        self.assertIn(b"Reviews can only be submitted after check-out is completed.", res.data)

        # Manager confirms -> notification created for Guest 2
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"

        self.client.post(f"/manager/booking-requests/{bid}/confirm", follow_redirects=False)
        notifs = fetch_records(
            "SELECT title FROM notifications WHERE user_id = 2 ORDER BY id DESC LIMIT 1"
        )
        self.assertTrue(len(notifs) > 0)
        self.assertIn("995", notifs[0][0])

        # Guest completes demo payment -> Paid + last4 stored
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"

        res = self.client.post(
            f"/guest/bookings/{bid}/pay",
            data={"demo_card_number": "4111111111114242"},
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        pay_row = fetch_records("SELECT payment_status, payment_last4 FROM booking_requests WHERE id = :id", {"id": bid})[0]
        self.assertEqual(pay_row[0], "Paid")
        self.assertEqual(pay_row[1], "4242")

        # Manager processes check-out -> Completed
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"
        self.client.post(f"/manager/booking-processing/{bid}/checkout", follow_redirects=False)

        # Guest submits review after Completed stay
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"
        res = self.client.post(
            f"/guest/bookings/{bid}/review",
            data={"rating": "5", "comment": "Spotless room 995!"},
            follow_redirects=True,
        )
        self.assertIn(b"Thank you for sharing your review!", res.data)
        detail_res = self.client.get(f"/guest/rooms/{room_id}")
        self.assertIn(b"Spotless room 995!", detail_res.data)

        # Guest creates another pending booking and cancels it
        self.client.post(
            "/guest/rooms/book",
            data={
                "room_id": str(room_id),
                "booking_date": "2026-12-26",
                "check_out_target_date": "2026-12-28",
                "booking_purpose": "Cancel test",
            },
            follow_redirects=False,
        )
        bid2 = fetch_records(
            "SELECT id FROM booking_requests WHERE room_id = :rid AND status = 'Pending' ORDER BY id DESC LIMIT 1",
            {"rid": room_id},
        )[0][0]
        self.client.post(f"/guest/bookings/{bid2}/cancel", follow_redirects=False)
        st2 = fetch_records("SELECT status FROM booking_requests WHERE id = :id", {"id": bid2})[0][0]
        self.assertEqual(st2, "Cancelled")

        # Cleanup
        execute_query("DELETE FROM reviews WHERE room_id = :rid", {"rid": room_id})
        execute_query("DELETE FROM booking_history WHERE room_id = :rid", {"rid": room_id})
        execute_query("DELETE FROM booking_requests WHERE room_id = :rid", {"rid": room_id})
        execute_query("DELETE FROM notifications WHERE user_id = 2 AND title LIKE '%995%'")
        execute_query("DELETE FROM rooms WHERE id = :rid", {"rid": room_id})

    def test_14_wishlist_csv_export_csrf_math_captcha_and_404(self):
        # 1. Math captcha endpoint
        m_res = self.client.get("/captcha/math")
        self.assertEqual(m_res.status_code, 200)
        self.assertIn("What is ", m_res.get_json()["question"])

        # 2. Wishlist toggle
        room_row = fetch_records("SELECT id FROM rooms LIMIT 1")
        rid = room_row[0][0]
        execute_query("DELETE FROM wishlists WHERE guest_id = 2 AND room_id = :rid", {"rid": rid})

        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["user_name"] = "Guest User"
            sess["role"] = "Guest"

        res = self.client.post(
            f"/guest/wishlist/{rid}/toggle",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["saved"])
        w_page = self.client.get("/guest/wishlist")
        self.assertEqual(w_page.status_code, 200)

        # Toggle off to clean up
        res2 = self.client.post(
            f"/guest/wishlist/{rid}/toggle",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertFalse(res2.get_json()["saved"])

        # 3. CSV export returns text/csv
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["user_name"] = "Hotel Manager"
            sess["role"] = "Hotel Manager"

        csv_res = self.client.get("/manager/history/export")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("text/csv", csv_res.content_type)
        self.assertIn(b"Booking Code,Room Number", csv_res.data)

        # 4. CSRF rejection when enforced
        self.app.config["FORCE_CSRF"] = True
        try:
            csrf_fail = self.client.post("/manager/rooms/add", data={"room_number": "990"})
            self.assertEqual(csrf_fail.status_code, 403)
        finally:
            self.app.config["FORCE_CSRF"] = False

        # 5. Custom 404, /health, /about, /rooms-preview
        not_found = self.client.get("/this-route-does-not-exist-404")
        self.assertEqual(not_found.status_code, 404)
        self.assertIn(b"Page Not Found", not_found.data)

        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_json()["status"], "ok")

        self.assertEqual(self.client.get("/about").status_code, 200)
        self.assertEqual(self.client.get("/rooms-preview").status_code, 200)

if __name__ == "__main__":
    unittest.main()
