"""WorkSession server: API cho app chấm công theo phiên + thông báo Telegram.

Chạy: uvicorn main:app --host 0.0.0.0 --port 8000   (chỉ 1 worker, vì có vòng lặp nền)
"""

import asyncio
import csv
import io
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

import config
import notifier
import service
from db import AuthToken, SessionLocal, User, WorkSession, as_utc, init_db, utcnow
from security import verify_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("worksession")

DOWNLOAD_DIR = Path(__file__).parent / "downloads"
DOWNLOAD_DIR.mkdir(exist_ok=True)
CLIENT_EXE = "WorkSession.exe"


# ---------- vòng lặp nền: tự đóng phiên treo + báo cáo hằng ngày ----------

def _close_stale() -> list[str]:
    with SessionLocal() as db:
        now = utcnow()
        closed = service.close_stale_sessions(db, now)
        db.commit()
        msgs = []
        for ws in closed:
            user = db.get(User, ws.user_id)
            msgs.append(notifier.msg_auto_stop(user, ws, service.summary(db, ws.user_id, now)))
            log.info("Tự đóng phiên #%s của %s (%s)", ws.id, user.username, ws.end_reason)
        return msgs


def _daily_report(day: date) -> str:
    with SessionLocal() as db:
        now = utcnow()
        rows = service.report(db, day, day, now)
        active = db.scalars(select(WorkSession).where(WorkSession.ended_at.is_(None))).all()
        names = [db.get(User, ws.user_id).full_name for ws in active]
        week_totals = {r["user_id"]: service.summary(db, r["user_id"], now)["week"] for r in rows}
        return notifier.msg_daily(day, rows, names, week_totals)


def _parse_report_time() -> Optional[tuple[int, int]]:
    if not config.DAILY_REPORT_TIME:
        return None
    hh, mm = config.DAILY_REPORT_TIME.split(":")
    return int(hh), int(mm)


async def background_loop() -> None:
    report_at = _parse_report_time()
    now_local = datetime.now(service.TZ)
    # Khởi động sau giờ báo cáo thì không gửi lại báo cáo hôm nay
    last_report = now_local.date() if report_at and (now_local.hour, now_local.minute) >= report_at else None
    while True:
        try:
            for msg in await asyncio.to_thread(_close_stale):
                await notifier.send(msg)
            if report_at:
                now_local = datetime.now(service.TZ)
                if (now_local.hour, now_local.minute) >= report_at and last_report != now_local.date():
                    last_report = now_local.date()
                    await notifier.send(await asyncio.to_thread(_daily_report, now_local.date()))
        except Exception:
            log.exception("Lỗi vòng lặp nền")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(background_loop())
    yield
    task.cancel()


app = FastAPI(title="WorkSession", lifespan=lifespan)
app.mount("/download", StaticFiles(directory=DOWNLOAD_DIR), name="download")


# ---------- auth ----------

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def current_user(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Chưa đăng nhập")
    tok = db.get(AuthToken, authorization[7:].strip())
    if not tok or as_utc(tok.expires_at) < utcnow():
        raise HTTPException(401, "Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại")
    user = db.get(User, tok.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Tài khoản đã bị khóa")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Chỉ admin được xem")
    return user


# ---------- schema ----------

class LoginIn(BaseModel):
    username: str
    password: str


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)
    # App gửi khi tự kết thúc do không hoạt động: phiên được tính đến lần thao tác cuối
    idle_seconds: Optional[int] = Field(None, ge=0, le=86400)


def _clean(note: Optional[str]) -> Optional[str]:
    note = (note or "").strip()
    return note or None


def user_out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "is_admin": u.is_admin}


def session_out(ws: WorkSession, now: datetime) -> dict:
    return {
        "id": ws.id,
        "started_at": as_utc(ws.started_at).isoformat(),
        "ended_at": as_utc(ws.ended_at).isoformat() if ws.ended_at else None,
        "duration_seconds": service.elapsed(ws, now),
        "active": ws.ended_at is None,
        "note_start": ws.note_start,
        "note_end": ws.note_end,
        "end_reason": ws.end_reason,
        "paused": ws.ended_at is None and ws.paused_at is not None,
        "paused_seconds": int(ws.paused_seconds or 0),
    }


# ---------- dashboard (trang chủ) ----------

DASHBOARD_HTML = Path(__file__).parent / "static" / "dashboard.html"


@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(DASHBOARD_HTML, media_type="text/html; charset=utf-8")


@app.get("/api/downloads")
def downloads():
    files = []
    for name, label in [(CLIENT_EXE, "Windows (.exe)"), ("WorkSession-python.zip", "Bản Python (.zip)")]:
        p = DOWNLOAD_DIR / name
        if p.exists():
            files.append({"name": name, "label": label, "url": f"/download/{name}", "size": p.stat().st_size})
    return {"files": files}


@app.get("/api/dashboard")
def dashboard(
    week: Optional[date] = None,
    weeks: int = Query(8, ge=1, le=26),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Tổng hợp giờ làm của cả nhóm theo tuần (tuần bắt đầu thứ Hai)."""
    now = utcnow()
    today = service.today_local(now)
    ref = week or today
    week_start = ref - timedelta(days=ref.weekday())
    week_end = week_start + timedelta(days=6)
    trend_start = week_start - timedelta(weeks=weeks - 1)

    users = list(db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.id)))
    s, e = service.local_range(trend_start, week_end)
    all_sessions = service.sessions_between(db, s, e)
    open_sessions = list(db.scalars(select(WorkSession).where(WorkSession.ended_at.is_(None))))
    active_ids = {ws.user_id for ws in open_sessions}
    paused_ids = {ws.user_id for ws in open_sessions if ws.paused_at is not None}

    # tuần đang xem: giờ theo từng ngày của từng người
    per_user = {u.id: {"days": [0] * 7, "total": 0, "sessions": 0} for u in users}
    trend = {(trend_start + timedelta(weeks=i)): {u.id: 0 for u in users} for i in range(weeks)}
    week_sessions = []
    names = {u.id: u.full_name for u in users}
    for ws in all_sessions:
        if ws.user_id not in per_user:
            continue
        sec = service.elapsed(ws, now)
        d = service.to_local(ws.started_at).date()
        trend[d - timedelta(days=d.weekday())][ws.user_id] += sec
        if week_start <= d <= week_end:
            row = per_user[ws.user_id]
            row["days"][d.weekday()] += sec
            row["total"] += sec
            row["sessions"] += 1
            week_sessions.append({**session_out(ws, now), "user_id": ws.user_id, "full_name": names[ws.user_id]})

    week_sessions.sort(key=lambda x: x["started_at"], reverse=True)
    return {
        "me": user_out(user),
        "today": today.isoformat(),
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "target_hours": config.WEEKLY_TARGET_HOURS,
        "users": [
            {"id": u.id, "full_name": u.full_name, "username": u.username, "active": u.id in active_ids,
             "paused": u.id in paused_ids, **per_user[u.id]}
            for u in users
        ],
        "trend": [
            {"week_start": ws_.isoformat(), "totals": [vals[u.id] for u in users]} for ws_, vals in sorted(trend.items())
        ],
        "sessions": week_sessions,
    }


@app.get("/api/health")
def health():
    return {"ok": True}


# ---------- API cho app ----------

@app.post("/api/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username.strip().lower()))
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    token = secrets.token_urlsafe(32)
    db.add(AuthToken(token=token, user_id=user.id, expires_at=utcnow() + timedelta(days=config.TOKEN_TTL_DAYS)))
    db.commit()
    return {"token": token, "user": user_out(user)}


@app.post("/api/logout")
def logout(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    if authorization and authorization.lower().startswith("bearer "):
        tok = db.get(AuthToken, authorization[7:].strip())
        if tok:
            db.delete(tok)
            db.commit()
    return {"ok": True}


@app.get("/api/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = utcnow()
    ws = service.get_active(db, user.id)
    return {
        "user": user_out(user),
        "active": session_out(ws, now) if ws else None,
        "summary": service.summary(db, user.id, now),
        "target_hours": config.WEEKLY_TARGET_HOURS,
        "idle_timeout_min": config.IDLE_TIMEOUT_MIN,
    }


@app.post("/api/sessions/start")
def start_session(
    body: NoteIn,
    request: Request,
    bg: BackgroundTasks,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    now = utcnow()
    if service.get_active(db, user.id):
        raise HTTPException(409, "Bạn đang có một phiên làm việc chưa kết thúc")
    host = request.client.host if request.client else None
    ws = service.open_session(db, user, _clean(body.note), host, now)
    db.commit()
    log.info("%s bắt đầu phiên #%s", user.username, ws.id)
    bg.add_task(notifier.send, notifier.msg_start(user, ws))
    return {"session": session_out(ws, now), "summary": service.summary(db, user.id, now)}


@app.post("/api/sessions/pause")
def pause(user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = utcnow()
    ws = service.get_active(db, user.id)
    if not ws:
        raise HTTPException(409, "Bạn chưa bắt đầu phiên làm việc nào")
    if ws.paused_at is not None:
        raise HTTPException(409, "Phiên đang tạm dừng rồi")
    service.pause_session(db, ws, now)
    db.commit()
    log.info("%s tạm dừng phiên #%s", user.username, ws.id)
    return {"session": session_out(ws, now), "summary": service.summary(db, user.id, now)}


@app.post("/api/sessions/resume")
def resume(user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = utcnow()
    ws = service.get_active(db, user.id)
    if not ws:
        raise HTTPException(409, "Bạn chưa bắt đầu phiên làm việc nào")
    if ws.paused_at is None:
        raise HTTPException(409, "Phiên không ở trạng thái tạm dừng")
    service.resume_session(db, ws, now)
    db.commit()
    log.info("%s tiếp tục phiên #%s", user.username, ws.id)
    return {"session": session_out(ws, now), "summary": service.summary(db, user.id, now)}


@app.post("/api/sessions/heartbeat")
def heartbeat(user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = utcnow()
    ws = service.get_active(db, user.id)
    if not ws:
        return {"active": False}
    ws.last_heartbeat = now
    db.commit()
    return {"active": True, "session": session_out(ws, now)}


@app.post("/api/sessions/stop")
def stop_session(
    body: NoteIn,
    bg: BackgroundTasks,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    now = utcnow()
    ws = service.get_active(db, user.id)
    if not ws:
        raise HTTPException(409, "Bạn chưa bắt đầu phiên làm việc nào")
    if body.idle_seconds:
        service.close_session(db, ws, now - timedelta(seconds=body.idle_seconds), "idle")
    else:
        service.close_session(db, ws, now, "manual", _clean(body.note))
    db.commit()
    summ = service.summary(db, user.id, now)
    log.info("%s kết thúc phiên #%s (%ss)", user.username, ws.id, ws.duration_seconds)
    msg = notifier.msg_auto_stop if ws.end_reason == "idle" else notifier.msg_stop
    bg.add_task(notifier.send, msg(user, ws, summ))
    return {"session": session_out(ws, now), "summary": summ}


@app.get("/api/sessions")
def my_sessions(
    days: int = Query(14, ge=1, le=92),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    now = utcnow()
    today = service.today_local(now)
    s, e = service.local_range(today - timedelta(days=days - 1), today)
    items = service.sessions_between(db, s, e, user.id)
    return {"sessions": [session_out(ws, now) for ws in reversed(items)]}


# ---------- API admin ----------

def _range(date_from: Optional[date], date_to: Optional[date]) -> tuple[date, date]:
    today = service.today_local(utcnow())
    d_from = date_from or today
    d_to = date_to or d_from
    if d_to < d_from:
        raise HTTPException(400, "date_to phải >= date_from")
    return d_from, d_to


@app.get("/api/admin/report")
def admin_report(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    d_from, d_to = _range(date_from, date_to)
    rows = service.report(db, d_from, d_to, utcnow())
    for r in rows:
        r["total_hours"] = round(r["total_seconds"] / 3600, 2)
    return {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "users": rows}


@app.get("/api/admin/report.csv")
def admin_report_csv(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    """Chi tiết từng phiên, mở được bằng Excel."""
    d_from, d_to = _range(date_from, date_to)
    now = utcnow()
    s, e = service.local_range(d_from, d_to)
    users = {u.id: u for u in db.scalars(select(User))}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Ngày", "Tài khoản", "Họ tên", "Bắt đầu", "Kết thúc", "Số giờ", "Công việc", "Kết quả", "Cách kết thúc"])
    for ws in service.sessions_between(db, s, e):
        u = users[ws.user_id]
        start_l = service.to_local(ws.started_at)
        end_l = service.to_local(ws.ended_at).strftime("%H:%M") if ws.ended_at else "đang chạy"
        w.writerow([
            start_l.strftime("%Y-%m-%d"), u.username, u.full_name, start_l.strftime("%H:%M"), end_l,
            round(service.elapsed(ws, now) / 3600, 2), ws.note_start or "", ws.note_end or "", ws.end_reason or "",
        ])
    filename = f"worksession_{d_from}_{d_to}.csv"
    return Response(
        content="﻿" + buf.getvalue(),  # BOM để Excel đọc đúng tiếng Việt
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/admin/active")
def admin_active(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    now = utcnow()
    out = []
    for ws in db.scalars(select(WorkSession).where(WorkSession.ended_at.is_(None))):
        u = db.get(User, ws.user_id)
        out.append({"username": u.username, "full_name": u.full_name, **session_out(ws, now)})
    return {"active": out}
