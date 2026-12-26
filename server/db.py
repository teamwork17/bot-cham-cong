import time
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, create_engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

import config

_is_sqlite = config.DATABASE_URL.startswith("sqlite")
engine = create_engine(
    config.DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite trả về datetime không có tz -> coi là UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(256))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuthToken(Base):
    __tablename__ = "auth_tokens"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkSession(Base):
    """Một phiên làm việc: từ lúc bấm Bắt đầu đến lúc Kết thúc."""

    __tablename__ = "work_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_heartbeat: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[Optional[int]] = mapped_column(nullable=True)
    note_start: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    note_end: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # manual | timeout | max_duration
    end_reason: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    client_host: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # Tạm dừng: đang dừng từ lúc nào (None = đang chạy) + tổng số giây đã tạm dừng (không tính vào giờ làm)
    paused_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_seconds: Mapped[int] = mapped_column(default=0)

    user: Mapped[User] = relationship()


class SessionEvent(Base):
    """Nhật ký sự kiện: start / stop / auto_stop."""

    __tablename__ = "session_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[Optional[int]] = mapped_column(ForeignKey("work_sessions.id"), index=True, nullable=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


def _migrate() -> None:
    """Thêm cột mới vào DB cũ (create_all không tự thêm cột cho bảng đã tồn tại)."""
    cols = {c["name"] for c in inspect(engine).get_columns("work_sessions")}
    ts = "DATETIME" if _is_sqlite else "TIMESTAMP WITH TIME ZONE"
    with engine.begin() as conn:
        if "paused_at" not in cols:
            conn.execute(text(f"ALTER TABLE work_sessions ADD COLUMN paused_at {ts}"))
        if "paused_seconds" not in cols:
            conn.execute(text("ALTER TABLE work_sessions ADD COLUMN paused_seconds INTEGER NOT NULL DEFAULT 0"))


def init_db(retries: int = 15) -> None:
    # Chờ DB sẵn sàng (hữu ích khi chạy bằng docker-compose)
    for attempt in range(retries):
        try:
            Base.metadata.create_all(engine)
            _migrate()
            return
        except OperationalError:
            if attempt == retries - 1:
                raise
            time.sleep(2)
