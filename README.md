# PhotoFrame

`main` is the authoritative branch for development, documentation and releases. ESPHome firmware 0.6.0 uses the Home Assistant photo service through Cloudflare mTLS. The [Seeed 7.09-inch XIAO kit](https://www.seeedstudio.com/XIAO-ePaper-DIY-Kit-7-09inch-Color-ePaper-Display-p-7074.html) wakes every 30 minutes from 09:00 through 17:00 on Seattle weekdays. The server selects portraits and applies Floyd–Steinberg dithering. No Google OAuth project, public website or frame VPN is needed.

## Home Assistant and Cloudflare mTLS

![PhotoFrame app icon](photoframe/icon.png)

The primary photo source is the Home Assistant app. It keeps the Google Photos shared link at home, synchronizes portraits hourly and renders the panel’s six colors. The dedicated tunnel origin serves only `GET /v1/current` and `GET /v1/next` on internal port 8100. Never route the tunnel to the management UI on 8099. Use Cloudflare mTLS with a non-revoked, pinned device certificate, plus the separate origin credential checked by the app. Keep the pairing download, backups and private keys out of Git. The gallery and exclusions remain available through Home Assistant ingress.

For enrollment use **Cloudflare mTLS** in the app. Download the ECDSA P-384 certificate request, issue a Cloudflare client certificate for that request, allowlist its SHA-256 fingerprint on the photo hostname and paste only the public PEM certificate into the app. Use **Test secure delivery** to verify the tunnel from Home Assistant. Download the private USB pairing file on a trusted computer. The Home Assistant app uses only the dedicated photo service. Signed firmware updates are delivered separately via GitHub.

**Certificate rotation** — Before first P-384 enrollment, an administrator can also POST a matching unencrypted P-384 PEM `key` with `cert` and `csrf` to `certificate` through trusted HTTPS Supervisor ingress. The app rejects key imports after enrollment. Keep request bodies out of logs. The app (0.5.4 and later) generates a separate P-384 key on the server. Keep the old fingerprint allowed until the new certificate is installed and tested, then remove the old pin and revoke its certificate. Download a fresh pairing file and provision over USB. The SHA-256 fingerprint pin and RSA-3072 firmware signing key are independent of the client key curve.

### Prepare the frame

1. Install the PhotoFrame app using this repository in Home Assistant. In **Open Web UI** enter the private album link and select **Save and sync**. Wait for portraits in the gallery. Do not enter the link into the installer.
2. The tunnel must use the app’s internal hostname (for this repository `http://cd8aebe1-photoframe:8100`). Protect the hostname with a Cloudflare custom rule rejecting unverified, revoked or nonmatching SHA-256 client certificates and any request outside the two exact GET paths. Never publish a host port. Ingress is the only management channel. Certificate renewal requires updating both the pin and USB pairing before expiry.
3. After enrollment and **Test secure delivery**, save the private pairing file outside this checkout. From a clean checkout on macOS or Linux, substitute its actual path below. Run these commands only on a trusted computer.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r esphome/requirements.txt
python esphome/frame.py init
python esphome/frame.py check --pairing /private/path/PhotoFrame-pairing.json
```

The desktop check authenticates to both routes and verifies length, palette and CRC before flashing. The pairing file contains the private client key, public certificate and origin credential. Do not share it. It contains no album link.

**Signing key** — Back up `~/.photoframe/` in encrypted private storage before flashing. Initialization imports the previous local `esphome/signing.pem` if present or generates an RSA-3072 key once. The utility pins its public fingerprint locally. On a new computer restore both files before running any build. Losing the key requires a USB reflash. Never upload this directory, device settings, or OAuth credentials. Use `python esphome/frame.py build` for a signed build without connecting USB.

### Install on a new frame

Connect the XIAO by USB and replace PORT with its serial path. The installer checks the connection, prompts for a 12–63 character printable ASCII hotspot password, and verifies the signed application. **This replaces the firmware and settings partition.** Credentials are stored in unencrypted flash. Delete the local pairing file after installation. Revoke the certificate, remove its pin and erase the board before disposal. Cached photos and credentials are unencrypted in flash.

```sh
python esphome/frame.py install --pairing /private/path/PhotoFrame-pairing.json --port PORT
```

Join **PhotoFrame-Setup** with your chosen password and visit http://192.168.4.1 if needed. The portal returns after 20 seconds of connection failure. Power-cycle for a five-minute setup window. Timer wakes allow 45 seconds. The portal saves a replacement network.

### Release a signed update

Increase the numeric release in `esphome/frame.yaml`, run tests and push to main. From a clean checkout matching GitHub main with your original key, authenticate GitHub CLI and run `python esphome/frame.py publish`. **This creates or replaces the public ambient.bin asset on the ambient-ota release.** The utility rebuilds, verifies the signed OTA and corresponding factory image, uploads only the application and downloads it again for comparison. The frame checks at wake and accepts newer signed versions. A queued weekend update waits until Monday morning. Inspect device logs after deployment.

Run `python esphome/test_pair.py` and `python esphome/test_frame.py` for offline checks. The publication tests use a simulated GitHub CLI.

Cold starts and KEY1 allow immediate refresh. On first success the frame also requests a spare. It retains up to twelve portraits in flash, rotates verified copies on missed connections and leaves the screen unchanged if no other picture is available. Deleting an image from the gallery does not erase offline copies. The previous Ambient API experiment requires Google partner approval and is no longer the installation path.

**Validation status** — Signed ESP32-S3 build and desktop tests pass. Physical display, Wi-Fi, sleep, cache recovery and OTA still need bench testing.

## Google Photos privacy rule

**Never share or commit the Google Photos album URL.** Treat the link and its tokens as secret credentials, even in private development copies.

- Refer to the secret only by the name `GOOGLE_PHOTOS_ALBUM_URL`. Never print or repeat its value in chat, code, documentation, tests, logs, errors, issues, pull requests, or build artifacts.
- Only the home server may read the secret at runtime and use it directly with Google Photos. Never send it to the frame, other people, or third-party services.
- Use synthetic data for tests. Redact redirects and signed media URLs before logging. If you encounter an exposure, stop and alert the owner without quoting the secret.

## Requirements for every commit

- **Keep README.md current.** Before every commit, compare the README with the proposed changes. Update affected setup steps, configuration, examples, behavior, and project status in the same commit. If the README is already accurate, no edit is needed.
- **Comment all code for human readers.** Explain what each component does and why it works that way. Document assumptions, units, hardware constraints, and failure handling where they matter. Keep comments accurate as code changes and avoid restating obvious syntax.

## Home Assistant app updates

The PhotoFrame web UI displays the running app version under the title. This is separate from the frame firmware version. Use Settings → System → Updates to install app releases. If the UI offers a version already running, choose **Check for updates** to refresh the listing before retrying. See [app release notes](photoframe/CHANGELOG.md).

## Browse cached photos

Open the PhotoFrame app in Home Assistant, select **Open Web UI**, then **Browse cached photos**. The gallery shows the home server’s portrait cache in rotation order, 24 per page. Tap a thumbnail for a larger photo and use Previous or Next to move between photos. The gallery does not report which images are stored on the physical frame. Anyone with access to the app UI can view these images. The app re-encodes images without EXIF metadata and serves them through authenticated ingress only. No firmware update is needed.

Select one or more thumbnails on the current page and choose **Remove selected**, or open a portrait and choose **Remove from cache**. These actions delete the server copies and exclude them from future syncs. Google Photos is unchanged. **Undo last removal** restores eligibility for the most recent batch and requests a fresh sync. Refresh after the download finishes. Exclusions match media identifiers or identical processed JPEG bytes. Edits or re-uploads can create new identities. Existing offline copies on the physical frame are unaffected.

## Operation and recovery

The home server reads the unofficial Google shared-album web format. If that changes, update the server. Empty or failed syncs keep the existing gallery. Protect backups of the app’s private data. The UI shows album sync status and supports testing both photo routes without exporting the pairing file.

On the frame, the stored network can be replaced via the password-protected setup hotspot. Test the first power cycle and a scheduled wake at home, then verify your guest network permits HTTPS and time synchronization. The legacy ESP-IDF project is retained for reference and shared source files. Use the ESPHome installer above.

## Development

Run `python test.py` from the repository root with a C compiler and the Python dependencies installed. The PF01 response has a four-byte magic header, big-endian length and CRC32, then 960,000 packed pixels. Each byte stores two four-bit ink codes, left pixel first. CRC32 checks data integrity. Cloudflare verifies the device certificate and the origin separately verifies a bearer credential.
