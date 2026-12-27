"""One-time local Google TV device authorization and USB provisioning."""
import argparse
import csv
import getpass
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, urlsplit
import uuid

import qrcode
import requests

OAUTH = "https://oauth2.googleapis.com/"
API = "https://photosambient.googleapis.com/v1/"
SCOPE = "https://www.googleapis.com/auth/photosambient.mediaitems"


def call(method, url, **kwargs):
    # Never emit raw response bodies, device identifiers or redirect URLs.
    response = requests.request(method, url, timeout=20, allow_redirects=False, **kwargs)
    data = response.json()
    if response.status_code != 200:
        error = data.get("error")
        # Google can grant the OAuth scope but deny device creation separately.
        if response.status_code == 403 and method == "POST" and url == API+"devices":
            raise SystemExit("Google denied frame registration (403). Check Photos Partner "
                             "Program acceptance for this project. OAuth approval alone is insufficient.")
        if error in ("authorization_pending", "slow_down"):
            return data
        raise SystemExit(f"Google returned HTTP {response.status_code}. Check API access, client type and consent.")
    return data


def show_qr(url):
    # Render locally. Sending a pairing URL to a QR service would leak it.
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or not (host == "google.com" or host.endswith(".google.com")
                                        or host.endswith(".app.goo.gl") or host == "g.co"):
        raise SystemExit("Unexpected pairing destination")
    qr = qrcode.QRCode(border=2)
    qr.add_data(url)
    qr.print_ascii(invert=True)


def authorize(client, secret):
    code = call("POST", OAUTH+"device/code", data={"client_id": client, "scope": SCOPE})
    print("Scan privately to authorize PhotoFrame. Do not share the temporary code.")
    show_qr(code["verification_url"])
    print("Device code", code["user_code"])
    interval = max(5, int(code.get("interval", 5)))
    until = time.monotonic() + int(code["expires_in"])
    while time.monotonic() + interval < until:
        time.sleep(interval)
        result = call("POST", OAUTH+"token", data={
            "client_id": client, "client_secret": secret, "device_code": code["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        if "refresh_token" in result:
            return result
        if result.get("error") == "slow_down":
            interval += 5
        elif result.get("error") != "authorization_pending":
            raise SystemExit("Google did not issue a refresh token")
    raise SystemExit("Authorization expired")


def pair(client, secret, *, test=None):
    tokens = authorize(client, secret)
    headers = {"Authorization": "Bearer " + tokens["access_token"]}
    # Use a fresh UUID for each new device, even if the display name is reused.
    device = call("POST", API+"devices", headers=headers,
                  params={"requestId": str(uuid.uuid4())}, json={"displayName": "PhotoFrame"})
    # A preflight-only run owns one temporary Google device. Limit cleanup
    # to that registration, even when selecting an album or decoding fails.
    created = device["id"]
    try:
        print("Scan to select only the Photo Frame album in Google Photos.")
        show_qr(device["settingsUri"])
        until = time.monotonic() + 600
        while not device.get("mediaSourcesSet"):
            if time.monotonic() > until:
                raise SystemExit("Album selection timed out")
            interval = device.get("pollingConfig", {}).get("pollInterval", "10s")
            time.sleep(max(5, float(interval.removesuffix("s"))))
            device = call("GET", API+"devices/"+quote(device["id"], safe=""), headers=headers)
        sources = device.get("mediaSources", [])
        if len(sources) != 1 or sources[0].get("displayName") != "Photo Frame":
            raise SystemExit("Select only the album named Photo Frame")
        # Exercise the actual grant before writing any settings.
        call("GET", API+"mediaItems", headers=headers, params={"deviceId": device["id"], "pageSize": 1})
        fields = {"client": client, "secret": secret, "device": device["id"],
                  "refresh": tokens["refresh_token"]}
        if test is not None:
            test(fields)
        return fields
    finally:
        if test is not None:
            call("DELETE", API+"devices/"+quote(created, safe=""), headers=headers)


def generate(folder, fields):
    # Only pass file names to subprocesses. TemporaryDirectory is owner-only.
    source, image = folder/"settings.csv", folder/"settings.bin"
    with source.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["key", "type", "encoding", "value"])
        writer.writerow(["ambient", "namespace", "", ""])
        for key, value in fields.items():
            if not value or len(value.encode()) > 3999 or any(c in value for c in "\r\n\0"):
                raise SystemExit("Invalid settings")
            writer.writerow([key, "data", "string", value])
    subprocess.run([sys.executable, "-m", "esp_idf_nvs_partition_gen", "generate",
                    str(source), str(image), "0x6000"], cwd=folder, capture_output=True, check=True)
    return image


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("client_json", type=Path, help="Private Google TV client download")
    parser.add_argument("port", help="USB serial port of the flashed frame")
    args = parser.parse_args()
    client = json.loads(args.client_json.read_text())["installed"]
    password = getpass.getpass("Choose a setup hotspot password (12-63 printable ASCII characters): ")
    if not (12 <= len(password) <= 63 and password.isascii() and password.isprintable()
            and password == password.strip() and password == getpass.getpass("Confirm password: ")):
        raise SystemExit("Invalid or mismatched password")
    fields = pair(client["client_id"], client["client_secret"])
    with tempfile.TemporaryDirectory() as tmp:
        image = generate(Path(tmp), dict(fields, portal=password))
        subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32s3", "--port",
                        args.port, "write-flash", "0x420000", str(image)], check=True)
    print("Join PhotoFrame-Setup within five minutes and choose your Wi-Fi network.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, requests.RequestException, ValueError, KeyError, subprocess.CalledProcessError):
        sys.exit("Pairing failed. Check the TV client download, Google access and USB connection.")
