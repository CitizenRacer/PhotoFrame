# PhotoFrame

## Google Photos privacy rule

**Never share or commit the Google Photos album URL.** Treat the link and its tokens as secret credentials, even in private development copies.

- Refer to the secret only by the name `GOOGLE_PHOTOS_ALBUM_URL`. Never print or repeat its value in chat, code, documentation, tests, logs, errors, issues, pull requests, or build artifacts.
- Only the home server may read the secret at runtime and use it directly with Google Photos. Never send it to the frame, other people, or third-party services.
- Use synthetic data for tests. Redact redirects and signed media URLs before logging. If you encounter an exposure, stop and alert the owner without quoting the secret.

A home server converts Google Photos portraits for the Seeed 7.09-inch Spectra 6 kit. The ESP32-S3 wakes on guest Wi-Fi, fetches one frame over Tailscale and sleeps. The server runs as a Home Assistant app or a local Python process.

**Hardware validation pending.** Tested with synthetic images and compiled for ESP-IDF 5.5.2. The physical display, live Google album, Home Assistant installation and end-to-end tailnet connection still need validation.

## Requirements for every commit

- **Keep README.md current.** Before every commit, compare the README with the proposed changes. Update affected setup steps, configuration, examples, behavior, and project status in the same commit. If the README is already accurate, no edit is needed.
- **Comment all code for human readers.** Explain what each component does and why it works that way. Document assumptions, units, hardware constraints, and failure handling where they matter. Keep comments accurate as code changes and avoid restating obvious syntax.

## Home Assistant installation

1. In Tailscale, define tags for the server and frame. Limit the frame to the server on TCP 8080. Remove any broader rules that grant other devices access to the server, or the frame access to other resources. Only this policy authenticates clients. No public port, subnet router or Funnel is needed. Use an isolated test tailnet if unsure.
2. In Home Assistant, open Settings → Apps → App store → Repositories. Add `https://github.com/CitizenRacer/PhotoFrame`. Install PhotoFrame on amd64 or aarch64. The build installs Pillow from `photoframe/requirements.txt`.
3. On the home server, use the app's configuration directory under `/addon_configs/<repository-id>_photoframe/`. Create two plain text files directly there, each containing a single value. Restrict access to the files and backups.
   - `GOOGLE_PHOTOS_ALBUM_URL` holds the shared album link.
   - `TS_AUTHKEY` holds a one-use, non-ephemeral Tailscale auth key tagged for the server.
4. Start the app. Check the log for the Tailscale IPv4 address and successful sync. Delete the server key file after enrollment. The app keeps its node state and local photo cache under persistent `/data`. For re-enrollment supply a fresh key.
5. Check in the Tailscale admin console that only the frame can connect to the server port. Enable Serve on the tailnet if prompted. Confirm that workplace policy permits personal VPN devices.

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

Alternatively, from the extracted prebuilt bundle run `python flash.py PORT` in the same ESP-IDF environment. Provisioning asks for one or two 2.4 GHz WPA2/WPA3 networks, server IPv4 and the frame key. To change Wi-Fi, rerun provisioning with a blank key on an enrolled frame. Credentials and device identity are stored on flash without hardware encryption. Revoke lost devices in Tailscale.

## Operation and recovery

- Every hour, the server checks the anonymous shared album using Google's unofficial web format. The format can change. Downloads use HTTPS with restricted destinations. No Google account credentials are required. An empty or failed sync retains earlier cached images. Removing a link alone does not erase cached photos.
- Only photos taller than wide after EXIF orientation qualify. Landscape and square images are skipped. Eligible portraits are center-cropped to 1200 × 1600 and dithered with Floyd–Steinberg. Sorted cache entries rotate on three-hour UTC boundaries.
- The display fetches immediately on boot and sleeps three hours after an update. Press KEY1 for an early retry. Failed downloads or an empty portrait set leave the existing image in place and retry after 15 minutes. Initial boot needs access to network time, Tailscale control and relay services. MicroLink 4.0.0 is a third-party client.
- Test first on USB at home. Check serial output for a successful refresh, then confirm a second wake retains the same tailnet identity. Verify guest Wi-Fi and relayed transfers before relying on battery operation.
- The dual-controller driver follows [Seeed's hardware guide](https://wiki.seeedstudio.com/7inch09_epaper_kit_with_esp_idf/). It sends each half of every row to its corresponding controller. A refresh can take around 27 seconds.

## Development

Use Python 3.11+, Pillow and a C11 compiler. Use only synthetic data.

    python -m pip install -r photoframe/requirements.txt
    python test.py
    python photoframe/server.py /path/to/portrait/directory

The standalone server listens on loopback TCP 8080. Add `--sync` only on the home server with the secret supplied at runtime and a dedicated writable cache. Tailscale Serve forwards raw TCP to loopback. The app handles that automatically.

Wire format is PF01 followed by a big-endian 32-bit length and CRC32, then 960,000 bytes of pixels, high nibble first. CRC detects corruption. Tailscale provides authentication and encryption. The receiver stages the whole frame in PSRAM before refreshing.
