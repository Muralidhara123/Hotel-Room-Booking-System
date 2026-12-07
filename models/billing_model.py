from datetime import date, datetime, timedelta
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable

ROOM_TYPE_DEFAULT_PRICES = {
    "Standard": 2000.00,
    "Deluxe": 3500.00,
    "Suite": 6000.00,
    "Family": 4500.00,
    "Presidential": 12000.00,
}

ADDON_CATALOG = {
    "breakfast": {"label": "Daily Gourmet Breakfast", "price": 500.00},
    "airport_pickup": {"label": "Private Airport Pickup", "price": 1200.00},
    "extra_bed": {"label": "Extra Rollaway Bed", "price": 800.00},
}

GST_RATE = 0.18  # 18% GST


def format_inr(amount):
    """Format a numeric currency value in standard INR grouping (e.g., ₹12,390.00)."""
    try:
        val = float(amount or 0.0)
    except (ValueError, TypeError):
        val = 0.0
    return f"₹{val:,.2f}"


def get_default_price_for_room_type(room_type):
    """Return the default nightly rate for a room type."""
    return float(ROOM_TYPE_DEFAULT_PRICES.get(room_type, 2000.00))


def _parse_date(val):
    """Parse a date or YYYY-MM-DD string into a datetime.date object, or return None."""
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    try:
        return datetime.strptime(str(val).strip(), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def calculate_stay_nights(check_in_date, check_out_date):
    """
    Calculate the number of nights between check_in_date and check_out_date.
    Always returns at least 1 night when dates are equal or check_out_date is missing.
    """
    ci = _parse_date(check_in_date)
    co = _parse_date(check_out_date)
    if ci and co:
        delta = (co - ci).days
        return max(1, delta)
    return 1


def compute_addons_total(addon_keys):
    """Sum prices for selected valid add-on keys."""
    total = 0.0
    valid = []
    for k in addon_keys or []:
        if k in ADDON_CATALOG:
            total += ADDON_CATALOG[k]["price"]
            valid.append(k)
    return round(total, 2), valid


def compute_effective_multiplier(check_in_date, weekend_multiplier=1.0, seasonal_multiplier=1.0):
    """
    Compute effective pricing multiplier from room's optional weekend (Fri/Sat) and seasonal multipliers.
    Defaults to 1.0 when room multipliers are 1.0.
    """
    wk = float(weekend_multiplier or 1.0)
    sea = float(seasonal_multiplier or 1.0)
    ci = _parse_date(check_in_date)
    is_weekend = bool(ci and ci.weekday() in (4, 5))
    mult = sea * (wk if is_weekend else 1.0)
    return round(mult, 4)


def calculate_stay_cost(nights, price_per_night, gst_rate=GST_RATE, addons_total=0.0, multiplier=1.0):
    """
    Compute itemized stay cost:
    room_charge = nights * price_per_night * multiplier
    subtotal = room_charge + addons_total
    gst_amount = subtotal * gst_rate
    total_cost = subtotal + gst_amount
    """
    n = max(1, int(nights or 1))
    rate = round(float(price_per_night or 0.0), 2)
    mult = float(multiplier or 1.0)
    addons = round(float(addons_total or 0.0), 2)
    room_charge = round(n * rate * mult, 2)
    subtotal = round(room_charge + addons, 2)
    gst_amount = round(subtotal * gst_rate, 2)
    total_cost = round(subtotal + gst_amount, 2)
    return {
        "nights": n,
        "price_per_night": rate,
        "room_charge": room_charge,
        "addons_total": addons,
        "subtotal": subtotal,
        "gst_rate_percent": int(round(gst_rate * 100)),
        "gst_amount": gst_amount,
        "total_cost": total_cost,
    }


def generate_invoice_pdf(invoice_data):
    """
    Generate a styled PDF invoice using ReportLab and return a BytesIO buffer.
    Keeps all existing invoice content and 18% GST math intact, and appends payment status.
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )

    styles = getSampleStyleSheet()
    maroon = colors.HexColor("#8B2332")
    cream = colors.HexColor("#FAF7F2")
    border_grey = colors.HexColor("#E0D8CF")
    text_dark = colors.HexColor("#1A1A1A")
    text_muted = colors.HexColor("#666666")

    title_style = ParagraphStyle(
        "InvoiceTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=20,
        textColor=maroon,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "InvoiceSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        textColor=text_muted,
        spaceAfter=12,
    )
    section_heading = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=maroon,
        spaceBefore=10,
        spaceAfter=6,
    )
    normal_style = ParagraphStyle(
        "NormalText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        textColor=text_dark,
        leading=14,
    )
    bold_style = ParagraphStyle(
        "BoldText",
        parent=normal_style,
        fontName="Helvetica-Bold",
    )

    elements = []

    is_confirmed_or_done = invoice_data.get("status") in ("Confirmed", "Approved", "Completed")
    doc_label = "TAX INVOICE" if is_confirmed_or_done else "PROFORMA INVOICE (PENDING CONFIRMATION)"

    pay_status = invoice_data.get("payment_status", "Unpaid")
    pay_last4 = invoice_data.get("payment_last4")
    pay_display = f"{pay_status} (Card ****{pay_last4})" if (pay_status == "Paid" and pay_last4) else pay_status

    # Header
    elements.append(Paragraph("Hotel Room Booking System", title_style))
    elements.append(Paragraph(f"{doc_label}", bold_style))
    elements.append(
        Paragraph(
            f"Invoice No: {invoice_data['invoice_number']}  |  Booking ID: {invoice_data['booking_code']}  |  "
            f"Issued: {date.today().strftime('%Y-%m-%d')}",
            subtitle_style,
        )
    )
    elements.append(HRFlowable(width="100%", thickness=1.5, color=maroon, spaceAfter=12))

    # Guest & Stay Metadata Table
    meta_data = [
        [
            Paragraph("<b>Billed To (Guest)</b>", normal_style),
            Paragraph("<b>Stay & Room Details</b>", normal_style),
        ],
        [
            Paragraph(
                f"Name: {invoice_data['guest_name']}<br/>"
                f"Email: {invoice_data['guest_email']}<br/>"
                f"Phone: {invoice_data.get('guest_phone') or 'N/A'}",
                normal_style,
            ),
            Paragraph(
                f"Room: {invoice_data['room_number']} ({invoice_data['room_type']})<br/>"
                f"Check-In Date: {invoice_data['check_in_date']}<br/>"
                f"Check-Out Date: {invoice_data['check_out_date']}<br/>"
                f"Booking Status: {invoice_data['status_label']}<br/>"
                f"Payment Status: {pay_display}",
                normal_style,
            ),
        ],
    ]
    meta_table = Table(meta_data, colWidths=[85 * mm, 85 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), cream),
                ("BOX", (0, 0), (-1, -1), 0.75, border_grey),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, border_grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 14))

    if invoice_data.get("booking_purpose"):
        elements.append(Paragraph("Booking Purpose", section_heading))
        elements.append(Paragraph(str(invoice_data["booking_purpose"]), normal_style))
        elements.append(Spacer(1, 10))

    # Charges Breakdown Table
    elements.append(Paragraph("Itemized Stay Charges", section_heading))

    addons_amt = float(invoice_data.get("addons_total") or 0.0)
    charges_data = [
        ["Description", "Nights", "Rate / Night (Rs.)", "Amount (Rs.)"],
        [
            f"Room {invoice_data['room_number']} - {invoice_data['room_type']} Stay",
            str(invoice_data["nights"]),
            f"{invoice_data['price_per_night']:,.2f}",
            f"{(invoice_data.get('room_charge') if invoice_data.get('room_charge') is not None else invoice_data['subtotal']):,.2f}",
        ],
    ]
    if addons_amt > 0:
        charges_data.append(["Optional Stay Add-Ons", "—", "—", f"{addons_amt:,.2f}"])

    charges_data.extend(
        [
            ["", "", "Room Subtotal (Rs.)", f"{invoice_data['subtotal']:,.2f}"],
            [
                "",
                "",
                f"GST ({invoice_data['gst_rate_percent']}%)",
                f"{invoice_data['gst_amount']:,.2f}",
            ],
            ["", "", "Total Stay Cost (Rs.)", f"{invoice_data['total_cost']:,.2f}"],
        ]
    )

    total_row_idx = len(charges_data) - 1
    subtotal_row_idx = total_row_idx - 2

    charges_table = Table(charges_data, colWidths=[72 * mm, 24 * mm, 38 * mm, 36 * mm])
    charges_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), maroon),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("BOX", (0, 0), (-1, subtotal_row_idx - 1), 0.75, border_grey),
                ("INNERGRID", (0, 0), (-1, subtotal_row_idx - 1), 0.5, border_grey),
                ("LINEABOVE", (2, subtotal_row_idx), (-1, subtotal_row_idx), 0.5, border_grey),
                ("LINEABOVE", (2, total_row_idx), (-1, total_row_idx), 1.2, maroon),
                ("FONTNAME", (2, total_row_idx), (-1, total_row_idx), "Helvetica-Bold"),
                ("TEXTCOLOR", (2, total_row_idx), (-1, total_row_idx), maroon),
                ("BACKGROUND", (2, total_row_idx), (-1, total_row_idx), cream),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(charges_table)
    elements.append(Spacer(1, 24))

    elements.append(HRFlowable(width="100%", thickness=0.5, color=border_grey, spaceAfter=8))
    elements.append(
        Paragraph(
            f"Payment Status: {pay_display}  |  Thank you for choosing Hotel Room Booking System. This is a computer-generated invoice.",
            subtitle_style,
        )
    )

    doc.build(elements)
    buffer.seek(0)
    return buffer
