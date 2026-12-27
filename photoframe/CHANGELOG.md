## 0.5.5

- Allow initial enrollment with a matching external P-384 key through authenticated ingress.

## 0.5.4

- Generate ECDSA P-384 client keys and SHA-384 certificate requests. Existing installations retain their previous pairing until a matching certificate is installed. Firmware signing is unchanged.

## 0.5.3

- Simplify the app to album sync, gallery management and Cloudflare mTLS. Remove the old VPN service and firmware upload form. Signed updates come from GitHub.
- Show the app icon inside the web interface.

## 0.5.2

- Display the supplied PhotoFrame artwork in the app store and app details.

- Use Supervisor’s current app_config mount name. Test both current and next photo slots through the protected public endpoint.

## 0.5.1

- Verify the public mTLS route from Home Assistant without exporting credentials. Start the legacy daemon only when requested or previously enrolled.

## 0.5.0

- Add a dedicated internal photo listener on 8100, with a separate origin credential. No host port is published.
- Generate a private key on the server and export a USB pairing file through authenticated ingress. Keep existing gallery and legacy transport settings.

## 0.4.4

- Persist legacy network profile data across app restarts. Existing installations retain their node identity. No frame firmware update is required.

## 0.4.3

- Show the running Home Assistant app version on the PhotoFrame page so it can be checked independently of the update notification.
- Include release notes in Home Assistant. No frame firmware change is required.

## 0.4.2

- Remove individual or multiple portraits from rotation and undo the most recent removal.

## 0.4.1

- Browse cached portraits through the private Home Assistant gallery.

## 0.4.0

- Queue frame firmware updates and show the last reported frame version.
