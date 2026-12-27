"""Private staging and read-only distribution of ESP32-S3 application images."""
import hashlib
import re
import struct
import tempfile
import time
from pathlib import Path

LIMIT = 2 * 1024 * 1024


def version(value):
    # Only numeric releases can appear in the UI or participate in ordering.
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){2}", value):
        raise ValueError("Invalid release")
    return tuple(map(int, value.split(".")))


def inspect(image):
    """Check the ESP-IDF header, application descriptor, segment bounds and digest."""
    if not 1024 <= len(image) <= LIMIT or image[0] != 0xe9 or image[12:14] != b"\x09\x00":
        raise ValueError("Expected a single S3 application")
    if (image[23] != 1 or image[32:36] != bytes.fromhex("3254cdab") or
            image[80:112].split(b"\0")[0] != b"photoframe" or not 1 <= image[1] <= 16):
        raise ValueError("Unexpected project")
    offset = 24
    for _ in range(image[1]):
        if offset + 8 > len(image):
            raise ValueError("Missing segment")
        offset += 8 + struct.unpack_from("<I", image, offset+4)[0]
    if (offset//16+1)*16+32 != len(image) or hashlib.sha256(image[:-32]).digest() != image[-32:]:
        raise ValueError("Invalid image length or digest")
    release = image[48:80].split(b"\0")[0].decode("ascii")
    if version(release) < (0, 4, 0):
        raise ValueError("Not OTA capable")
    return release


def replace(path, data):
    # Readers see the last valid image or its complete replacement.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    Path(f.name).replace(path)


def staged(root):
    try:
        image = (root / "release.bin").read_bytes()
        return inspect(image), image
    except (OSError, ValueError):
        return "", b""


def reply(root, request):
    """A trial is only acknowledged. A separate check-in confirms successful boot."""
    running = request[1:].split(b"\0")[0].decode("ascii")
    current = version(running)
    payload = b""
    if request[:1] == b"U":
        # Report status without letting a network client delete a staged release.
        stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
        reported = running + " at " + stamp
        replace(root / "last-report", reported.encode())
        release, data = staged(root)
        if release and version(release) > current:
            payload = data
    return struct.pack(">4sI", b"OTA1", len(payload)) + payload
