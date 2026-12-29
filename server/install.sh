#!/bin/sh
# Installs or updates the friends server as a service of the current user. Needs Python 3.11 or newer, and no root.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
app="${XDG_DATA_HOME:-$HOME/.local/share}/pimc-friends"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
port="${PORT:-8790}"

python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is needed"; exit 1; }
mkdir -p "$app" "$units"
chmod 700 "$app" # who is friends with whom is nobody else's business
cp "$here/friends_server.py" "$here/../src/pi_mc_launcher/websocket.py" "$app/"
cat > "$units/pimc-friends.service" <<EOF
[Unit]
Description=PiMC friends server

[Service]
ExecStart=/usr/bin/python3 "$app/friends_server.py" --port $port --data "$app"
Restart=always
RestartSec=5
MemoryMax=400M
NoNewPrivileges=yes
LimitNOFILE=4096

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable pimc-friends.service
systemctl --user restart pimc-friends.service
sleep 1
systemctl --user --no-pager --lines=3 status pimc-friends.service
echo
echo "Running on http://127.0.0.1:$port. Point a Cloudflare tunnel hostname at that address."
[ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" = yes ] ||
  echo "It stops when you log out. To keep it running: sudo loginctl enable-linger $(id -un)"
