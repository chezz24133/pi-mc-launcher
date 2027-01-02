#!/bin/sh
# Installs or updates the friends server as a service of the current user. Needs Python 3.11 or newer, and no root.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
app="${XDG_DATA_HOME:-$HOME/.local/share}/pimc-friends"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
port="${PORT:-8790}"
site="${SITE:-https://chezz.party}"               # the website
auth="${AUTH:-https://auth.chezz.party}"          # where people sign in with Discord
discord="${DISCORD_APP:-1467575385255448630}"

python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is needed"; exit 1; }
mkdir -p "$app" "$units"
chmod 700 "$app" # who is friends with whom is nobody else's business
mkdir -p "$app/web"
cp "$here/web/"* "$app/web/"
cp "$here/friends_server.py" "$here/website.py" "$here/dev_menu.py" "$here/../src/pi_mc_launcher/core/websocket.py" "$app/"
cat > "$units/pimc-friends.service" <<EOF
[Unit]
Description=PiMC friends server

[Service]
ExecStart=/usr/bin/python3 "$app/friends_server.py" --port $port --data "$app" --site "$site" --auth "$auth" --discord-app "$discord"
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
echo "Running on http://127.0.0.1:$port. Point a Cloudflare tunnel hostname for the launchers, one for $site and one for $auth at that address."
[ -f "$app/discord_secret" ] ||
  echo "To let people sign in on the website with Discord: python3 \"$app/friends_server.py\" discord-secret"
[ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" = yes ] ||
  echo "It stops when you log out. To keep it running: sudo loginctl enable-linger $(id -un)"
