#!/usr/bin/env bash
# Cài WorkSession thành service chạy nền + HTTPS qua Caddy.
# Chạy trên server:  sudo bash ~/WorkSession/deploy/setup.sh worksession.windyselfhost.space
set -euo pipefail

DOMAIN="${1:?Cách dùng: sudo bash setup.sh <domain>}"
APP_USER="${SUDO_USER:-hiep}"
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)/server"
PORT=8000

[ "$(id -u)" -eq 0 ] || { echo "Hãy chạy bằng sudo"; exit 1; }
[ -x "$APP_DIR/.venv/bin/uvicorn" ] || { echo "Chưa có $APP_DIR/.venv - tạo venv và pip install trước"; exit 1; }
[ -f "$APP_DIR/.env" ] || { echo "Chưa có $APP_DIR/.env"; exit 1; }

echo "== 1. systemd service =="
cat > /etc/systemd/system/worksession.service <<EOF
[Unit]
Description=WorkSession server
After=network-online.target
Wants=network-online.target

[Service]
User=$APP_USER
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/.venv/bin/uvicorn main:app --host 127.0.0.1 --port $PORT --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now worksession
systemctl restart worksession
sleep 2
curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && echo "   service OK" || { echo "   service lỗi:"; journalctl -u worksession -n 30 --no-pager; exit 1; }

echo "== 2. Caddy (HTTPS) =="
CADDYFILE=/etc/caddy/Caddyfile
if grep -q "^$DOMAIN " "$CADDYFILE"; then
    echo "   $DOMAIN đã có trong Caddyfile, bỏ qua"
else
    cp "$CADDYFILE" "$CADDYFILE.bak.$(date +%Y%m%d%H%M%S)"
    cat >> "$CADDYFILE" <<EOF

$DOMAIN {
	reverse_proxy 127.0.0.1:$PORT
	header {
		Strict-Transport-Security "max-age=31536000"
		-Server
	}
}
EOF
    if caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1; then
        systemctl reload caddy
        echo "   đã thêm $DOMAIN và reload Caddy"
    else
        echo "   Caddyfile lỗi, khôi phục bản cũ"; cp "$(ls -t $CADDYFILE.bak.* | head -1)" "$CADDYFILE"; exit 1
    fi
fi

echo "== 3. Backup DB hằng ngày (03:00, giữ 30 bản) =="
DB="$APP_DIR/worksession.db"
cat > /etc/cron.d/worksession-backup <<EOF
0 3 * * * $APP_USER mkdir -p $APP_DIR/backups && cp $DB $APP_DIR/backups/worksession-\$(date +\%F).db && find $APP_DIR/backups -name '*.db' -mtime +30 -delete
EOF

echo
echo "Xong! Mở https://$DOMAIN để kiểm tra (DNS phải trỏ $DOMAIN về IP server)."
echo "Xem log: journalctl -u worksession -f"
