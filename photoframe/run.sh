#!/bin/sh
# Keep the setup page available before either secret has been supplied.
set -eu
umask 077
# Preserve the enrolled node's original state file. Tailnet Lock and profile
# data also require an explicit directory that survives container replacement.
mkdir -p /data/cache /data/tailscale /run/tailscale
if [ -d /data/tailscale/tka ]; then
    echo "PhotoFrame: found existing Tailnet Lock directory at startup."
fi
# Existing enrollments keep working. New mTLS installs need no VPN.
python -u /app/setup_ui.py &
worker=$!
daemon=""
trap 'kill "$worker" ${daemon:+"$daemon"} 2>/dev/null || true' EXIT
trap 'exit 0' TERM INT
while kill -0 "$worker" 2>/dev/null; do
    if [ -n "$daemon" ]; then
        kill -0 "$daemon" 2>/dev/null || exit 1
    elif [ -e /data/enrolled ] || [ -e /data/login ] || [ -e /data/TS_AUTHKEY ] || [ -e /config/TS_AUTHKEY ]; then
        tailscaled --tun=userspace-networking --state=/data/tailscaled.state \
            --statedir=/data/tailscale --socket=/run/tailscale/tailscaled.sock --no-logs-no-support &
        daemon=$!
    fi
    sleep 2
done
exit 1
