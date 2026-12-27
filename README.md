# PhotoFrame

`main` is the authoritative branch for development, documentation and releases. The standalone ESPHome firmware is the primary implementation. The original Home Assistant implementation remains available below.

## Home Assistant and Cloudflare mTLS

The primary photo source is the Home Assistant app. It keeps the Google Photos shared link at home, synchronizes portraits hourly and renders the panel’s six colors. The dedicated tunnel origin serves only `GET /v1/current` and `GET /v1/next` on internal port 8100. Never route the tunnel to the management UI on 8099. Use Cloudflare mTLS with a non-revoked, pinned device certificate, plus the separate origin credential checked by the app. Keep the pairing download, backups and private keys out of Git. The gallery and exclusions remain available through Home Assistant ingress.

For enrollment use **Cloudflare mTLS** in the app. Download the certificate request, issue a Cloudflare client certificate for that request, allowlist its SHA-256 fingerprint on the photo hostname and paste only the public PEM certificate into the app. Use **Test secure delivery** to verify the tunnel from Home Assistant. Download the private USB pairing file on a trusted computer. The original Tailscale listener is independent and needs no enrollment for this transport.

## Standalone ESPHome firmware (experimental)

**Access prerequisite** — Google requires [Google Photos Partner Program acceptance](https://developers.google.com/photos/partner-program/overview) for the Ambient API. Check eligibility before configuring OAuth or buying hardware for this integration. In our live test, production OAuth succeeded but device registration returned HTTP 403 and directed us to the partner program. No live album or JPEG retrieval was possible. Publishing an OAuth app alone does not grant this access. The [original Home Assistant version](#original-home-assistant-version) uses a different, unofficial source.

The [Seeed 7.09-inch XIAO kit](https://www.seeedstudio.com/XIAO-ePaper-DIY-Kit-7-09inch-Color-ePaper-Display-p-7074.html) connects directly to the [Google Photos Ambient API](https://developers.google.com/photos/ambient/guides/configure-your-app) over Wi-Fi. This version needs no shared album link, home server or VPN. The original Home Assistant option appears below. Keep the privacy rules below for both builds. **Never commit OAuth downloads, signing keys, setup credentials, tokens or settings images.**

### Google Auth Platform branding

Use **PhotoFrame** as the name and your monitored Google account for support. The public [homepage](https://photoframe.koz2.net/), [privacy policy](https://photoframe.koz2.net/privacy) and [terms of service](https://photoframe.koz2.net/terms) are served by the Cloudflare Worker in `site/worker.mjs`. The [120 × 120 PNG](https://photoframe.koz2.net/logo.png) is available for optional logo verification. The Worker serves only public content. It has no OAuth callbacks, credentials or album access. Domain verification and Google approval are separate from hosting.

### Prepare before the display arrives

1. After partner acceptance, enable Google Photos Ambient API in the approved project. In Google Auth Platform select External, add your account for testing and request only `https://www.googleapis.com/auth/photosambient.mediaitems`. Create a **TVs and Limited Input devices** client. Save the downloaded JSON outside this checkout.
2. In [Audience](https://console.cloud.google.com/auth/audience), select the correct project and check its publishing status. [External testing tokens expire after seven days](https://developers.google.com/identity/protocols/oauth2#expiration). For unattended use move to **In production** and authorize again. Google may require verification for public distribution. Publishing an OAuth app does not publish your album.
3. From a clean checkout on your Mac or Linux computer, run the following commands. Keep the same signing identity for all builds.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r esphome/requirements.txt
python esphome/frame.py init
python esphome/frame.py check --client /private/path/client.json
```

Scan the two terminal QR codes privately. Authorize your own app, then select only **Photo Frame**. The check creates a temporary device, refreshes the token, samples up to four portraits and tests for a baseline 1200×1600 color JPEG up to 2 MiB. It keeps images in memory and attempts to remove only that temporary device on exit. If interrupted, remove any abandoned registration in Google Photos. A successful desktop check cannot prove ROM decoding on the board.

**Signing key** — Back up `~/.photoframe/` in encrypted private storage before flashing. Initialization imports the previous local `esphome/signing.pem` if present or generates an RSA-3072 key once. The utility pins its public fingerprint locally. On a new computer restore both files before running any build. Losing the key requires a USB reflash. Never upload this directory, device settings, or OAuth credentials. Use `python esphome/frame.py build` for a signed build without connecting USB.

### Install on a new frame

Connect the XIAO by USB and replace PORT with its serial path. The installer asks for a new Google grant and a 12–63 character printable ASCII setup password. It validates a portrait and the signed application before flashing. **This replaces the firmware and settings partition.** Credentials are stored in unencrypted flash. Revoke access and erase the board before disposal.

```sh
python esphome/frame.py install --client /private/path/client.json --port PORT
```

Join **PhotoFrame-Setup** with your chosen password and visit http://192.168.4.1 if needed. The portal returns after 20 seconds of connection failure. Power-cycle for a five-minute setup window. Timer wakes allow 45 seconds. The portal saves a replacement network.

### Release a signed update

Increase the numeric release in `esphome/frame.yaml`, run tests and push to main. From a clean checkout matching GitHub main with your original key, authenticate GitHub CLI and run `python esphome/frame.py publish`. **This creates or replaces the public ambient.bin asset on the ambient-ota release.** The utility rebuilds, verifies the signed OTA and corresponding factory image, uploads only the application and downloads it again for comparison. The frame checks at wake and accepts newer signed versions. A queued weekend update waits until Monday morning. Inspect device logs after deployment.

Run `python esphome/test_pair.py` and `python esphome/test_frame.py` for offline checks. The publication tests use a simulated GitHub CLI.

Cold starts and KEY1 allow manual refresh. Timer wakes follow Seattle weekdays 09:00–17:00 inclusive. The frame samples up to 50 curated items, tries up to four portrait downloads, and requests cropped 1200×1600 JPEGs. The ROM decoder requires baseline JPEG. One spare is eligible for less than 55 minutes and consumed on fallback. Otherwise the last image remains on the panel. Flash bytes can remain until erased or replaced. No remote gallery is provided.

**On-device dithering (0.5.1)** — Google crops the portrait. The ESP32-S3 converts it to six inks using Floyd–Steinberg error diffusion. It buffers up to 16 RGB rows and two rows of errors in 72,036 bytes of additional PSRAM. Errors carry across JPEG block boundaries. Run the synthetic full-frame test from the repository root with `cc -std=c11 -O2 esphome/test_ink.c -o /tmp/test_ink && /tmp/test_ink`.

**Validation status** — ESP32-S3 build, signed image verification, synthetic pairing and full-frame dithering tests passed. Live OAuth access, Wi-Fi, clock retention, panel colors, cache recovery and OTA still need bench tests. Do not rely on this firmware away from USB until those pass.

## Original Home Assistant version

PhotoFrame turns the [Seeed Studio XIAO ePaper DIY Kit – 7.09″ Color ePaper Display](https://www.seeedstudio.com/XIAO-ePaper-DIY-Kit-7-09inch-Color-ePaper-Display-p-7074.html) into a battery-powered photo frame you can manage from home. Add portraits to a shared Google Photos album and the frame can display them on your desk at work, even when it’s on guest Wi-Fi.

## How it works

1. **Choose photos at home.** The Home Assistant app checks the album hourly and caches portrait photos. Browse the gallery and remove photos from rotation without deleting the originals from Google Photos.
2. **Prepare each portrait for ePaper.** The server crops the photo to 1200 × 1600 pixels and uses dithering to reproduce shading with the Spectra 6 panel’s six ink colors. The album link stays on the home server.
3. **Refresh over Tailscale.** The ESP32-S3 wakes every 30 minutes from 9 a.m. through 5 p.m. on weekdays, Seattle time. It downloads a prepared image, updates the display and returns to deep sleep. The screen keeps Friday’s last photo visible all weekend.

If the connection drops, the frame rotates through up to 12 locally cached portraits. If no other portrait is available, the current image stays on screen.

After the initial USB installation, you can change Wi-Fi settings from your phone and queue firmware updates in Home Assistant for the frame’s next wake.

**Hardware validation pending.** Tested with synthetic images and compiled for ESP-IDF 5.5.2. Physical display operation, OTA boot recovery and the end-to-end frame connection still need hardware validation.

## Google Photos privacy rule

**Never share or commit the Google Photos album URL.** Treat the link and its tokens as secret credentials, even in private development copies.

- Refer to the secret only by the name `GOOGLE_PHOTOS_ALBUM_URL`. Never print or repeat its value in chat, code, documentation, tests, logs, errors, issues, pull requests, or build artifacts.
- Only the home server may read the secret at runtime and use it directly with Google Photos. Never send it to the frame, other people, or third-party services.
- Use synthetic data for tests. Redact redirects and signed media URLs before logging. If you encounter an exposure, stop and alert the owner without quoting the secret.

## Requirements for every commit

- **Keep README.md current.** Before every commit, compare the README with the proposed changes. Update affected setup steps, configuration, examples, behavior, and project status in the same commit. If the README is already accurate, no edit is needed.
- **Comment all code for human readers.** Explain what each component does and why it works that way. Document assumptions, units, hardware constraints, and failure handling where they matter. Keep comments accurate as code changes and avoid restating obvious syntax.

## Home Assistant installation

1. In Tailscale, define tags for the server and frame. Limit the frame to the server on TCP 8080. Remove any broader rules that grant other devices access to the server, or the frame access to other resources. Only this policy authenticates clients. No public port, subnet router or Funnel is needed. Use an isolated test tailnet if unsure.
2. In Home Assistant, open Settings → Apps → App store → Repositories. Add `https://github.com/CitizenRacer/PhotoFrame`. Install PhotoFrame on amd64 or aarch64. The build installs Pillow from `photoframe/requirements.txt`.
3. Start the app and select **Open Web UI**. The private Home Assistant ingress page runs a synthetic portrait conversion and checksum test before accepting settings. Enter the album link in the masked field and select **Save and sync**. Refresh status to check the portrait count. No frame or Tailscale key is needed for this step.
4. After verifying the Tailscale policy, check the confirmation box and select **Connect with Tailscale**. Refresh status and open **Authorize photo-server in Tailscale** within ten minutes. Approve the server with the admin-owned `tag:photo-server`. With Tailnet Lock, also sign it on a trusted device. Alternatively, enter a one-use non-ephemeral tagged server key and select **Save and sync**. Refresh for the server IPv4 address. The app removes its local key file after enrollment. Restart after entering a replacement key for an already connected node.
5. The app stores credentials, Tailscale state and photos under private persistent `/data`. The Tailscale identity stays in `/data/tailscaled.state`. Version 0.4.4 adds `/data/tailscale` for persistent Tailnet Lock and profile data. Protect backups. Existing installations can still use read-only files named `GOOGLE_PHOTOS_ALBUM_URL` and `TS_AUTHKEY` under the app configuration directory. Remove any manually created key file after enrollment. UI values take precedence. Enable Serve on the tailnet if prompted. Confirm that workplace policy permits personal VPN devices.

Example Tailscale grant to merge into an existing policy after defining tag owners:

```json
{"grants":[{"src":["tag:photo-frame"],"dst":["tag:photo-server"],"ip":["tcp:8080"]}]}
```

## Home Assistant app updates

The PhotoFrame web UI displays the running app version under the title. This is separate from the frame firmware version. Use Settings → System → Updates to install app releases. If the UI offers a version already running, choose **Check for updates** to refresh the listing before retrying. See [app release notes](photoframe/CHANGELOG.md).

## Browse cached photos

Open the PhotoFrame app in Home Assistant, select **Open Web UI**, then **Browse cached photos**. The gallery shows the home server’s portrait cache in rotation order, 24 per page. Tap a thumbnail for a larger photo and use Previous or Next to move between photos. The gallery does not report which images are stored on the physical frame. Anyone with access to the app UI can view these images. The app re-encodes images without EXIF metadata and serves them through authenticated ingress only. No firmware update is needed.

Select one or more thumbnails on the current page and choose **Remove selected**, or open a portrait and choose **Remove from cache**. These actions delete the server copies and exclude them from future syncs. Google Photos is unchanged. **Undo last removal** restores eligibility for the most recent batch and requests a fresh sync. Refresh after the download finishes. Exclusions match media identifiers or identical processed JPEG bytes. Edits or re-uploads can create new identities. Existing offline copies on the physical frame are unaffected.

## Flash and provision

Use an activated ESP-IDF 5.5.2 shell, a USB data cable and the XIAO ESP32-S3 Plus 16 MB kit. Flashing replaces the factory application and partition table. Back up anything you want to keep first. Use a fresh, separate one-use non-ephemeral key tagged for the frame. Never enter the album secret on the frame.

From a checkout, substitute your USB serial port for PORT.

    cd firmware
    idf.py set-target esp32s3
    idf.py build
    idf.py -p PORT flash
    cd ..
    python provision.py PORT

Alternatively, from the extracted prebuilt bundle run `python flash.py PORT` in the same ESP-IDF environment. USB provisioning asks for a private setup hotspot password (12–63 printable ASCII characters), server IPv4 and frame enrollment key. Save the hotspot password in your password manager. USB provisioning overwrites the settings partition, including any saved Wi-Fi profiles. Flashing firmware alone preserves settings. When upgrading from 0.2.x, run provisioning once to enable the hotspot, leaving the key blank if enrolled. Device credentials and cached photos are stored without hardware encryption. Revoke lost devices in Tailscale.

## Remote firmware updates (0.4.0 and newer)

**First installation requires USB.** Start with the 0.4.0 or newer USB bundle. Earlier firmware has no OTA client and a different partition table. For a device already provisioned on 0.3.0, flash the new bootloader, partition table, application and initial OTA data using the supplied flash_args without rerunning provisioning. Never erase the whole flash during an upgrade if you want to preserve credentials and photos.

1. Build a release with a higher numeric `PROJECT_VER` in `firmware/CMakeLists.txt` using the same partition layout and rollback settings. Use the resulting `firmware/build/photoframe.bin` or the matching standalone OTA binary. Only upload trusted builds. The image digest detects corruption but does not authenticate the publisher.
2. From home, open the PhotoFrame app in Home Assistant. Under **Frame firmware** choose the application binary and click **Queue update**. The file persists across app restarts. Clear the staged release to cancel future downloads. Clearing cannot interrupt a transfer already in progress.
3. The frame checks the configured Tailscale server on TCP 8080 before fetching a photograph. No button press, setup hotspot or direct inbound connection is required. A release queued after work waits for the next scheduled wake (normally 9 AM Seattle time on the next weekday). A sleeping frame cannot be contacted immediately.
4. Refresh the app page to see the last reported version and UTC timestamp. This is a single-frame status report, not device attestation. A staged release stays available but a current or newer frame skips it. No network credentials or photos are included in the firmware file.

Two 2 MiB app slots share the original 4 MiB firmware region. The client checks the chip, project, version and SHA-256 digest before writing the inactive slot. A trial image must reconnect to the server to confirm boot. Failure or reset during the trial triggers ESP-IDF rollback. A rejected build is skipped on the following checks. Upload a corrected build with a higher version. Bootloader, partition layout and settings changes still require USB. Maintain a trusted Tailscale policy and restrict access to Home Assistant administrators. The OTA endpoint is available only through authenticated Home Assistant ingress for uploads. The frame socket permits downloads and version reports only.

## Wi-Fi setup from a phone (firmware 0.3.0 and newer)

1. Setup starts once after USB provisioning. Later, with the frame asleep, hold **KEY1** for about five seconds after wake, then release. A tap still refreshes. Wait until an active display refresh finishes before pressing.
2. Join **PhotoFrame-Setup** with the hotspot password. Stay connected if the phone reports no internet. Open **http://192.168.4.1** manually in your browser. The local page runs over the WPA2 hotspot and accepts one phone at a time.
3. Choose **Primary** or **Backup**, enter the exact 2.4 GHz WPA2/WPA3 personal network name and password, then tap **Save and restart**. Repeat to configure the second slot. The frame tries Primary first. An incorrect password replaces that slot, so reopen setup if necessary.
4. The hotspot closes after saving or after five minutes without saving. Ordinary network failures do not open it. Wi-Fi changes preserve the other slot, Tailscale enrollment and cached photos. The form never displays existing credentials.

The button gesture and radio still require testing on the physical kit.

## Operation and recovery

- On startup, one hour after each sync, or when you select **Save and sync**, the server checks the anonymous shared album using Google's unofficial web format. The format can change. Downloads use HTTPS with restricted destinations. No Google account credentials are required. An empty or failed sync retains earlier cached images. Removing a link alone does not erase cached photos.
- Only photos taller than wide after EXIF orientation qualify. Landscape and square images are skipped. Eligible portraits are center-cropped to 1200 × 1600 and dithered with Floyd–Steinberg. The server selects a different portrait at each Seattle business slot when at least two different images are available. It answers a one-byte N request with the following slot for prefetch.
- The frame refreshes every half hour from 09:00 through 17:00 inclusive, Monday to Friday in Seattle (17 slots). Daylight saving changes are automatic. Friday’s last image stays over the weekend. Cold boot and KEY1 allow immediate manual updates.
- Up to 12 unencrypted portraits persist on the frame. On first success it tries to cache the following slot too. On connection failure it cycles through verified local copies, skipping the current image, and keeps the display unchanged if none qualify. Removing a photo online does not delete it from flash. To clear only the cache, use ESP-IDF esptool with the 0.2.0 layout: `python -m esptool --chip esp32s3 --port PORT erase_region 0x430000 0xb40000`. This leaves the last visible image on the panel. Initial boot needs access to network time, Tailscale control and relay services. MicroLink 4.0.0 is a third-party client.
- Test first on USB at home. Check serial output for a successful refresh, then confirm a second wake retains the same tailnet identity. Verify guest Wi-Fi and relayed transfers before relying on battery operation.
- The dual-controller driver follows [Seeed's hardware guide](https://wiki.seeedstudio.com/7inch09_epaper_kit_with_esp_idf/). It sends each half of every row to its corresponding controller. A refresh can take around 27 seconds.

## Development

Use Python 3.11+, Pillow and a C11 compiler. Use only synthetic data.

    python -m pip install -r photoframe/requirements.txt
    python test.py
    python photoframe/server.py /path/to/portrait/directory

The standalone server listens on loopback TCP 8080. Add `--sync` only on the home server with the secret supplied at runtime and a dedicated writable cache. Tailscale Serve forwards raw TCP to loopback. The app handles that automatically.

The update request uses U (confirmed) or T (trial) plus a 32-byte NUL-padded version. The server returns OTA1, a big-endian 32-bit length and optional application bytes.

Photo wire format is PF01 followed by a big-endian 32-bit length and CRC32, then 960,000 bytes of pixels, high nibble first. CRC detects corruption. Tailscale provides authentication and encryption. The receiver stages the whole frame in PSRAM before refreshing.
