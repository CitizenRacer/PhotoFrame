# PhotoFrame

## Google Photos privacy rule

**Never share or commit the Google Photos album URL.** Treat the link and its tokens as secret credentials, even in this private repository.

- Refer to the secret only by the name `GOOGLE_PHOTOS_ALBUM_URL`. Never print or repeat its value in chat, code, documentation, tests, logs, errors, issues, pull requests, or build artifacts.
- Only the home server may read the secret at runtime and use it directly with Google Photos. Never send it to the frame, other people, or third-party services.
- Use synthetic data for tests. Redact redirects and signed media URLs before logging. If you encounter an exposure, stop and alert the owner without quoting the secret.

Prototype for the Seeed 7.09-inch Spectra 6 portrait panel. The Python server and portable C receiver run on a development machine. Hardware integration is pending.

## Requirements for every commit

- **Keep README.md current.** Before every commit, compare the README with the proposed changes. Update affected setup steps, configuration, examples, behavior, and project status in the same commit. If the README is already accurate, no edit is needed.
- **Comment all code for human readers.** Explain what each component does and why it works that way. Document assumptions, units, hardware constraints, and failure handling where they matter. Keep comments accurate as code changes and avoid restating obvious syntax.

## Local smoke test

Use Python 3.11+, Pillow and a C11 compiler. Run from the checkout.

    python -m pip install -r requirements.txt
    python test.py
    python server.py /path/to/dedicated/photo/cache

The last command starts a loopback-only server. Each TCP connection to port 8080 receives the current image and closes. JPEG and PNG files rotate in filename order every three hours aligned to UTC. The renderer corrects EXIF orientation, center crops to portrait and applies Floyd–Steinberg dithering. Use synthetic photos during development.

## Transport

PF01, big-endian uint32 payload length, big-endian uint32 CRC32, then 960000 bytes of pixels, high nibble first. The checksum detects transmission errors only. Empty albums close without a frame.

No application authentication or encryption is implemented. Keep on loopback until a dedicated Tailscale node and restrictive inbound grants are verified. The optional second argument selects the node IPv4 address. Range checking alone cannot verify interface ownership. Restrict TCP 8080 to the frame on the tailnet interface and check for broader grants.

## Hardware milestones

1. Connect the receiver callback to MicroLink TCP reads with a finite deadline. Persist device identity across sleep. Verify relay operation.
2. Stage in PSRAM and call the panel driver only after receive_frame succeeds. Check orientation and swatches against https://wiki.seeedstudio.com/7inch09_epaper_kit_with_esp_idf/
3. Add a home-only importer and Home Assistant packaging. Keep secrets outside the checkout and device. Never log album URLs, redirects or signed media links.
