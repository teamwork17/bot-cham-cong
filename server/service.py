"""Nghiệp vụ phiên làm việc: mở/đóng phiên, tính giờ, tự đóng phiên treo, báo cáo."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

import config
from db import SessionEvent, User, WorkSession, as_utc

TZ = ZoneInfo(config.TIMEZONE)


# ---------- tiện ích thời gian ----------

def to_local(dt: datetime) -> datetime:
    return as_utc(dt).astimezone(TZ)


def fmt_hm(dt: datetime) -> str:
    return to_local(dt).strftime("%H:%M")


def fmt_duration(seconds: Optional[int]) -> str:
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    return f"{h} giờ {m:02d} phút" if h else f"{m} phút"


def local_range(d_from: date, d_to: date) -> tuple[datetime, datetime]:
    """[đầu ngày d_from, đầu ngày sau d_to) theo giờ địa phương, quy ra UTC."""
    start = datetime.combine(d_from, time.min, TZ).astimezone(timezone.utc)
    end = datetime.combine(d_to + timedelta(days=1), time.min, TZ).astimezone(timezone.utc)
    return start, end


def today_local(now: datetime) -> date:
    return now.astimezone(TZ).date()


def elapsed(ws: WorkSession, now: datetime) -> int:
    if ws.ended_at is not None:
        return int(ws.duration_seconds or 0)
    return worked_seconds(ws, now)


# ---------- phiên ----------

def get_active(db: Session, user_id: int) -> Optional[WorkSession]:
    return db.scalar(
        select(WorkSession)
        .where(WorkSession.user_id == user_id, WorkSession.ended_at.is_(None))
        .order_by(WorkSession.started_at.desc())
    )


def log_event(db: Session, ws: WorkSession, event_type: str, detail: Optional[str] = None) -> None:
    db.add(SessionEvent(session_id=ws.id, user_id=ws.user_id, event_type=event_type, detail=detail))


def open_session(db: Session, user: User, note: Optional[str], host: Optional[str], now: datetime) -> WorkSession:
    ws = WorkSession(
        user_id=user.id,
        started_at=now,
        last_heartbeat=now,
        note_start=note,
        client_host=host,
    )
    db.add(ws)
    db.flush()
    log_event(db, ws, "start", note)
    return ws


def worked_seconds(ws: WorkSession, until: datetime) -> int:
    """Giờ làm thực = (until - bắt đầu) - thời gian đã tạm dừng - đoạn đang tạm dừng (nếu có)."""
    total = (until - as_utc(ws.started_at)).total_seconds() - (ws.paused_seconds or 0)
    if ws.paused_at is not None:
        total -= max(0.0, (until - as_utc(ws.paused_at)).total_seconds())
    return max(0, int(total))


def pause_session(db: Session, ws: WorkSession, now: datetime) -> None:
    ws.paused_at = now
    ws.last_heartbeat = now
    log_event(db, ws, "pause")


def resume_session(db: Session, ws: WorkSession, now: datetime) -> None:
    ws.paused_seconds = (ws.paused_seconds or 0) + max(0, int((now - as_utc(ws.paused_at)).total_seconds()))
    ws.paused_at = None
    ws.last_heartbeat = now
    log_event(db, ws, "resume")


def close_session(db: Session, ws: WorkSession, ended_at: datetime, reason: str, note: Optional[str] = None) -> None:
    started = as_utc(ws.started_at)
    ended_at = max(ended_at, started)
    ws.duration_seconds = worked_seconds(ws, ended_at)
    if ws.paused_at is not None:  # kết thúc khi đang tạm dừng: cộng nốt đoạn dừng
        ws.paused_seconds = (ws.paused_seconds or 0) + max(0, int((ended_at - as_utc(ws.paused_at)).total_seconds()))
        ws.paused_at = None
    ws.ended_at = ended_at
    ws.end_reason = reason
    ws.note_end = note
    log_event(db, ws, "stop" if reason == "manual" else "auto_stop", note or reason)


def sessions_between(db: Session, start_utc: datetime, end_utc: datetime, user_id: Optional[int] = None) -> list[WorkSession]:
    """Các phiên có thời điểm bắt đầu nằm trong khoảng (phiên qua đêm tính vào ngày bắt đầu)."""
    q = select(WorkSession).where(WorkSession.started_at >= start_utc, WorkSession.started_at < end_utc)
    if user_id is not None:
        q = q.where(WorkSession.user_id == user_id)
    return list(db.scalars(q.order_by(WorkSession.started_at)))


def summary(db: Session, user_id: int, now: datetime) -> dict:
    today = today_local(now)
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)

    def total(d_from: date) -> int:
        s, e = local_range(d_from, today)
        return sum(elapsed(ws, now) for ws in sessions_between(db, s, e, user_id))

    return {"today": total(today), "week": total(week_start), "month": total(month_start)}


def close_stale_sessions(db: Session, now: datetime) -> list[WorkSession]:
    """Tự đóng phiên mất heartbeat quá lâu hoặc kéo dài quá MAX_SESSION_HOURS."""
    timeout = timedelta(minutes=config.HEARTBEAT_TIMEOUT_MIN)
    max_len = timedelta(hours=config.MAX_SESSION_HOURS)
    closed = []
    for ws in db.scalars(select(WorkSession).where(WorkSession.ended_at.is_(None))):
        started = as_utc(ws.started_at)
        last_hb = as_utc(ws.last_heartbeat)
        if now - started > max_len:
            close_session(db, ws, started + max_len, "max_duration")
            closed.append(ws)
        elif now - last_hb > timeout:
            close_session(db, ws, last_hb, "timeout")
            closed.append(ws)
    return closed


def report(db: Session, d_from: date, d_to: date, now: datetime) -> list[dict]:
    s, e = local_range(d_from, d_to)
    per_user: dict[int, dict] = defaultdict(lambda: {"sessions": 0, "total_seconds": 0})
    for ws in sessions_between(db, s, e):
        row = per_user[ws.user_id]
        row["sessions"] += 1
        row["total_seconds"] += elapsed(ws, now)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(per_user.keys())))} if per_user else {}
    rows = [
        {
            "user_id": uid,
            "username": users[uid].username,
            "full_name": users[uid].full_name,
            **data,
        }
        for uid, data in per_user.items()
    ]
    rows.sort(key=lambda r: r["total_seconds"], reverse=True)
    return rows
