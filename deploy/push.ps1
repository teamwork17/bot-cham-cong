# Đẩy code mới từ máy Windows lên server rồi restart service (thay cho rsync).
# Chạy:  powershell -ExecutionPolicy Bypass -File deploy\push.ps1
# Không đụng tới .env, .venv, DB, backups, downloads trên server. Không gửi thư mục hosting-access-hiep.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$tgz = Join-Path $env:TEMP "worksession_push.tgz"

tar -czf $tgz -C $root --exclude=hosting-access-hiep --exclude=__pycache__ --exclude=.venv `
    --exclude=*.db --exclude=.env --exclude=dist --exclude=build --exclude=downloads --exclude=backups `
    --exclude=*.zip server client deploy README.md HUONG-DAN-CAI-DAT.md HUONG-DAN-ADMIN.md
scp -q $tgz hosting:/tmp/worksession_push.tgz
Remove-Item $tgz
ssh hosting "tar --warning=no-unknown-keyword --delay-directory-restore -xzf /tmp/worksession_push.tgz -C ~/WorkSession && chmod -R u+rwX,go-w ~/WorkSession && rm /tmp/worksession_push.tgz && ~/WorkSession/server/.venv/bin/pip install -q -r ~/WorkSession/server/requirements.txt"
Write-Host "Da upload. Restart service (nhap mat khau sudo):"
ssh -t hosting "sudo systemctl restart worksession && systemctl is-active worksession"
