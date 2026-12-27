# Userspace networking needs neither a TUN device nor access to the host network.
FROM tailscale/tailscale:v1.106.6 AS vpn
FROM python:3.12-slim
COPY --from=vpn /usr/local/bin/tailscale /usr/local/bin/tailscaled /usr/local/bin/
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Never copy runtime state, photos, or extra files into the image.
COPY run.sh server.py delivery.py album.py setup_ui.py ota.py gallery.py ./
ENTRYPOINT ["/bin/sh", "/app/run.sh"]
