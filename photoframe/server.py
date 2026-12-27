"""Single-client photo service. Only the local Tailscale proxy reaches this listener."""
import threading
import socketserver
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import struct
import sys
import time
import zlib
from pathlib import Path
from PIL import Image, ImageOps

if __package__:
    from . import ota
else:
    import ota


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


class Frame(socketserver.BaseRequestHandler):
    # Each short-lived connection sends one complete frame.
    def handle(self):
        self.request.settimeout(30)
        try:
            # Legacy clients wait for a frame. A second connection can request
            # tomorrow's or the next slot's image for the device cache.
            self.request.settimeout(0.75)
            try:
                command = self.request.recv(1)
                if command in (b"U", b"T") and hasattr(self.server, "ota_root"):
                    # Read the 32-byte ESP app version even across fragmented TCP.
                    data = bytearray(command)
                    while len(data) < 33:
                        part = self.request.recv(33-len(data))
                        if not part:
                            return
                        data.extend(part)
                    self.request.settimeout(60)
                    self.request.sendall(ota.reply(self.server.ota_root, bytes(data)))
                    return
                ahead = int(command == b"N")
            except TimeoutError:
                ahead = 0
            self.request.settimeout(30)
            self.request.sendall(packet(self.server.folder, int(time.time()), ahead))
        except (OSError, ValueError):
            pass


if __name__ == "__main__":
    folder = Path(sys.argv[1]).resolve(strict=True)
    if "--sync" in sys.argv:
        # Network timeouts during Google sync must never block frame requests.
        import album
        threading.Thread(target=album.worker, args=(folder,), daemon=True).start()
    # Only the local Tailscale proxy should reach this listener.
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", 8080), Frame) as service:
        service.folder = folder
        service.serve_forever()
