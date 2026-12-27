"""Local PhotoFrame installation, preflight checks and signed release staging."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.exceptions import InvalidSignature
import requests

import pair

HERE = Path(__file__).resolve().parent
BUILD = HERE/".esphome/build/ambient-frame/build"
HOME = Path.home()/".photoframe"
KEY = HOME/"signing.pem"
PIN = HOME/"signer.sha256"
REPO = "CitizenRacer/PhotoFrame"


def initialize():
    """Never silently replace a key. Existing installations may import their original key."""
    HOME.mkdir(mode=0o700, exist_ok=True)
    if PIN.exists() and not KEY.exists():
        raise SystemExit("Restore the original signing key from your private backup.")
    if not KEY.exists():
        legacy = HERE/"signing.pem"
        if legacy.exists():
            data = legacy.read_bytes()
        else:
            key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
            data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption())
        with os.fdopen(os.open(KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(data)
    if KEY.is_symlink() or KEY.stat().st_mode & 0o077:
        raise SystemExit("Use a regular, owner-only signing key file.")
    public = serialization.load_pem_private_key(KEY.read_bytes(), None).public_key()
    if not isinstance(public, rsa.RSAPublicKey) or public.key_size != 3072:
        raise SystemExit("Expected an RSA-3072 signing key")
    fingerprint = hashlib.sha256(public.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if not PIN.exists():
        with PIN.open("x") as out:
            out.write(fingerprint)
    if PIN.read_text() != fingerprint:
        raise SystemExit("Signing identity changed. Restore your original key.")
    return public


def verify(data, public, version):
    """Check the ESP32-S3 descriptor and first Secure Boot V2 RSA signature block."""
    if not (8192 <= len(data) <= 2**21 and len(data) % 4096 == 0 and
            data[0] == 0xe9 and data[12:14] == b'\x09\0' and
            data[80:112].split(b'\0')[0] == b'ambient-frame' and
            data[48:80].split(b'\0')[0] == version.encode()):
        raise SystemExit("Unexpected target, size, version or firmware project")
    signed, block = data[:-4096], data[-4096:]
    if (block[:2] != b'\xe7\x02' or block[4:36] != hashlib.sha256(signed).digest()
            or int.from_bytes(block[36:420], "little") != public.public_numbers().n):
        raise SystemExit("Wrong signer or corrupt image")
    public.verify(block[812:1196][::-1], signed,
                  padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())


def build():
    """Compile with the owner's private key. The signing file is never a release asset."""
    public = initialize()
    version = re.search(r'^  release: "([0-9.]+)"', (HERE/"frame.yaml").read_text(), re.M)[1]
    subprocess.run(["esphome", "-s", "signing_path", str(KEY), "compile", "frame.yaml"],
                   cwd=HERE, check=True)
    ota = (BUILD/"firmware.ota.bin").read_bytes()
    verify(ota, public, version)
    factory = BUILD/"firmware.factory.bin"
    if factory.read_bytes()[0x20000:0x20000+len(ota)] != ota:
        raise SystemExit("Factory firmware does not match the verified update")
    print("Verified firmware", version, "SHA256", hashlib.sha256(ota).hexdigest())
    return factory, ota


def preflight(fields):
    """Test both read-only slots using the same credentials the device will use."""
    import zlib
    if set(fields) != {"cert", "key", "origin"} or not re.fullmatch("[0-9a-f]{64}", fields["origin"]):
        raise SystemExit("Expected a PhotoFrame USB pairing export")
    with tempfile.TemporaryDirectory() as tmp, requests.Session() as session:
        # No environment proxies, netrc credential substitution or redirects.
        session.trust_env = False
        for name in ("cert", "key"):
            if "|" in fields[name]:
                raise SystemExit("Malformed PEM file")
            (Path(tmp)/name).write_text(fields[name])
        session.cert = (str(Path(tmp)/"cert"), str(Path(tmp)/"key"))
        for slot in ("current", "next"):
            with session.get("https://frame-api.koz2.net/v1/"+slot, stream=True, timeout=30,
                             headers={"Authorization": "Bearer "+fields["origin"]},
                             allow_redirects=False) as response:
                if response.status_code != 200:
                    raise SystemExit(f"Delivery returned HTTP {response.status_code}. Check pairing and album sync.")
                raw = response.raw.read(960013)
                if (len(raw) != 960012 or raw[:8] != b"PF01"+(960000).to_bytes(4, "big")
                        or int.from_bytes(raw[8:12], "big") != zlib.crc32(raw[12:])
                        or any((b >> 4) not in (0,1,2,3,5,6) or (b & 15) not in (0,1,2,3,5,6)
                               for b in raw[12:])):
                    raise SystemExit("Invalid photo packet")
    print("PASS mTLS, origin authentication and both six-color portraits")


def publish(ota):
    """Stage only the verified application and check the GitHub asset after upload."""
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        asset = stage/"ambient.bin"
        asset.write_bytes(ota)
        # A failed listing must never be interpreted as an empty repository.
        existing = subprocess.check_output(
            ["gh", "release", "list", "--repo", REPO, "--limit", "100", "--json", "tagName"])
        if any(item["tagName"] == "ambient-ota" for item in json.loads(existing)):
            subprocess.run(["gh", "release", "upload", "ambient-ota", str(asset),
                            "--repo", REPO, "--clobber"], check=True)
        else:
            subprocess.run(["gh", "release", "create", "ambient-ota", str(asset),
                            "--repo", REPO, "--target", "main", "--latest=false",
                            "--title", "PhotoFrame standalone OTA",
                            "--notes", "Signed ESPHome application for paired frames."], check=True)
        check = stage/"download"
        check.mkdir()
        subprocess.run(["gh", "release", "download", "ambient-ota", "--repo", REPO,
                        "--pattern", "ambient.bin", "--dir", str(check)], check=True)
        if (check/"ambient.bin").read_bytes() != ota:
            raise SystemExit("Remote asset differs from the verified application")
        print("Remote update verified")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "check", "install", "build", "publish"])
    parser.add_argument("--pairing", type=Path)
    parser.add_argument("--port")
    args = parser.parse_args()
    if args.action == "init":
        initialize()
        print("Signing identity ready. Back up ~/.photoframe privately.")
        return
    if args.action in ("check", "install"):
        if not args.pairing or (args.action == "install" and not args.port):
            parser.error("Specify --pairing and, for installation, --port")
        fields = json.loads(args.pairing.read_text())
        preflight(fields)
        if args.action == "check":
            return
        # One CSV row per PEM value. Restore original line breaks on the frame.
        fields = {k: v.replace("\n", "|") for k, v in fields.items()}
        password = getpass.getpass("Choose a private setup hotspot password: ")
        if not (12 <= len(password) <= 63 and password.isascii() and password.isprintable()
                and password == password.strip() and password == getpass.getpass("Confirm: ")):
            raise SystemExit("Invalid or mismatched password")
        factory, _ = build()
        with tempfile.TemporaryDirectory() as tmp:
            settings = pair.generate(Path(tmp), dict(fields, portal=password))
            # The factory binary overlaps the settings partition. Write it first.
            usb = [sys.executable, "-m", "esptool", "--chip", "esp32s3", "--port", args.port]
            subprocess.run(usb+["--after", "no-reset", "write-flash", "0x0", str(factory)], check=True)
            subprocess.run(usb+["write-flash", "0x420000", str(settings)], check=True)
        print("Join PhotoFrame-Setup and choose Wi-Fi at http://192.168.4.1")
        return
    if args.action == "publish":
        # Only release an explicit, clean build from the authoritative branch.
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=HERE, text=True).strip()
        remote = git("ls-remote", "https://github.com/"+REPO+".git", "refs/heads/main")
        if (git("branch", "--show-current") != "main" or git("status", "--porcelain")
                or remote.split()[0] != git("rev-parse", "HEAD")):
            raise SystemExit("Publish from a clean checkout matching GitHub main.")
        if not PIN.exists():
            raise SystemExit("Restore your original signing identity before publishing.")
    _, ota = build()
    if args.action == "publish":
        publish(ota)


if __name__ == "__main__":
    try:
        main()
    except (InvalidSignature, OSError, ValueError, KeyError, requests.RequestException,
            subprocess.CalledProcessError):
        sys.exit("Operation failed. Check credentials, signing identity, build and USB connection.")
