#!/bin/sh
# The Supervisor persists /data, including the node identity, across restarts.
set -eu
umask 077
mkdir -p /data/cache /run/tailscale
if [ ! -s /config/GOOGLE_PHOTOS_ALBUM_URL ]; then
    echo "Missing album secret file in the app configuration directory."
    exit 1
fi
tailscaled --tun=userspace-networking --state=/data/tailscaled.state \
    --socket=/run/tailscale/tailscaled.sock --no-logs-no-support &
daemon=$!
trap 'kill "$daemon" 2>/dev/null || true' EXIT
# Wait for the control socket before attempting one-time enrollment.
for i in $(seq 1 30); do
    [ -S /run/tailscale/tailscaled.sock ] && break
    sleep 1
done
set -- --hostname=photo-server --accept-dns=false --timeout=60s
if [ -s /config/TS_AUTHKEY ]; then
    set -- "$@" --auth-key=file:/config/TS_AUTHKEY
fi
tailscale up "$@"
# Tailnet-only raw TCP. The app does not publish any host ports.
tailscale serve --bg --tcp=8080 tcp://127.0.0.1:8080
echo "Server address for USB provisioning:"
tailscale ip -4
python -u /app/server.py /data/cache --sync &
worker=$!
# Exit on either child failure so Supervisor can restart the complete service.
trap 'kill "$worker" "$daemon" 2>/dev/null || true' EXIT
trap 'exit 0' TERM INT
while kill -0 "$daemon" && kill -0 "$worker"; do sleep 3; done
exit 1
