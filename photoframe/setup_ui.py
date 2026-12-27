"""Supervisor-only setup and diagnostics. Stored credentials are write-only."""
import http.server
import html as markup
import ota
import delivery
import gallery
from email.parser import BytesParser
from email.policy import default
import ipaddress
import json
import re
import secrets
import socketserver
import subprocess
import tempfile
import threading
import time
import zlib
from pathlib import Path
from urllib.parse import parse_qs

from PIL import Image
import album
import server

DATA = Path("/data")
CACHE = DATA / "cache"
ALBUM = "GOOGLE_PHOTOS_ALBUM_URL"
KEY = "TS_AUTHKEY"
TOKEN = secrets.token_hex(32)
sync_now = threading.Event()
enroll = threading.Event()
status = {"sync": "Waiting for album", "vpn": "Legacy Tailscale inactive"}


def location(name):
    # Existing read-only configuration files remain supported.
    local = DATA / name
    return local if local.exists() else Path("/config") / name


def save(name, value):
    """Atomic private write. A power loss must not leave a partial credential."""
    with tempfile.NamedTemporaryFile(dir=DATA, delete=False, mode="w") as tmp:
        tmp.write(value)
    Path(tmp.name).replace(DATA / name)


def self_test():
    """Exercise orientation, palette packing and checksum without touching the cache."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        Image.new("RGB", (60, 40), "red").save(folder / "wide.png")
        if server.packet(folder, 0):
            raise RuntimeError("Orientation check failed")
        Image.new("RGB", (30, 40), "red").save(folder / "portrait.png")
        data = server.packet(folder, 0)
        if (data[:4] != b"PF01" or data[12:] != b"\x33" * 960000 or
                int.from_bytes(data[8:12], "big") != zlib.crc32(data[12:])):
            raise RuntimeError("Frame check failed")
    print("Synthetic portrait, landscape exclusion and CRC passed")


def refresh():
    """An album can be synced and checked before network enrollment."""
    while True:
        sync_now.clear()
        source = location(ALBUM)
        if source.is_file():
            status["sync"] = "Syncing"
            try:
                album.sync(CACHE, source.read_text().strip(), album.fetcher())
                status["sync"] = "Last sync succeeded at " + time.strftime("%H:%M UTC", time.gmtime())
            except Exception:
                # Exceptions can contain redirected URLs or response data.
                status["sync"] = "Album unavailable or empty. Check link and retry."
        sync_now.wait(3600)


def ts(*args):
    # Suppress CLI diagnostics since login instructions can contain bearer links.
    return subprocess.run(["tailscale", *args], capture_output=True, check=True,
                          timeout=75, text=True).stdout


def login_link():
    """Show only the official device approval page, inside authenticated ingress."""
    if not (DATA / "login").exists():
        return ""
    try:
        target = json.loads(ts("status", "--json")).get("AuthURL", "")
        if re.fullmatch(r"https://login[.]tailscale[.]com/a/[A-Za-z0-9_-]+", target):
            return ('<p><a target="_blank" rel="noopener noreferrer" href="' +
                    target + '">Authorize photo-server in Tailscale</a></p>')
    except Exception:
        pass
    return "<p>Waiting for Tailscale. Refresh status shortly.</p>"


def network():
    """Never start the TCP listener until enrollment completes."""
    enabled = DATA / "enrolled"
    login = DATA / "login"
    while True:
        enroll.clear()
        key = location(KEY)
        if key.is_file() or enabled.exists() or login.exists():
            try:
                status["vpn"] = "Connecting"
                args = ["up", "--hostname=photo-server", "--accept-dns=false", "--timeout=60s"]
                if key.is_file() and (not enabled.exists() or key.parent == DATA):
                    args.append("--auth-key=file:" + str(key))
                elif login.exists() or (DATA / "tagged").exists():
                    # The admin approves the device directly in Tailscale.
                    # Keep the tag on subsequent boots to preserve identity.
                    args.append("--advertise-tags=tag:photo-server")
                    args[3] = "--timeout=10m"
                subprocess.run(["tailscale", *args], capture_output=True,
                               check=True, timeout=615)
                if login.exists():
                    (DATA / "tagged").touch()
                    login.unlink(missing_ok=True)
                ip = ipaddress.IPv4Address(ts("ip", "-4").strip())
                enabled.touch()
                (DATA / KEY).unlink(missing_ok=True)
                ts("serve", "--bg", "--tcp=8080", "tcp://127.0.0.1:8080")
                with socketserver.TCPServer(("127.0.0.1", 8080), server.Frame) as service:
                    service.folder = CACHE
                    service.ota_root = DATA
                    status["vpn"] = "Server enrolled at " + str(ip)
                    service.serve_forever()
            except Exception:
                status["vpn"] = "Connection failed. Check enrollment and Serve permissions."
        # Do not generate a sequence of fresh login URLs when nobody is present.
        if status["vpn"].startswith("Connection failed"):
            login.unlink(missing_ok=True)
        enroll.wait(120)


class Setup(http.server.BaseHTTPRequestHandler):
    # Ignore spoofable forwarded headers. Only the Supervisor can reach this UI.
    def log_message(self, *args):
        pass

    def page(self, note=""):
        count = len(gallery.catalog(CACHE))
        release, image = ota.staged(DATA)
        report = DATA / "last-report"
        last = markup.escape(report.read_text()) if report.exists() else "No check-in yet"
        html = f"""<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>PhotoFrame</title><style>body{{font:17px/1.5 system-ui;max-width:38em;margin:4% auto;
        padding:1em;color:#193342;background:#f4f8fa}}input,button{{padding:.7em;font:inherit}}
        input[type=password]{{width:92%}}button{{background:#146258;color:white;border:0;
        border-radius:.4em}}label{{display:block;margin:1em 0}}</style>
        <h1>PhotoFrame</h1><p>Home Assistant app · 0.5.2</p><p>Synthetic portrait conversion and checksum passed.</p>
        <p>Portraits cached: {count}<br>{status['sync']}<br>{status['vpn']}</p>
        <p><a style="display:inline-block;padding:.75em 1em;background:#146258;color:white;
        border-radius:.5em;text-decoration:none" href="gallery-1">Browse cached photos →</a></p>
        <section><h2>Cloudflare mTLS</h2>
        <p>Pairing certificate {"installed" if (DATA/"frame-cert.pem").is_file() else "pending"}.
        <a href="frame.csr">Download certificate request</a></p>
        <form method="post" action="certificate"><input type="hidden" name="csrf" value="{TOKEN}">
        <textarea name="cert" placeholder="Cloudflare client certificate (PEM)" required></textarea>
        <button>Install certificate</button></form>
        <form method="post" action="probe"><input type="hidden" name="csrf" value="{TOKEN}">
        <button>Test secure delivery</button></form>
        <form method="post" action="pairing"><input type="hidden" name="csrf" value="{TOKEN}">
        <p>Keep the pairing file private. It contains the device key. Delete it after USB setup.</p>
        <button>Download USB pairing file</button></form></section>
        <details><summary>Legacy Tailscale firmware</summary>
        <p>Last reported version: {last}<br>Staged release: {release or "None"}</p>
        <p>Updates install on the next scheduled wake. Use a trusted PhotoFrame OTA .bin file.</p>
        <form method="post" enctype="multipart/form-data">
        <input type="hidden" name="csrf" value="{TOKEN}">
        <input type="file" name="firmware" accept=".bin" required>
        <button>Queue update</button></form>
        <form method="post"><input type="hidden" name="csrf" value="{TOKEN}">
        <button name="cancel" value="yes">Clear staged release</button></form></details>
        {login_link()}
        <strong>{note}</strong><form method="post" autocomplete="off">
        <input type="hidden" name="csrf" value="{TOKEN}">
        <label>Google Photos album link<input name="album" type="password" autocomplete="new-password"></label>
        <label>One-use server auth key (optional)<input name="key" type="password" autocomplete="new-password"></label>
        <label><input type="checkbox" name="restricted"> I verified the Tailscale access policy.</label>
        <p>Leave fields blank to keep existing settings. Album sync works without Tailscale.</p>
        <button name="connect" value="yes">Connect with Tailscale</button>
        <button>Save and sync</button> <a href="./">Refresh status</a></form>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
        self.end_headers()
        self.wfile.write(html.encode())

    def do_GET(self):
        route = self.path.split("?", 1)[0].lstrip("/")
        if route == "frame.csr":
            return self.attachment("frame.csr", delivery.csr(DATA))
        if not route:
            return self.page()
        try:
            history = album.exclusions(CACHE)
            mime, body = gallery.view(route, CACHE, TOKEN, sum(map(len, history)),
                                      len(history[-1]) if history else 0)
        except (KeyError, ValueError, OSError):
            # A sync can remove a photo between opening the grid and tapping it.
            return self.send_error(404, "Photo unavailable")
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(body)

    def attachment(self, name, body):
        self.send_response(200)
        self.send_header("Content-Disposition", 'attachment; filename="'+name+'"')
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            # Firmware uploads go through authenticated ingress, never the
            # read-only tailnet socket. Ignore the client-supplied filename.
            if self.headers.get_content_type() == "multipart/form-data":
                if not 0 < size <= ota.LIMIT + 8192:
                    raise ValueError()
                head = ("Content-Type: " + self.headers["Content-Type"] + "\r\n\r\n").encode()
                msg = BytesParser(policy=default).parsebytes(head + self.rfile.read(size))
                form = {part.get_param("name", header="content-disposition"):
                        part.get_payload(decode=True) for part in msg.iter_parts()}
                if not secrets.compare_digest(form["csrf"], TOKEN.encode()):
                    raise ValueError()
                try:
                    release = ota.inspect(form["firmware"])
                except ValueError:
                    return self.page("Invalid firmware. Select the PhotoFrame OTA binary.")
                ota.replace(DATA / "release.bin", form["firmware"])
                return self.page("Staged firmware " + release + " for the next wake.")
            if not 0 < size <= 8192:
                raise ValueError()
            fields = parse_qs(self.rfile.read(size).decode(), max_num_fields=gallery.PAGE+3)
            if not secrets.compare_digest(fields["csrf"][0], TOKEN):
                raise ValueError()
            if self.path == "/probe":
                try:
                    return self.page(delivery.probe(DATA))
                except Exception:
                    return self.page("Delivery failed. Check client certificate and tunnel.")
            if self.path == "/certificate":
                delivery.accept(DATA, fields["cert"][0], save)
                return self.page("Certificate installed.")
            if self.path == "/pairing":
                if not (DATA/"frame-cert.pem").exists():
                    return self.page("Install the matching certificate first.")
                return self.attachment("PhotoFrame-pairing.json", delivery.bundle(DATA))
            if self.path.split("?", 1)[0] == "/curate":
                # Accept only IDs from the managed photo catalog, never paths.
                files = gallery.catalog(CACHE)
                page = max(1, int(fields["page"][0]))
                if "undo" in fields:
                    album.edit(CACHE, undo=True)
                    sync_now.set()
                elif fields.get("photo"):
                    selected = set(fields["photo"])
                    if len(selected) > gallery.PAGE or not selected.issubset(files):
                        return self.send_error(409, "Gallery changed. Refresh and retry.")
                    album.edit(CACHE, [files[key] for key in selected])
                count = len(gallery.catalog(CACHE))
                page = min(page, max(1, (count+gallery.PAGE-1)//gallery.PAGE))
                self.send_response(303)
                self.send_header("Location", f"gallery-{page}")
                self.end_headers()
                return
            if "cancel" in fields:
                (DATA / "release.bin").unlink(missing_ok=True)
                return self.page("Staged release cleared.")
            link = fields.get("album", [""])[0].strip()
            key = fields.get("key", [""])[0].strip()
            if link:
                album.validate(link, {album.SHORT, album.PHOTO})
            if "connect" in fields:
                if "restricted" not in fields or key or (DATA / "enrolled").exists() or location(KEY).exists():
                    return self.page("Check the access policy and use only one enrollment method.")
                (DATA / "login").touch()
                enroll.set()
                return self.page("Refresh status to open the Tailscale approval page.")
            if key and ("restricted" not in fields or not key.startswith("tskey" + "-auth-")):
                return self.page("Check the server key and confirm the Tailscale access rule.")
            if link:
                save(ALBUM, link)
            if key:
                save(KEY, key)
                enroll.set()
            sync_now.set()
        except Exception:
            return self.page("Unable to save. Check the link or reload the page.")
        self.page("Sync requested. Refresh status shortly.")


class Ingress(http.server.ThreadingHTTPServer):
    def verify_request(self, request, client_address):
        return client_address[0] == "172.30.32.2"


if __name__ == "__main__":
    self_test()
    delivery.initialize(DATA, save)
    # Serialize image processing to bound RAM. Only the tunnel can route
    # external traffic here. Supervisor ingress remains on a separate port.
    origin = http.server.HTTPServer(("0.0.0.0", 8100), delivery.Delivery)
    origin.secret = (DATA/"origin-key").read_text()
    origin.folder = CACHE
    threading.Thread(target=origin.serve_forever, daemon=True).start()
    for task in (refresh, network):
        threading.Thread(target=task, daemon=True).start()
    Ingress(("0.0.0.0", 8099), Setup).serve_forever()
