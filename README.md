# WorkSession: chấm công theo phiên làm việc

Nhân viên tải app về, đăng nhập, bấm **Bắt đầu** / **Kết thúc**. Mỗi phiên và sự kiện được lưu vào DB,
và bot Telegram báo vào nhóm chat.

```
 App nhân viên (.exe)  ──HTTP──►  Server (FastAPI)  ──►  PostgreSQL / SQLite
   Bắt đầu / Kết thúc                  │
   heartbeat 60s/lần                   └──►  Bot Telegram ──► Nhóm chat
```

## Tính năng
- Đăng nhập theo tài khoản riêng của từng nhân viên. Mỗi người chỉ có 1 phiên đang chạy tại một thời điểm.
- Bấm Bắt đầu (kèm ghi chú công việc) và Kết thúc (kèm kết quả). Server tự tính số giờ và lưu DB.
- App hiển thị đồng hồ phiên, tổng giờ hôm nay / tuần / tháng và lịch sử 14 ngày.
- Tắt app rồi mở lại thì phiên vẫn tiếp tục (trạng thái lấy từ server).
- **Tự đóng phiên** nếu app mất kết nối quá `HEARTBEAT_TIMEOUT_MIN` phút (tính đến lần heartbeat cuối),
  hoặc phiên dài quá `MAX_SESSION_HOURS` giờ (chống quên bấm kết thúc).
- **Telegram**: báo khi bắt đầu, kết thúc, tự đóng phiên, và gửi báo cáo tổng hợp lúc `DAILY_REPORT_TIME`.
- **Báo cáo admin**: JSON, hoặc file CSV mở bằng Excel.

### Các bảng trong DB
| Bảng | Nội dung |
|---|---|
| `users` | tài khoản nhân viên |
| `work_sessions` | mỗi phiên: bắt đầu, kết thúc, `duration_seconds`, ghi chú, `end_reason` (manual/timeout/max_duration) |
| `session_events` | nhật ký sự kiện start / stop / auto_stop |
| `auth_tokens` | token đăng nhập của app |

Phiên làm việc qua nửa đêm được tính vào ngày bắt đầu.

---

## 1. Tạo bot Telegram
1. Nhắn [@BotFather](https://t.me/BotFather) lệnh `/newbot` để lấy **token**.
2. Thêm bot vào nhóm chat, rồi nhắn một tin bất kỳ trong nhóm.
3. Mở `https://api.telegram.org/bot<TOKEN>/getUpdates` và tìm `"chat":{"id":-100...}`. Đó là **TELEGRAM_CHAT_ID**.
   (Nếu không thấy, vào @BotFather → Bot Settings → Group Privacy → Turn off, rồi nhắn lại trong nhóm.)

## 2. Dựng server

### Cách A: Docker (khuyên dùng, kèm PostgreSQL)
```bash
cd server
cp .env.example .env        # điền TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, POSTGRES_PASSWORD
docker compose up -d --build
```

### Cách B: Python trực tiếp
```bash
cd server
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # bỏ trống DATABASE_URL = dùng SQLite
uvicorn main:app --host 0.0.0.0 --port 8000
```
> Chỉ chạy **1 worker** uvicorn, vì vòng lặp nền tự đóng phiên và gửi báo cáo không được chạy trùng.

### Tạo tài khoản
```bash
# Docker: thêm tiền tố  docker compose exec server
python manage.py create-user admin --name "Quản trị" --admin
python manage.py create-user an --name "Nguyễn Văn An"
python manage.py list-users
python manage.py set-password an
python manage.py disable an          # khóa tài khoản nghỉ việc
python manage.py report --from 2026-12-01 --to 2026-12-31
```

### Bảo mật
App gửi mật khẩu khi đăng nhập, nên khi chạy qua Internet hãy đặt server sau **HTTPS**
(Caddy hoặc Nginx + Let's Encrypt). Ví dụ với Caddy:
```
chamcong.congty.vn {
    reverse_proxy localhost:8000
}
```

## 3. Đóng gói app cho nhân viên (trên máy Windows)
```bat
cd client
build.bat
```
Kết quả nằm ở `client\dist\WorkSession.exe`. Copy file này vào `server/downloads/`. Nhân viên mở
`https://<server>/` sẽ thấy nút tải app.

Để nhân viên không phải gõ địa chỉ server, đặt cạnh file exe một file `server.txt` chứa URL server
(vd `https://chamcong.congty.vn`), hoặc sửa `DEFAULT_SERVER_URL` trong `client/app.py` trước khi build.

> Windows SmartScreen có thể cảnh báo vì exe chưa ký số. Nhân viên chọn *More info → Run anyway*,
> hoặc công ty mua chứng chỉ code signing để ký file.

## 4. API báo cáo cho admin
Đăng nhập lấy token, rồi gọi các API báo cáo:
```bash
TOKEN=$(curl -s -X POST https://<server>/api/login -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"..."}' | jq -r .token)

curl -H "Authorization: Bearer $TOKEN" "https://<server>/api/admin/report?date_from=2026-12-01&date_to=2026-12-31"
curl -H "Authorization: Bearer $TOKEN" "https://<server>/api/admin/report.csv?date_from=2026-12-01&date_to=2026-12-31" -o bangcong.csv
curl -H "Authorization: Bearer $TOKEN" https://<server>/api/admin/active
```
Tài liệu API đầy đủ: `https://<server>/docs`

## Cấu hình (`server/.env`)
| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DATABASE_URL` | SQLite | `postgresql+psycopg://user:pass@host:5432/db` |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | trống | trống = tắt thông báo |
| `TELEGRAM_THREAD_ID` | trống | gửi vào 1 topic của nhóm |
| `TIMEZONE` | Asia/Ho_Chi_Minh | múi giờ tính ngày / báo cáo |
| `HEARTBEAT_TIMEOUT_MIN` | 10 | mất kết nối bao lâu thì tự đóng phiên |
| `MAX_SESSION_HOURS` | 12 | phiên dài tối đa |
| `DAILY_REPORT_TIME` | 22:00 | giờ gửi báo cáo ngày, trống = tắt |
| `TOKEN_TTL_DAYS` | 30 | sau bao lâu app phải đăng nhập lại |
