# PhotoFrame

## Google Photos privacy rule

**Never share or commit the Google Photos album URL.** Treat the link and its tokens as secret credentials, even in private development copies.

- Refer to the secret only by the name `GOOGLE_PHOTOS_ALBUM_URL`. Never print or repeat its value in chat, code, documentation, tests, logs, errors, issues, pull requests, or build artifacts.
- Only the home server may read the secret at runtime and use it directly with Google Photos. Never send it to the frame, other people, or third-party services.
- Use synthetic data for tests. Redact redirects and signed media URLs before logging. If you encounter an exposure, stop and alert the owner without quoting the secret.

A home server converts Google Photos portraits for the Seeed 7.09-inch Spectra 6 kit. The ESP32-S3 wakes on guest Wi-Fi, fetches one frame over Tailscale and sleeps. The server runs as a Home Assistant app or a local Python process.

**Hardware validation pending.** Tested with synthetic images and compiled for ESP-IDF 5.5.2. The physical display, live Google album and end-to-end tailnet connection still need validation.

## Requirements for every commit

- **Keep README.md current.** Before every commit, compare the README with the proposed changes. Update affected setup steps, configuration, examples, behavior, and project status in the same commit. If the README is already accurate, no edit is needed.
- **Comment all code for human readers.** Explain what each component does and why it works that way. Document assumptions, units, hardware constraints, and failure handling where they matter. Keep comments accurate as code changes and avoid restating obvious syntax.

## Home Assistant installation

1. In Tailscale, define tags for the server and frame. Limit the frame to the server on TCP 8080. Remove any broader rules that grant other devices access to the server, or the frame access to other resources. Only this policy authenticates clients. No public port, subnet router or Funnel is needed. Use an isolated test tailnet if unsure.
2. In Home Assistant, open Settings → Apps → App store → Repositories. Add `https://github.com/CitizenRacer/PhotoFrame`. Install PhotoFrame on amd64 or aarch64. The build installs Pillow from `photoframe/requirements.txt`.
3. Start the app and select **Open Web UI**. The private Home Assistant ingress page runs a synthetic portrait conversion and checksum test before accepting settings. Enter the album link in the masked field and select **Save and sync**. Refresh status to check the portrait count. No frame or Tailscale key is needed for this step.
4. After verifying the Tailscale policy, check the confirmation box and select **Connect with Tailscale**. Refresh status and open **Authorize photo-server in Tailscale** within ten minutes. Approve the server with the admin-owned `tag:photo-server`. With Tailnet Lock, also sign it on a trusted device. Alternatively, enter a one-use non-ephemeral tagged server key and select **Save and sync**. Refresh for the server IPv4 address. The app removes its local key file after enrollment. Restart after entering a replacement key for an already connected node.
5. The app stores credentials, Tailscale state and photos under private persistent `/data`. Protect backups. Existing installations can still use read-only files named `GOOGLE_PHOTOS_ALBUM_URL` and `TS_AUTHKEY` under the app configuration directory. Remove any manually created key file after enrollment. UI values take precedence. Enable Serve on the tailnet if prompted. Confirm that workplace policy permits personal VPN devices.

Example Tailscale grant to merge into an existing policy after defining tag owners:

```json
{"grants":[{"src":["tag:photo-frame"],"dst":["tag:photo-server"],"ip":["tcp:8080"]}]}
```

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

## Wi-Fi setup from a phone (firmware 0.3.0)

1. Setup starts once after USB provisioning. Later, with the frame asleep, hold **KEY1** for about five seconds after wake, then release. A tap still refreshes. Wait until an active display refresh finishes before pressing.
2. Join **PhotoFrame-Setup** with the hotspot password. Stay connected if the phone reports no internet. Open **http://192.168.4.1** manually in your browser. The local page runs over the WPA2 hotspot and accepts one phone at a time.
3. Choose **Primary** or **Backup**, enter the exact 2.4 GHz WPA2/WPA3 personal network name and password, then tap **Save and restart**. Repeat to configure the second slot. The frame tries Primary first. An incorrect password replaces that slot, so reopen setup if necessary.
4. The hotspot closes after saving or after five minutes without saving. Ordinary network failures do not open it. Wi-Fi changes preserve the other slot, Tailscale enrollment and cached photos. The form never displays existing credentials.

The button gesture and radio still require testing on the physical kit.

## Operation and recovery

- Every hour, the server checks the anonymous shared album using Google's unofficial web format. The format can change. Downloads use HTTPS with restricted destinations. No Google account credentials are required. An empty or failed sync retains earlier cached images. Removing a link alone does not erase cached photos.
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

Wire format is PF01 followed by a big-endian 32-bit length and CRC32, then 960,000 bytes of pixels, high nibble first. CRC detects corruption. Tailscale provides authentication and encryption. The receiver stages the whole frame in PSRAM before refreshing.
