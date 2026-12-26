# WorkSession: Hướng dẫn quản trị

Tài liệu cho người vận hành hệ thống: build app, quản lý tài khoản, cập nhật server, xử lý sự cố.
Hướng dẫn cho nhân viên nằm ở [HUONG-DAN-CAI-DAT.md](HUONG-DAN-CAI-DAT.md).

## Thông tin nhanh

| Mục | Giá trị |
|---|---|
| Dashboard và trang tải app | https://worksession.windyselfhost.space |
| Server | `ssh hosting` (Ubuntu 24.04, user `hiep`) |
| Code trên server | `~/WorkSession/server` |
| Database | `~/WorkSession/server/worksession.db` (SQLite) |
| Backup tự động | `~/WorkSession/server/backups/`, lúc 03:00 hằng ngày, giữ 30 bản |
| Cấu hình | `~/WorkSession/server/.env` |
| Service | `worksession` (systemd), chạy ở `127.0.0.1:8000`, Caddy lo HTTPS |
| Bot Telegram | @worksessiontb_bot, gửi vào nhóm **Làm App**, topic **Báo cáo tiến độ** |

```
WorkSession/
├── server/        FastAPI + DB + bot Telegram + dashboard (static/dashboard.html)
├── client/        App desktop cho nhân viên (app.py, build.bat, chay.bat)
├── deploy/        setup.sh (cài service/HTTPS), push.ps1 (đẩy code lên server)
└── hosting-access-hiep/   SSH key, KHÔNG đưa lên server hay git
```

---

## 1. Quản lý tài khoản

Tất cả lệnh chạy trên server:
```bash
ssh hosting
cd ~/WorkSession/server
```

| Việc | Lệnh |
|---|---|
| Tạo nhân viên | `.venv/bin/python manage.py create-user an --name "Nguyễn Văn An"` |
| Tạo admin | `.venv/bin/python manage.py create-user boss --name "Tên" --admin` |
| Đổi tên hiển thị | `.venv/bin/python manage.py rename an --name "Tên mới"` |
| Đặt lại mật khẩu | `.venv/bin/python manage.py set-password an` |
| Khóa (nghỉ việc) | `.venv/bin/python manage.py disable an` |
| Mở khóa | `.venv/bin/python manage.py enable an` |
| Xem danh sách | `.venv/bin/python manage.py list-users` |
| Báo cáo giờ | `.venv/bin/python manage.py report --from 2026-12-01 --to 2026-12-31` |

- Lệnh tạo tài khoản sẽ hỏi mật khẩu 2 lần (tối thiểu 6 ký tự). Muốn đặt luôn thì thêm `--password xxx`.
- Tên đăng nhập luôn được lưu chữ thường. Tên hiển thị (`--name`) là tên xuất hiện trên Telegram và dashboard.
- Đổi mật khẩu hoặc khóa tài khoản sẽ đăng xuất người đó khỏi mọi máy.
- Tài khoản bị khóa không hiện trên dashboard, nhưng dữ liệu cũ vẫn giữ nguyên.
- **Admin** xem được dashboard như mọi người và có thêm nút **Xuất CSV**.

---

## 2. Build app (.exe) cho nhân viên

Làm trên máy Windows có cài Python.

1. Kiểm tra dòng `DEFAULT_SERVER_URL` trong `client/app.py` trỏ đúng
   `https://worksession.windyselfhost.space`.
2. Chạy `client\build.bat`. Script tự tạo `.venv`, cài PyInstaller và build.
3. Kết quả nằm ở `client\dist\WorkSession.exe` (khoảng 13 MB).
4. Đưa lên server cho nhân viên tải:
   ```powershell
   cd client
   scp dist\WorkSession.exe hosting:~/WorkSession/server/downloads/
   ```
5. Nếu có sửa `app.py`, cập nhật luôn gói zip cho bản chạy bằng Python:
   ```powershell
   Compress-Archive -Path app.py, chay.bat -DestinationPath WorkSession-python.zip -Force
   scp WorkSession-python.zip hosting:~/WorkSession/server/downloads/
   ```
   (Gói zip nên chứa thư mục `WorkSession\` bên trong. Nếu chỉ có 2 file như lệnh trên cũng chạy được.)

Không cần khởi động lại server sau khi đổi file trong `downloads/`.

**Ghi chú:**
- **Build bằng Python 3.12 hoặc 3.13**, không dùng 3.15. Python 3.15 đi kèm Tk 9, bị lỗi gõ tiếng Việt với UniKey
  (nhảy chữ, tự bôi đen). `build.bat` tự chọn bản Python có Tk 8.6 nếu máy đã cài.
- Logo nằm ở `client/icon.ico`. Muốn đổi màu hay hình thì sửa `make_icon.py` rồi chạy `python make_icon.py`.
- `build.bat` gọi `python -m PyInstaller` thay vì `pyinstaller.exe`, vì Smart App Control chặn `pyinstaller.exe`.
- File exe **chưa ký số**. Máy bật Smart App Control sẽ chặn hẳn, máy khác chỉ hiện cảnh báo SmartScreen.
  Muốn hết cảnh báo thì cần mua chứng chỉ code signing (khoảng 100–400 USD/năm) để ký file.
- App chỉ dùng thư viện chuẩn của Python (tkinter, urllib), không có thư viện ngoài.

---

## 3. Cập nhật code server

**Cách nhanh** (từ máy Windows, trong thư mục `WorkSession`):
```powershell
powershell -ExecutionPolicy Bypass -File deploy\push.ps1
```
Script đẩy code lên, cài thư viện mới nếu có, rồi restart service (sẽ hỏi mật khẩu sudo).
Script không đụng tới `.env`, database, backup và `downloads/`.

**Restart thủ công:**
```bash
sudo systemctl restart worksession
systemctl status worksession          # kiểm tra
journalctl -u worksession -f          # xem log trực tiếp
```

**Đổi cấu hình** (`nano ~/WorkSession/server/.env`) rồi restart:

| Biến | Hiện tại | Ý nghĩa |
|---|---|---|
| `WEEKLY_TARGET_HOURS` | 8 | Mục tiêu giờ/tuần/người (tin nhắn và dashboard) |
| `IDLE_TIMEOUT_MIN` | 15 | Không thao tác chuột/bàn phím bao lâu thì app tự kết thúc phiên (tính giờ đến lần thao tác cuối) |
| `HEARTBEAT_TIMEOUT_MIN` | 10 | App mất kết nối bao lâu thì tự đóng phiên |
| `MAX_SESSION_HOURS` | 12 | Phiên dài tối đa |
| `DAILY_REPORT_TIME` | 22:00 | Giờ gửi báo cáo ngày vào Telegram, để trống = tắt |
| `TELEGRAM_CHAT_ID` / `TELEGRAM_THREAD_ID` | -1005828473118 / 105 | Nhóm và topic nhận thông báo |

---

## 4. Telegram

- Bot gửi 4 loại tin: **bắt đầu**, **kết thúc** (kèm tiến độ tuần), **tự đóng phiên**, **báo cáo cuối ngày**.
- Đổi sang topic khác: copy link topic (`t.me/c/5828473118/105`) và lấy **số cuối** điền vào `TELEGRAM_THREAD_ID`.
- Đổi sang nhóm khác: thêm bot vào nhóm, lấy chat ID bằng `TeleBot\list_groups.bat`, sửa `TELEGRAM_CHAT_ID`.
- Token bị lộ: vào @BotFather → `/mybots` → chọn bot → **API Token → Revoke**, rồi điền token mới vào `.env`.

---

## 5. Sự cố thường gặp

| Hiện tượng | Kiểm tra / xử lý |
|---|---|
| Trang web không vào được | `systemctl status worksession` và `sudo systemctl status caddy`. Restart cái nào đang lỗi. |
| Lỗi 502 Bad Gateway | Service đang chết. Xem lỗi bằng `journalctl -u worksession -n 50`, sửa xong thì `sudo systemctl restart worksession`. |
| Không nhận tin Telegram | `journalctl -u worksession \| grep -i telegram`. `chat not found` = bot bị xóa khỏi nhóm hoặc sai ID. `Unauthorized` = sai token. `thread not found` = topic đã bị xóa. |
| Nhân viên báo "Không kết nối được tới server" | Mở thử link trên máy họ. Mạng công ty hoặc VPN có thể chặn. |
| Phiên bị tự đóng sai giờ | App bị tắt hoặc mất mạng quá 10 phút. Sửa giờ trực tiếp trong DB (xem bên dưới). |
| Quên mật khẩu admin | `manage.py set-password hiep` trên server. |
| SSH báo `Connection timed out` | Mạng đang chặn cổng 22. Tắt VPN hoặc đổi mạng (4G). |
| Hết hạn HTTPS | Caddy tự gia hạn. Nếu lỗi: `sudo journalctl -u caddy -n 50`. |

**Sửa giờ một phiên** (khi cần chỉnh tay):
```bash
cd ~/WorkSession/server && sqlite3 worksession.db
-- xem 10 phiên gần nhất
SELECT s.id, u.username, s.started_at, s.ended_at, s.duration_seconds, s.end_reason
FROM work_sessions s JOIN users u ON u.id = s.user_id ORDER BY s.id DESC LIMIT 10;
-- ví dụ: đặt phiên #12 kết thúc lúc 17:30 giờ VN (= 10:30 UTC)
UPDATE work_sessions SET ended_at = '2026-12-08 10:30:00', end_reason = 'manual',
  duration_seconds = CAST((julianday('2026-12-08 10:30:00') - julianday(started_at)) * 86400 AS INTEGER)
WHERE id = 12;
```
Thời gian trong DB lưu theo **UTC** (giờ VN trừ 7 tiếng). Nếu server chưa có `sqlite3` thì cài bằng `sudo apt install sqlite3`.

**Khôi phục từ backup:**
```bash
sudo systemctl stop worksession
cp ~/WorkSession/server/backups/worksession-2026-12-08.db ~/WorkSession/server/worksession.db
sudo systemctl start worksession
```
