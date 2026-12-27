#!/bin/sh
# Keep all cached media and credentials private to the app.
set -eu
umask 077
mkdir -p /data/cache
exec python -u /app/setup_ui.py
