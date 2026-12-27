"""Dedicated read-only tunnel origin. No management or media-list routes here."""
import http.server
import json
import secrets
import time
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

if __package__:
    from . import server
else:
    import server


def initialize(data, save):
    # Generate on the home server so only a public CSR goes to Cloudflare.
    # Retain identity across restarts. Never silently replace a damaged key.
    if not (data/"frame-p384-key.pem").exists():
        if (data/"frame-p384-cert.pem").exists():
            raise RuntimeError("Missing pairing key. Restore the private backup.")
        key = ec.generate_private_key(ec.SECP384R1())
        save("frame-p384-key.pem", key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8,
                                                ser.NoEncryption()).decode())
    if not (data/"origin-key").exists():
        save("origin-key", secrets.token_hex(32))


def active(data):
    # Use the previous pair until the matching new certificate is installed.
    # One prefix per read prevents mixed credentials during a rotation.
    if (data/"frame-p384-cert.pem").is_file():
        return "frame-p384"
    if (data/"frame-cert.pem").is_file():
        return "frame"
    return None


def private(data):
    key = ser.load_pem_private_key((data/"frame-p384-key.pem").read_bytes(), None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP384R1):
        raise ValueError("Expected a P-384 device key")
    return key


def csr(data):
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PhotoFrame")])
    request = x509.CertificateSigningRequestBuilder().subject_name(name).sign(private(data), hashes.SHA384())
    return request.public_bytes(ser.Encoding.PEM)


def accept(data, pem, save, imported=None):
    # Only a leaf certificate matching this installation can be paired.
    cert = x509.load_pem_x509_certificate(pem.encode())
    # Only replace an unused staging key. The legacy pair remains live until
    # the atomic certificate write, including if power fails between writes.
    if imported:
        if active(data) == "frame-p384":
            raise ValueError("Already enrolled")
        key = ser.load_pem_private_key(imported.encode(), None)
        if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP384R1):
            raise ValueError("Expected P-384")
        if cert.public_key() != key.public_key():
            raise ValueError("Mismatched import")
        save("frame-p384-key.pem", key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8,
                                                   ser.NoEncryption()).decode())
    if cert.public_key().public_numbers() != private(data).public_key().public_numbers():
        raise ValueError("Mismatched certificate")
    save("frame-p384-cert.pem", cert.public_bytes(ser.Encoding.PEM).decode())


def bundle(data):
    # Returned exclusively through Supervisor ingress after a CSRF-checked POST.
    prefix = active(data)
    return json.dumps({k: (data/name).read_text() for k, name in
                       (("cert", prefix+"-cert.pem"), ("key", prefix+"-key.pem"),
                        ("origin", "origin-key"))}).encode()


class Delivery(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        pass  # Never log URLs or credentials, even for malformed requests.

    def reply(self, status, payload=b""):
        self.send_response(status)
        self.send_header("Cache-Control", "private, no-store, no-transform")
        self.send_header("X-PhotoFrame", "1")
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        # Cloudflare enforces the pinned mTLS identity. A second independent
        # secret protects against direct requests from other add-ons.
        routes = {"/v1/current": 0, "/v1/next": 1}
        if self.path not in routes:
            return self.reply(404)
        tokens = self.headers.get_all("Authorization", [])
        if (len(tokens) != 1 or not self.server.secret or not secrets.compare_digest(
                tokens[0].encode(), b"Bearer "+self.server.secret.encode())):
            return self.reply(403)
        try:
            body = server.packet(self.server.folder, int(time.time()), routes[self.path])
        except (OSError, ValueError):
            body = b""
        self.reply(200 if body else 503, body)


def probe(data):
    # The first fetch feeds the display and the second seeds offline rotation.
    for slot in ("current", "next"):
        result = _probe_slot(data, slot)
        if result:
            return result
    return "Authenticated. Both portrait lengths and checksums passed."


def _probe_slot(data, slot):
    """Exercise the public host from HA. Only a safe status returns to ingress."""
    import http.client
    import ssl
    import zlib
    context = ssl.create_default_context()
    prefix = active(data)
    context.load_cert_chain(data/(prefix+"-cert.pem"), data/(prefix+"-key.pem"))
    client = http.client.HTTPSConnection("frame-api.koz2.net", context=context, timeout=25)
    try:
        secret = (data/"origin-key").read_text()
        client.request("GET", "/v1/"+slot, headers={"Authorization": "Bearer "+secret})
        response = client.getresponse()
        if response.status == 503 and response.getheader("X-PhotoFrame") == "1":
            return "Authenticated. Waiting for a cached portrait."
        if response.status != 200:
            return f"Delivery check returned HTTP {response.status}."
        raw = response.read(960013)
        if (len(raw) != 960012 or raw[:8] != b"PF01"+(960000).to_bytes(4, "big")
                or zlib.crc32(raw[12:]) != int.from_bytes(raw[8:12], "big")):
            return "Invalid photo packet."
        return None
    finally:
        client.close()
