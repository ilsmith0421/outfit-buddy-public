#!/bin/sh
# Starts Outfit Buddy in this window (for macOS, or Linux without systemd). Ctrl-C stops it.
# Run ./setup.sh once first.
set -eu
repo=$(cd "$(dirname "$0")" && pwd)
conf=$HOME/.config/outfit-buddy
[ -f "$conf/env" ] || { echo "Run ./setup.sh first."; exit 1; }
set -a; . "$conf/env"; set +a
cd "$repo/server"
python3 -m outfit_buddy --port "$OUTFIT_BUDDY_SERVER_PORT" --data "$OUTFIT_BUDDY_DATA" &
server=$!
trap 'kill $server 2>/dev/null' EXIT INT TERM
caddy run --config "$conf/Caddyfile" --adapter caddyfile
