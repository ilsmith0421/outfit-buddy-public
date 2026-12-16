#!/bin/sh
# Outfit Buddy setup: run once on the computer that will hold your closet (Linux or macOS).
#   ./setup.sh
# It checks what's needed, makes a private HTTPS certificate for this computer, writes the config,
# and (on Linux with systemd) installs two background services so it starts with the computer.
# On macOS, or without systemd, start it with ./run.sh instead.
# Run it again any time; it keeps your closet and your certificate.
set -eu

repo=$(cd "$(dirname "$0")" && pwd)
data=${OUTFIT_BUDDY_DATA:-$HOME/.local/share/outfit-buddy}
conf=$HOME/.config/outfit-buddy
port=${OUTFIT_BUDDY_PORT:-8446}      # HTTPS port the phone uses
caport=${OUTFIT_BUDDY_CA_PORT:-8447} # plain HTTP port that only hands out the certificate
sport=${OUTFIT_BUDDY_SERVER_PORT:-8791} # the closet server, on this computer only
tls=$data/tls

say() { printf '%s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1; }

# This computer's name on the home network.
if [ -n "${OUTFIT_BUDDY_HOST:-}" ]; then
  host=$OUTFIT_BUDDY_HOST
elif [ "$(uname)" = Darwin ]; then
  host="$(scutil --get LocalHostName).local"
else
  host="$(hostname -s 2>/dev/null || hostname).local"
fi
ip=$( (ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="src"){print $(i+1); exit}}') || true)
[ -z "$ip" ] && ip=$( (ipconfig getifaddr en0 2>/dev/null) || true)

say "== Outfit Buddy setup =="
say "Computer: $host${ip:+ ($ip)}"

missing=0
need python3 || { say "MISSING python3: install Python 3.9 or newer."; missing=1; }
need openssl || { say "MISSING openssl: install it (it comes with most systems)."; missing=1; }
need caddy || { say "MISSING caddy: install it (Arch: sudo pacman -S caddy, Debian/Ubuntu: sudo apt install caddy, macOS: brew install caddy)."; missing=1; }
claude_bin=${OUTFIT_BUDDY_CLAUDE:-$(command -v claude || true)}
[ -n "$claude_bin" ] || { say "MISSING claude: install Claude Code (https://claude.com/claude-code), then run 'claude' once and log in."; missing=1; }
[ "$missing" = 0 ] || { say "Install the missing pieces above, then run ./setup.sh again."; exit 1; }

mkdir -p "$data" "$tls" "$conf"
chmod 700 "$data" "$tls"

# A private certificate authority (only your phone trusts it) and a certificate for this computer.
if [ ! -f "$tls/ca.crt" ]; then
  say "Making your private certificate authority in $tls"
  openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 3650 \
    -subj "/CN=Outfit Buddy Home CA ($host)" -keyout "$tls/ca.key" -out "$tls/ca.crt" \
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" 2>/dev/null
  chmod 600 "$tls/ca.key"
fi
san="DNS:$host"; [ -n "$ip" ] && san="$san,IP:$ip"
if [ ! -f "$tls/server.crt" ] || [ "$(cat "$tls/server.san" 2>/dev/null)" != "$san" ] \
   || ! openssl x509 -checkend 2592000 -noout -in "$tls/server.crt" >/dev/null; then
  say "Making the HTTPS certificate for $san"
  openssl req -newkey rsa:2048 -nodes -sha256 -subj "/CN=$host" \
    -keyout "$tls/server.key" -out "$tls/server.csr" 2>/dev/null
  printf 'subjectAltName=%s\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n' "$san" > "$tls/server.ext"
  # 397 days: the most iOS accepts. ./setup.sh renews it when under 30 days are left.
  openssl x509 -req -in "$tls/server.csr" -CA "$tls/ca.crt" -CAkey "$tls/ca.key" -CAcreateserial \
    -days 397 -sha256 -extfile "$tls/server.ext" -out "$tls/server.crt" 2>/dev/null
  chmod 600 "$tls/server.key"
  printf '%s' "$san" > "$tls/server.san"
fi
mkdir -p "$data/ca-download"
openssl x509 -in "$tls/ca.crt" -outform der -out "$data/ca-download/outfit-buddy-ca.cer"

addrs="https://$host:$port"; [ -n "$ip" ] && addrs="$addrs, https://$ip:$port"
cat > "$conf/Caddyfile" <<CADDY
# Written by Outfit Buddy's setup.sh; run it again instead of editing this file.
{
	admin off
	auto_https off
	skip_install_trust
}

$addrs {
	tls $tls/server.crt $tls/server.key
	request_body {
		max_size 26MB
	}
	reverse_proxy 127.0.0.1:$sport
}

# Only hands out the certificate your phone installs once.
http://:$caport {
	root * $data/ca-download
	file_server
}
CADDY
caddy validate --config "$conf/Caddyfile" --adapter caddyfile >/dev/null 2>&1 \
  || { say "Caddy did not accept $conf/Caddyfile:"; caddy validate --config "$conf/Caddyfile" --adapter caddyfile; exit 1; }

cat > "$conf/env" <<ENV
OUTFIT_BUDDY_CLAUDE=$claude_bin
OUTFIT_BUDDY_DATA=$data
OUTFIT_BUDDY_CONF=$conf
OUTFIT_BUDDY_SERVER_PORT=$sport
ENV

if [ -t 0 ] && [ ! -f "$conf/asked" ]; then
  say ""
  say "A few optional questions (press Enter to skip any):"
  (cd "$repo/server" && python3 -m outfit_buddy.setup_questions --data "$data") && touch "$conf/asked"
fi

started=0
if [ "$(uname)" != Darwin ] && need systemctl && systemctl --user show-environment >/dev/null 2>&1; then
  units=$HOME/.config/systemd/user
  mkdir -p "$units"
  cat > "$units/outfit-buddy.service" <<UNIT
[Unit]
Description=Outfit Buddy closet server (127.0.0.1:$sport)
After=network-online.target

[Service]
WorkingDirectory=$repo/server
Environment=OUTFIT_BUDDY_CLAUDE=$claude_bin
Environment=PATH=$(dirname "$claude_bin"):$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=$(command -v python3) -m outfit_buddy --port $sport --data $data
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNIT
  cat > "$units/outfit-buddy-caddy.service" <<UNIT
[Unit]
Description=Outfit Buddy HTTPS (port $port)
After=outfit-buddy.service

[Service]
ExecStart=$(command -v caddy) run --config $conf/Caddyfile --adapter caddyfile
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNIT
  systemctl --user daemon-reload
  systemctl --user enable outfit-buddy.service outfit-buddy-caddy.service >/dev/null 2>&1
  systemctl --user restart outfit-buddy.service outfit-buddy-caddy.service
  started=1
  say "Installed and started the services (outfit-buddy, outfit-buddy-caddy)."
  say "  Logs: journalctl --user -u outfit-buddy -u outfit-buddy-caddy"
  say "  To keep them running while you're logged out: sudo loginctl enable-linger $USER"
fi

if [ "$started" = 1 ]; then
  ok=0
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    if curl -fsS --cacert "$tls/ca.crt" --resolve "$host:$port:127.0.0.1" "https://$host:$port/health" >/dev/null 2>&1; then ok=1; break; fi
    sleep 1
  done
  [ "$ok" = 1 ] && say "Health check: OK" || say "Health check failed: see the logs above."
else
  say "No systemd here: start Outfit Buddy with ./run.sh (keep that window open)."
fi

# Firewall hints (changes nothing).
if need ufw && sudo -n ufw status 2>/dev/null | grep -q "Status: active"; then
  say ""
  # This computer's /24 as a guess at the home network; check it against your router.
  subnet=${ip:+${ip%.*}.0/24}
  say "ufw is on. Let your home network reach Outfit Buddy (check the subnet is yours):"
  say "  sudo ufw allow from ${subnet:-<your home subnet>} to any port $port proto tcp"
  say "  sudo ufw allow from ${subnet:-<your home subnet>} to any port $caport proto tcp"
elif [ "$(uname)" = Darwin ]; then
  say "macOS may ask to allow incoming connections for caddy the first time: click Allow."
fi

say ""
say "== Now on your iPhone (same Wi-Fi) =="
say "1. In Safari open  http://${ip:-$host}:$caport/outfit-buddy-ca.cer  and tap Allow."
say "   Settings > General > VPN & Device Management > Outfit Buddy Home CA > Install."
say "   Settings > General > About > Certificate Trust Settings > turn on Outfit Buddy Home CA."
say "2. Install the app (see README: Install the app)."
say "3. Open it. When it asks for your server, enter:  https://$host:$port"
[ -n "$ip" ] && say "   (if that name doesn't work, use https://$ip:$port, but your IP can change)"
