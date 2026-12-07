"""
Setup utility to fetch royalty-free hotel/room/amenity photos once at setup,
compress/resize them locally, generate 400px thumbnails, and write CREDITS.md.

Falls back cleanly to Pillow-generated local artwork when offline so the
application always runs without external network dependencies.
"""

import os
import time
import urllib.error
import urllib.request
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG_ROOT = os.path.join(BASE_DIR, "static", "img")

# Curated royalty-free Unsplash image IDs (direct images.unsplash.com URLs, no API key required)
MEDIA_ASSETS = [
    # Hero images (max width 1600)
    {
        "folder": "hero",
        "filename": "lobby-hero.jpg",
        "title": "Grand Hotel Lobby",
        "subtitle": "Timeless Elegance & Warm Hospitality",
        "url": "https://images.unsplash.com/photo-1566073771259-6a8506099945?auto=format&fit=crop&w=1600&q=85",
        "photographer": "Valeriia Bugaiova",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1600,
        "palette": ((92, 22, 34), (139, 35, 50), (212, 175, 55)),
    },
    {
        "folder": "hero",
        "filename": "exterior-hero.jpg",
        "title": "Evening Hotel Courtyard",
        "subtitle": "Luxury Stays in the Heart of the City",
        "url": "https://images.unsplash.com/photo-1542314831-068cd1dbfeeb?auto=format&fit=crop&w=1600&q=85",
        "photographer": "Sara Dubler",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1600,
        "palette": ((74, 18, 28), (120, 32, 46), (197, 155, 39)),
    },
    # Room photos (max width 1000)
    {
        "folder": "rooms",
        "filename": "standard-1.jpg",
        "title": "Standard Room",
        "subtitle": "Cozy Queen Bed • City View",
        "url": "https://images.unsplash.com/photo-1631049307264-da0ec9d70304?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Point3D Commercial Imaging",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((125, 36, 50), (168, 72, 84), (212, 175, 55)),
    },
    {
        "folder": "rooms",
        "filename": "standard-2.jpg",
        "title": "Standard Twin",
        "subtitle": "Crisp Linens • Work Desk",
        "url": "https://images.unsplash.com/photo-1595576508898-0ad5c879a061?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Christopher Jolly",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((110, 32, 45), (154, 62, 74), (212, 175, 55)),
    },
    {
        "folder": "rooms",
        "filename": "deluxe-1.jpg",
        "title": "Deluxe King Room",
        "subtitle": "Plush Bedding • Private Lounge",
        "url": "https://images.unsplash.com/photo-1611892440504-42a792e24d32?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Vojtech Bruzek",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((104, 26, 40), (148, 48, 62), (222, 184, 72)),
    },
    {
        "folder": "rooms",
        "filename": "deluxe-2.jpg",
        "title": "Deluxe Corner Room",
        "subtitle": "Floor-to-Ceiling Windows",
        "url": "https://images.unsplash.com/photo-1590490360182-c33d57733427?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Francesca Tosolini",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((98, 25, 38), (142, 46, 60), (212, 175, 55)),
    },
    {
        "folder": "rooms",
        "filename": "suite-1.jpg",
        "title": "Executive Suite",
        "subtitle": "Separate Living Area • Balcony",
        "url": "https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Roberto Nickson",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((84, 20, 32), (130, 36, 52), (229, 193, 88)),
    },
    {
        "folder": "rooms",
        "filename": "suite-2.jpg",
        "title": "Heritage Suite",
        "subtitle": "King Canopy • Marble Bath",
        "url": "https://images.unsplash.com/photo-1578683010236-d716f9a3f461?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Rhema Kallianpur",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((76, 18, 30), (124, 34, 48), (229, 193, 88)),
    },
    {
        "folder": "rooms",
        "filename": "family-1.jpg",
        "title": "Family Room",
        "subtitle": "Spacious Twin & Queen Layout",
        "url": "https://images.unsplash.com/photo-1566665797739-1674de7a421a?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Reisetopia",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((118, 34, 48), (160, 64, 76), (212, 175, 55)),
    },
    {
        "folder": "rooms",
        "filename": "family-2.jpg",
        "title": "Family Connecting Suite",
        "subtitle": "Up to 5 Guests • Lounge Seating",
        "url": "https://images.unsplash.com/photo-1596394516093-501ba68a0ba6?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Chastity Cortijo",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((108, 30, 44), (152, 56, 68), (212, 175, 55)),
    },
    {
        "folder": "rooms",
        "filename": "presidential-1.jpg",
        "title": "Presidential Suite",
        "subtitle": "Panoramic Terrace • Butler Service",
        "url": "https://images.unsplash.com/photo-1618773928121-c32242e63f39?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Sasha Kaunas",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((62, 13, 22), (107, 27, 41), (241, 208, 107)),
    },
    {
        "folder": "rooms",
        "filename": "presidential-2.jpg",
        "title": "Royal Penthouse Wing",
        "subtitle": "Private Dining • Spa Bath",
        "url": "https://images.unsplash.com/photo-1591088398332-8a7791972843?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Steven Ungermann",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((56, 12, 20), (98, 24, 38), (241, 208, 107)),
    },
    # Amenities (max width 1000)
    {
        "folder": "amenities",
        "filename": "pool.jpg",
        "title": "Infinity Pool",
        "subtitle": "Heated Rooftop Pool & Cabanas",
        "url": "https://images.unsplash.com/photo-1571896349842-33c89424de2d?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Manuel Moreno",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((28, 72, 92), (48, 105, 128), (212, 175, 55)),
    },
    {
        "folder": "amenities",
        "filename": "dining.jpg",
        "title": "Fine Dining",
        "subtitle": "Artisanal Breakfast & Chef Tasting",
        "url": "https://images.unsplash.com/photo-1414235077428-338989a2e8c0?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Jay Wennington",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((88, 24, 34), (132, 42, 54), (212, 175, 55)),
    },
    {
        "folder": "amenities",
        "filename": "spa.jpg",
        "title": "Wellness Spa",
        "subtitle": "Aromatherapy & Thermal Lounge",
        "url": "https://images.unsplash.com/photo-1540555700478-4be289fbecef?auto=format&fit=crop&w=1000&q=85",
        "photographer": "Jared Rice",
        "source": "Unsplash",
        "license": "Unsplash License (Free to use)",
        "max_width": 1000,
        "palette": ((76, 48, 42), (118, 78, 66), (212, 175, 55)),
    },
]


def _load_font(size):
    for candidate in (
        r"C:\Windows\Fonts\georgia.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        "DejaVuSerif-Bold.ttf",
        "DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, size)
        except (OSError, IOError):
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _generate_fallback_image(asset, width, height):
    """Create a rich maroon/cream/gold architectural illustration locally via Pillow."""
    c_start, c_end, accent = asset["palette"]
    img = Image.new("RGB", (width, height), c_start)
    draw = ImageDraw.Draw(img)

    # Vertical smooth gradient
    for y in range(height):
        ratio = y / max(height - 1, 1)
        r = int(c_start[0] * (1 - ratio) + c_end[0] * ratio)
        g = int(c_start[1] * (1 - ratio) + c_end[1] * ratio)
        b = int(c_start[2] * (1 - ratio) + c_end[2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Subtle architectural frame & bed/interior silhouette
    pad = int(width * 0.05)
    draw.rectangle([pad, pad, width - pad, height - pad], outline=accent, width=3)
    draw.rectangle([pad + 12, pad + 12, width - pad - 12, height - pad - 12], outline=(250, 247, 242), width=1)

    # Warm cream interior floor band
    floor_y = int(height * 0.68)
    draw.rectangle([pad + 13, floor_y, width - pad - 13, height - pad - 13], fill=(48, 14, 21))

    # Stylized bed / sofa centerpiece
    cx = width // 2
    bed_w = int(width * 0.44)
    bed_h = int(height * 0.22)
    bx1, by1 = cx - bed_w // 2, floor_y - bed_h + 18
    bx2, by2 = cx + bed_w // 2, floor_y + 24
    draw.rounded_rectangle([bx1, by1 - 26, bx2, by2], radius=14, fill=(72, 22, 32), outline=accent, width=2)
    draw.rounded_rectangle([bx1 - 10, by1 + 24, bx2 + 10, by2 + 18], radius=10, fill=(250, 247, 242))
    draw.rounded_rectangle([bx1 - 10, by1 + 48, bx2 + 10, by2 + 18], radius=8, fill=accent)

    # Pillows
    pw = int(bed_w * 0.36)
    draw.rounded_rectangle([bx1 + 20, by1 + 6, bx1 + 20 + pw, by1 + 32], radius=8, fill=(255, 255, 255))
    draw.rounded_rectangle([bx2 - 20 - pw, by1 + 6, bx2 - 20, by1 + 32], radius=8, fill=(255, 255, 255))

    # Typography overlay
    title_font = _load_font(max(24, width // 22))
    sub_font = _load_font(max(14, width // 46))
    draw.text((pad + 34, pad + 32), asset["title"].upper(), font=title_font, fill=(250, 247, 242))
    draw.text((pad + 34, pad + 38 + max(28, width // 20)), asset["subtitle"], font=sub_font, fill=accent)

    return img


def _download_bytes(url, retries=2, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "HotelRoomBookingSetup/1.0"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    return resp.read()
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt < retries:
                time.sleep(0.75)
    return None


def _save_resized_with_thumb(pil_img, dest_path, thumb_path, max_width):
    img = pil_img.convert("RGB")
    if img.width > max_width:
        ratio = max_width / float(img.width)
        new_h = max(1, int(img.height * ratio))
        img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)

    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    img.save(dest_path, format="JPEG", quality=80, optimize=True)

    thumb = img.copy()
    if thumb.width > 400:
        t_ratio = 400 / float(thumb.width)
        thumb = thumb.resize((400, max(1, int(thumb.height * t_ratio))), Image.Resampling.LANCZOS)
    os.makedirs(os.path.dirname(thumb_path), exist_ok=True)
    thumb.save(thumb_path, format="JPEG", quality=78, optimize=True)


def run_fetch(force=False):
    credits_rows = []
    downloaded_count = 0
    fallback_count = 0
    skipped_count = 0

    for asset in MEDIA_ASSETS:
        folder_dir = os.path.join(IMG_ROOT, asset["folder"])
        dest_path = os.path.join(folder_dir, asset["filename"])
        thumb_path = os.path.join(folder_dir, "thumbs", asset["filename"])

        if os.path.isfile(dest_path) and os.path.isfile(thumb_path) and not force:
            skipped_count += 1
            credits_rows.append((asset, "Cached locally"))
            continue

        raw_bytes = _download_bytes(asset["url"])
        pil_img = None
        origin_note = ""

        if raw_bytes:
            try:
                pil_img = Image.open(BytesIO(raw_bytes))
                pil_img.load()
                downloaded_count += 1
                origin_note = f"{asset['source']} — Photo by {asset['photographer']} ({asset['license']})"
            except Exception:
                pil_img = None

        if pil_img is None:
            w = asset["max_width"]
            h = int(w * (0.5625 if asset["folder"] == "hero" else 0.625))
            pil_img = _generate_fallback_image(asset, w, h)
            fallback_count += 1
            origin_note = "Local Pillow-generated artwork (offline setup fallback)"

        _save_resized_with_thumb(pil_img, dest_path, thumb_path, asset["max_width"])
        credits_rows.append((asset, origin_note))

    credits_path = os.path.join(IMG_ROOT, "CREDITS.md")
    lines = [
        "# Hotel Media & Photo Credits",
        "",
        "All images are stored and served locally under `static/img/` so the application runs completely offline.",
        "",
        "| File | Title | Source / License |",
        "|---|---|---|",
    ]
    for asset, origin_note in credits_rows:
        rel = f"static/img/{asset['folder']}/{asset['filename']}"
        if origin_note == "Cached locally":
            origin_note = f"{asset['source']} — Photo by {asset['photographer']} ({asset['license']}) [or offline local asset]"
        lines.append(f"| `{rel}` | {asset['title']} | {origin_note} |")

    with open(credits_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(
        f"Media setup complete: {downloaded_count} downloaded, "
        f"{fallback_count} local Pillow fallbacks, {skipped_count} skipped (already present)."
    )


if __name__ == "__main__":
    import sys

    run_fetch(force="--force" in sys.argv)
