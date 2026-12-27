#!/bin/sh
# Keep the setup page available before either secret has been supplied.
set -eu
umask 077
mkdir -p /data/cache /run/tailscale
tailscaled --tun=userspace-networking --state=/data/tailscaled.state \
    --socket=/run/tailscale/tailscaled.sock --no-logs-no-support &
daemon=$!
python -u /app/setup_ui.py &
worker=$!
# Terminate both processes together on Supervisor stop or a child failure.
trap 'kill "$worker" "$daemon" 2>/dev/null || true' EXIT
trap 'exit 0' TERM INT
while kill -0 "$daemon" && kill -0 "$worker"; do sleep 3; done
exit 1
