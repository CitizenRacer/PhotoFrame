"""Single-client photo service. Bind only to loopback or a Tailscale IPv4 address."""
import ipaddress
import socketserver
import struct
import sys
import time
import zlib
from pathlib import Path
from PIL import Image, ImageOps

INKS = [0, 1, 2, 3, 5, 6]
PALETTE = Image.new("P", (1, 1))
PALETTE.putpalette(bytes.fromhex("000000 ffffff ffff00 ff0000 0000ff 00ff00"))
CODES = bytes(INKS + [0] * 250)


def render(path):
    with Image.open(path) as src:
        rgb = ImageOps.exif_transpose(src).convert("RGB")
    fitted = ImageOps.fit(rgb, (1200, 1600), Image.Resampling.LANCZOS)
    indexed = fitted.quantize(palette=PALETTE, dither=Image.Dither.FLOYDSTEINBERG)
    pixels = indexed.tobytes().translate(CODES)
    return bytes(a << 4 | b for a, b in zip(pixels[::2], pixels[1::2]))


def packet(folder, now):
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
    def handle(self):
        self.request.settimeout(30)
        try:
            self.request.sendall(packet(self.server.folder, int(time.time())))
        except OSError:
            pass


if __name__ == "__main__":
    folder = Path(sys.argv[1]).resolve(strict=True)
    host = sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1"
    if host != "127.0.0.1" and ipaddress.ip_address(host) not in ipaddress.ip_network("100.64.0.0/10"):
        raise SystemExit("Expected loopback or a tailnet IPv4 address")
    with socketserver.TCPServer((host, 8080), Frame) as service:
        service.folder = folder
        service.serve_forever()
