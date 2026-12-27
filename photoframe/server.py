"""Render the current and next ESPHome photo packets for the private HTTP origin."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import struct
import zlib
from PIL import Image, ImageOps


# Panel index 4 is reserved. Pillow uses contiguous palette indices.
INKS = [0, 1, 2, 3, 5, 6]
PALETTE = Image.new("P", (1, 1))
PALETTE.putpalette(bytes.fromhex("000000 ffffff ffff00 ff0000 0000ff 00ff00"))
CODES = bytes(INKS + [0] * 250)


def portrait(src):
    """Camera orientation is authoritative, even when JPEG dimensions disagree."""
    upright = ImageOps.exif_transpose(src)
    if upright.width >= upright.height:
        raise ValueError("Only portrait photographs are eligible")
    return upright.convert("RGB")


def render(path):
    """Map an upright portrait to two panel pixels per byte, left pixel first."""
    with Image.open(path) as src:
        rgb = portrait(src)
    fitted = ImageOps.fit(rgb, (1200, 1600), Image.Resampling.LANCZOS)
    indexed = fitted.quantize(palette=PALETTE, dither=Image.Dither.FLOYDSTEINBERG)
    pixels = indexed.tobytes().translate(CODES)
    return bytes(a << 4 | b for a, b in zip(pixels[::2], pixels[1::2]))


def slot(now):
    """Count Seattle business half-hours. Keep the Friday index over weekends."""
    local = datetime.fromtimestamp(now, ZoneInfo("America/Los_Angeles"))
    day = local.date()
    minutes = local.hour * 60 + local.minute
    if minutes < 540 or day.weekday() >= 5:
        day -= timedelta(days=1)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        minutes = 1020
    # A Monday epoch keeps consecutive weekdays contiguous across DST changes.
    weeks, weekday = divmod((day - datetime(1970, 1, 5).date()).days, 7)
    return (weeks * 5 + weekday) * 17 + min(16, (minutes - 540) // 30)


def packet(folder, now, ahead=0):
    # Ignore partial downloads. Try the next photo on corruption or a cache race.
    photos = sorted(p for p in folder.iterdir() if p.is_file() and
                    not p.is_symlink() and p.suffix.lower() in {".jpeg", ".jpg", ".png"})
    if not photos:
        return b""
    index = slot(now) + ahead
    for offset in range(len(photos)):
        try:
            data = render(photos[(index + offset) % len(photos)])
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
        return struct.pack(">4sII", b"PF01", len(data), zlib.crc32(data)) + data
    return b""
