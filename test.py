import socket
import subprocess
import tempfile
import threading
from pathlib import Path
from photoframe import server
from PIL import Image

# Exercise the actual C decoder with synthetic images and a real loopback socket.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    exe = root / "check"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "check.c", "-o", exe], check=True)

    def accepted(data):
        return subprocess.run([exe], input=data).returncode == 0

    assert server.packet(root, 0) == b""
    img = Image.new("RGB", (1200, 1600))
    for i, color in enumerate(["black", "white", "yellow", "red", "blue", "lime"]):
        img.paste(color, (200*i, 0, 200*i+200, 1600))
    img.save(root / "a.png")
    with server.socketserver.TCPServer(("127.0.0.1", 0), server.Frame) as svc:
        svc.folder = root
        worker = threading.Thread(target=svc.handle_request)
        worker.start()
        with socket.create_connection(svc.server_address, timeout=10) as sock:
            data = sock.makefile("rb").read()
        worker.join()
    assert len(data) == 960012 and accepted(data)
    assert list(data[12:612:100]) == [0, 17, 34, 51, 85, 102]
    assert not accepted(data[:-1])
    assert not accepted(data[:-1] + b"\x00")
    assert not accepted(b"FAIL" + data[4:])
    Image.new("RGB", (10, 12), "white").save(root / "b.png")
    assert server.packet(root, 0, ahead=(1-server.slot(0)%2))[12:] == b"\x11" * 960000
    print("PASS: loopback, ink codes, fragmented reads, truncation, CRC, magic, rotation, empty album")

# Simulate the shared-album transport without any real media, tokens or requests.
from photoframe import album
from io import BytesIO
import json


def jpeg(size, orientation=1):
    """Generate JPEG bytes with camera orientation but no identifying metadata."""
    output = BytesIO()
    exif = Image.Exif()
    exif[274] = orientation
    Image.new("RGB", size, "blue").save(output, format="JPEG", exif=exif)
    return output.getvalue()


def fixture(url, data=None):
    """Exercise first page, duplicate reference, pagination and downloaded bytes."""
    base = "https://" + album.MEDIA + "/pw/"
    if data:
        result = [None, [[0, [base + "square"]], [0, [base + "upright"]]], None]
        return url, json.dumps([["wrb.fr", "snAcKc", json.dumps(result)]]).encode()
    if urlsplit(url).hostname == album.SHORT:
        text = ('"FdrFJe":"123" boq_photosuiserver_test "AH_uQ' + 'x'*21 +
                '" ' + base + 'upright ' + base + 'wide')
        return "https://" + album.PHOTO + "/share/fixture", text.encode()
    name = url.split("/")[-1].split("=")[0]
    return url, {"square": jpeg((30, 30)), "wide": jpeg((40, 30)),
                 "upright": jpeg((40, 30), 6)}[name]


from urllib.parse import urlsplit
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    # Directly supplied files must also obey the post-EXIF portrait rule.
    (root / "wide.jpg").write_bytes(jpeg((40, 30)))
    (root / "square.jpg").write_bytes(jpeg((40, 40)))
    (root / "rotated.jpg").write_bytes(jpeg((30, 40), 8))
    assert not server.packet(root, 0)
    secret = "https://" + album.SHORT + "/fixture"
    album.sync(root, secret, fixture)
    cached = list(root.glob("*.skip"))
    assert len(cached) == 2
    assert len(server.packet(root, 0)) == 960012
    # No second download for cached media. Network failures leave files intact.
    def cached_only(url, data=None):
        assert urlsplit(url).hostname != album.MEDIA
        return fixture(url, data)
    album.sync(root, secret, cached_only)
    try:
        album.sync(root, secret, lambda *_: ("https://untrusted.invalid/", b""))
    except ValueError:
        pass
    else:
        raise AssertionError("untrusted album target accepted")
    assert len(server.packet(root, 0)) == 960012
    print("PASS: EXIF, portrait only, pagination, cache reuse, blocked destination, retention")

# Verify the setup UI never echoes submitted fields and rejects direct clients.
import sys
import http.client
from urllib.parse import urlencode
sys.path.insert(0, str(Path(__file__).parent / "photoframe"))
import setup_ui as ui
with tempfile.TemporaryDirectory() as tmp:
    ui.DATA = ui.CACHE = Path(tmp)
    assert not ui.Ingress.verify_request(None, None, ("127.0.0.1", 1))
    with ui.http.server.HTTPServer(("127.0.0.1", 0), ui.Setup) as web:
        def submit(token):
            worker = threading.Thread(target=web.handle_request)
            worker.start()
            conn = http.client.HTTPConnection(*web.server_address, timeout=4)
            conn.request("POST", "/", urlencode({"csrf": token, "album": secret}))
            body = conn.getresponse().read()
            conn.close()
            worker.join()
            assert secret.encode() not in body
        submit("invalid")
        assert not (ui.DATA / ui.ALBUM).exists()
        submit(ui.TOKEN)
        assert (ui.DATA / ui.ALBUM).stat().st_mode & 0o777 == 0o600
        print("PASS: ingress isolation, CSRF rejection, private storage, no secret echo")

# Friday to Monday is one step, even across both US daylight saving changes.
from datetime import datetime
from zoneinfo import ZoneInfo
def scheduled(day, hour, minute=0):
    moment = datetime.fromisoformat(day).replace(hour=hour, minute=minute,
                                                tzinfo=ZoneInfo("America/Los_Angeles"))
    return server.slot(moment.timestamp())


for friday, monday in [("2027-03-12", "2027-03-15"), ("2027-11-05", "2027-11-08")]:
    end = scheduled(friday, 17)
    assert end == scheduled(friday, 9) + 16
    assert scheduled(monday, 8, 59) == end == scheduled(friday, 21)
    assert scheduled(monday, 9) == end + 1
    assert scheduled(monday, 9, 30) == end + 2
print("PASS: Seattle business slots, weekends and DST")

# Run the firmware's cache and clock logic with simulated flash failures.
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "cache_test"
    subprocess.run(["cc", "-I.", "-O2", "-Wall", "-Werror", "-std=c11",
                    "cache_test.c", "-o", exe], check=True)
    subprocess.run([exe], check=True)
    print("PASS: flash cycling, corruption, interrupted writes, firmware DST timer")

# A login link must be local to the expected Tailscale approval endpoint.
from unittest.mock import patch
with tempfile.TemporaryDirectory() as tmp:
    ui.DATA = Path(tmp)
    (ui.DATA / "login").touch()
    with patch.object(ui, "ts", return_value='{"AuthURL":"https://invalid.example/a/test"}'):
        assert "href=" not in ui.login_link()
    with patch.object(ui, "ts", return_value='{"AuthURL":"https://login.tailscale.com/a/fixture"}'):
        assert "Authorize photo-server" in ui.login_link()
    print("PASS: device approval origin validation")

# Test the actual multipart UI and TCP update protocol. Use the ESP-IDF output
# when available and a synthetic, structurally valid fixture on a fresh checkout.
import hashlib
import struct
import socketserver
from photoframe import ota

binary = Path("firmware/build/photoframe.bin")
if binary.exists():
    release_image = binary.read_bytes()
else:
    fake = bytearray(1056)
    fake[0:2] = bytes([0xe9, 1])
    fake[12], fake[23] = 9, 1
    struct.pack_into("<I", fake, 28, 988)
    fake[32:36] = bytes.fromhex("3254cdab")
    fake[48:53] = b"0.4.0"
    fake[80:90] = b"photoframe"
    fake[-32:] = hashlib.sha256(fake[:-32]).digest()
    release_image = bytes(fake)

release = ota.inspect(release_image)
with tempfile.TemporaryDirectory() as tmp:
    ui.CACHE = ui.DATA = Path(tmp)
    with ui.http.server.HTTPServer(("127.0.0.1", 0), ui.Setup) as web:
        def upload(image, csrf):
            # Preserve arbitrary binary bytes including embedded CRLF.
            body = (b'--testboundary\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n' +
                    csrf.encode() + b'\r\n--testboundary\r\nContent-Disposition: form-data; '
                    b'name="firmware"; filename="ota.bin"\r\nContent-Type: application/octet-stream\r\n\r\n' +
                    image + b'\r\n--testboundary--\r\n')
            worker = threading.Thread(target=web.handle_request)
            worker.start()
            conn = http.client.HTTPConnection(*web.server_address, timeout=6)
            conn.request("POST", "/", body, {"Content-Type":"multipart/form-data; boundary=testboundary"})
            response = conn.getresponse().read()
            conn.close()
            worker.join()
            return response

        upload(release_image, "wrong")
        assert ota.staged(ui.DATA)[0] == ""
        assert b"Staged firmware" in upload(release_image, ui.TOKEN)
        for invalid in (release_image[:-1], release_image + b"x", b"PK" + release_image[2:],
                        release_image[:580] + b"bad" + release_image[583:]):
            assert b"Invalid firmware" in upload(invalid, ui.TOKEN)
        assert ota.staged(ui.DATA)[1] == release_image

    with socketserver.TCPServer(("127.0.0.1", 0), server.Frame) as srv:
        srv.ota_root = ui.DATA
        def check(command, version):
            worker = threading.Thread(target=srv.handle_request)
            worker.start()
            with socket.create_connection(srv.server_address, timeout=4) as sock:
                sock.sendall(command + version.encode().ljust(32,b"\0"))
                data = sock.makefile("rb").read()
            worker.join()
            assert data[:8] == struct.pack(">4sI", b"OTA1", len(data)-8)
            return data[8:]

        assert not check(b"T",release)
        assert not (ui.DATA / "last-report").exists()
        assert check(b"U","0.3.9") == release_image
        assert not check(b"U",release)
        assert (ui.DATA / "last-report").read_text().startswith(release+" at ")
        assert not check(b"U","999.0.0")
    print("PASS: OTA upload, CSRF, corruption, TCP delivery, trial, check-in and downgrade rejection")

# Use only synthetic files to verify pagination, metadata stripping and isolation.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for i in range(25):
        (root / f"{i:064x}.jpg").write_bytes(jpeg((600, 900)))
    (root / "private.jpg").write_bytes(b"not a managed image")
    gallery = ui.gallery
    ids = list(gallery.catalog(root))
    assert len(ids) == 25
    assert gallery.view("gallery-1", root)[1].count(b"<img ") == 24
    assert gallery.view("gallery-2", root)[1].count(b"<img ") == 1
    assert b"25 of 25" in gallery.view("view-"+ids[-1], root)[1]
    for kind, height in [("thumb",540),("image",900)]:
        mime, payload = gallery.view(kind+"-"+ids[0], root)
        with Image.open(BytesIO(payload)) as photo:
            assert mime == "image/jpeg" and photo.height == height and not photo.getexif()
    for route in ["image-../private.jpg","image-private.jpg","gallery-3","thumb-nope"]:
        try:
            gallery.view(route, root)
        except KeyError:
            continue
        raise AssertionError("Invalid gallery route accepted")
    print("PASS: gallery pagination, image sizes, metadata and path isolation")

# Exercise removal and undo over the same HTTP path as the gallery. Never
# modify the live album or any real photos during a test.
with tempfile.TemporaryDirectory() as tmp:
    ui.CACHE = root = Path(tmp)
    album.sync(root, secret, fixture)
    original = next(root.glob("*.jpg"))
    second = root / ("b"*64 + ".jpg")
    second.write_bytes(jpeg((40, 50)))
    keys = list(gallery.catalog(root))
    with ui.http.server.HTTPServer(("127.0.0.1", 0), ui.Setup) as web:
        def curate(**fields):
            worker = threading.Thread(target=web.handle_request)
            worker.start()
            conn = http.client.HTTPConnection(*web.server_address, timeout=5)
            body = urlencode({"page": "1", "csrf": ui.TOKEN, **fields}, doseq=True)
            conn.request("POST", "/curate", body)
            response = conn.getresponse()
            response.read()
            conn.close()
            worker.join()
            return response.status

        assert curate(photo=["../private"]) == 409
        assert curate(photo=keys, csrf="invalid") != 303
        assert len(gallery.catalog(root)) == 2
        assert curate(photo=keys) == 303
        assert not gallery.catalog(root)
        album.sync(root, secret, cached_only)
        assert not gallery.catalog(root)
        assert curate(undo="1") == 303 and ui.sync_now.is_set()
        album.sync(root, secret, fixture)
        assert original.exists() and not album.exclusions(root)
        assert curate(photo=[next(iter(gallery.catalog(root)))]) == 303
        assert not original.exists()
    print("PASS: bulk and individual removal, sync exclusion, undo and invalid requests")

# Keep the running page and release notes aligned with Supervisor's manifest.
import re
app_dir = Path(__file__).parent / "photoframe"
app_version = re.search(r'^version: "([^"]+)"', (app_dir / "config.yaml").read_text(), re.M)[1]
assert f"Home Assistant app · {app_version}</p>" in (app_dir / "setup_ui.py").read_text()
assert (app_dir / "CHANGELOG.md").read_text().startswith("## " + app_version + "\n")
print("PASS: app version and release notes")

# A state file alone preserves enrollment but leaves Tailnet Lock in memory.
startup = (app_dir / "run.sh").read_text()
assert "--state=/data/tailscaled.state " in startup
assert "--statedir=/data/tailscale " in startup
assert "/data/tailscale " in startup.split("tailscaled --", 1)[0]
print("PASS: persistent Tailscale state paths")

# The tunnel can never route to the setup page, even with a valid origin key.
from photoframe import delivery
import http.client
import secrets
from cryptography import x509

with tempfile.TemporaryDirectory() as directory:
    ui.DATA = Path(directory)
    delivery.initialize(ui.DATA, ui.save)
    assert x509.load_pem_x509_csr(delivery.csr(ui.DATA)).is_signature_valid
    with delivery.http.server.HTTPServer(("127.0.0.1", 0), delivery.Delivery) as origin:
        origin.folder = ui.DATA
        origin.secret = secrets.token_hex(32)
        threading.Thread(target=origin.serve_forever, daemon=True).start()
        def request(path, credential=""):
            client = http.client.HTTPConnection(*origin.server_address, timeout=10)
            client.request("GET", path, headers={"Authorization": "Bearer "+credential})
            response = client.getresponse()
            assert "no-store" in response.getheader("Cache-Control")
            return response.status, response.read()
        assert request("/v1/current")[0] == 403
        assert request("/pairing", origin.secret)[0] == 404
        assert request("/v1/current", origin.secret)[0] == 503
        Image.new("RGB", (90, 120), "red").save(ui.DATA/"test.png")
        for route in ("/v1/current", "/v1/next"):
            code, data = request(route, origin.secret)
            assert code == 200 and data[:4] == b"PF01" and len(data) == 960012
        origin.shutdown()
print("PASS origin authentication, route isolation, pairing CSR and both packets")
