import os

from dotenv import load_dotenv

load_dotenv()

# DB: mặc định SQLite. Dùng PostgreSQL: postgresql+psycopg://user:pass@host:5432/dbname
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./worksession.db")

# Telegram bot (tạo qua @BotFather), để trống = tắt thông báo
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_THREAD_ID = os.getenv("TELEGRAM_THREAD_ID", "").strip()  # topic trong group (tùy chọn)

TIMEZONE = os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh")

# App gửi heartbeat mỗi 60s. Quá số phút này không nhận được -> tự đóng phiên tại lần heartbeat cuối
HEARTBEAT_TIMEOUT_MIN = int(os.getenv("HEARTBEAT_TIMEOUT_MIN", "10"))
# Phiên dài quá số giờ này -> tự đóng (chống quên bấm kết thúc)
MAX_SESSION_HOURS = int(os.getenv("MAX_SESSION_HOURS", "12"))
# Giờ gửi báo cáo tổng hợp hằng ngày vào nhóm (HH:MM), để trống = tắt
DAILY_REPORT_TIME = os.getenv("DAILY_REPORT_TIME", "22:00").strip()

TOKEN_TTL_DAYS = int(os.getenv("TOKEN_TTL_DAYS", "30"))

# App tự kết thúc phiên khi không có thao tác chuột/bàn phím quá số phút này (khóa máy, tắt màn hình, bỏ đi...)
IDLE_TIMEOUT_MIN = int(os.getenv("IDLE_TIMEOUT_MIN", "15"))

# Mục tiêu số giờ làm mỗi tuần (tuần tính từ thứ Hai), hiển thị trong thông báo
WEEKLY_TARGET_HOURS = float(os.getenv("WEEKLY_TARGET_HOURS", "8"))
