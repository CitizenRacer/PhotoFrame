"""Single-client photo service. Only the local Tailscale proxy reaches this listener."""
import threading
import socketserver
import struct
import sys
import time
import zlib
from pathlib import Path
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


def packet(folder, now):
    # Ignore partial downloads. Try the next photo on corruption or a cache race.
    photos = sorted(p for p in folder.iterdir() if p.is_file() and
                    not p.is_symlink() and p.suffix.lower() in {".jpeg", ".jpg", ".png"})
    if not photos:
        return b""
    for offset in range(len(photos)):
        try:
            data = render(photos[(now // 10800 + offset) % len(photos)])
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
        return struct.pack(">4sII", b"PF01", len(data), zlib.crc32(data)) + data
    return b""


class Frame(socketserver.BaseRequestHandler):
    # Each short-lived connection sends one complete frame.
    def handle(self):
        self.request.settimeout(30)
        try:
            self.request.sendall(packet(self.server.folder, int(time.time())))
        except OSError:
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
