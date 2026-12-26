"""Gửi thông báo vào nhóm Telegram qua Bot API."""

import html
import logging
import re
from datetime import date
from typing import Optional

import httpx

import config
from db import User, WorkSession
from service import fmt_hm, to_local

log = logging.getLogger("notifier")
# httpx log ở mức INFO in cả URL chứa token bot -> tắt
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

LINE = "━━━━━━━━━━━━━━━━━━"
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]


async def send(text: str) -> None:
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        return
    payload = {
        "chat_id": config.TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if config.TELEGRAM_THREAD_ID:
        payload["message_thread_id"] = int(config.TELEGRAM_THREAD_ID)
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(url, json=payload)
            if r.status_code == 400 and "parse entities" in r.text:
                # Định dạng HTML lỗi -> gửi lại dạng chữ thường để không mất thông báo
                log.warning("Telegram từ chối HTML (%s), gửi lại dạng text", r.text[:200])
                payload.pop("parse_mode")
                payload["text"] = html.unescape(re.sub(r"<[^>]+>", "", text))
                r = await client.post(url, json=payload)
            if r.status_code != 200:
                log.warning("Telegram trả lỗi %s: %s", r.status_code, r.text[:300])
    except httpx.HTTPError as e:
        log.warning("Không gửi được Telegram: %s", type(e).__name__)


# ---------- định dạng ----------

def _esc(s: Optional[str]) -> str:
    return html.escape(s or "")


def dur(seconds: Optional[int]) -> str:
    """5400 -> '1h30m', 300 -> '5m', 0 -> '0m'."""
    seconds = int(seconds or 0)
    if 0 < seconds < 60:
        return "&lt;1m"  # tin nhắn dùng HTML nên phải escape dấu <
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h and m:
        return f"{h}h{m:02d}m"
    if h:
        return f"{h}h"
    return f"{m}m"


def _target_text() -> str:
    t = config.WEEKLY_TARGET_HOURS
    return f"{int(t)}h" if t == int(t) else f"{t:g}h"


def progress_bar(done_seconds: int, slots: int = 12) -> tuple[str, int]:
    target = config.WEEKLY_TARGET_HOURS * 3600
    pct = int(done_seconds * 100 / target) if target > 0 else 0
    filled = min(slots, round(slots * min(pct, 100) / 100))
    return "▰" * filled + "▱" * (slots - filled), pct


def _day_label(ws_time) -> str:
    d = to_local(ws_time)
    return f"{WEEKDAYS[d.weekday()]}, {d.strftime('%d/%m/%Y')}"


def _week_block(summary: dict, ws: Optional[WorkSession] = None, name: str = "") -> str:
    week = summary.get("week", 0)
    bar, pct = progress_bar(week)
    target = int(config.WEEKLY_TARGET_HOURS * 3600)
    remain = target - week
    just_reached = ws is not None and target > 0 and remain <= 0 and week - (ws.duration_seconds or 0) < target
    if just_reached:
        status = (
            f"🎉🏆 <b>CHÚC MỪNG {_esc(name).upper()}!</b>\n"
            f"Phiên này đã giúp bạn <b>đạt mục tiêu {_target_text()} của tuần</b>. "
            f"Cảm ơn sự chăm chỉ và cống hiến của bạn — tuyệt vời lắm! 👏"
        )
    elif remain <= 0:
        status = "🏆 <b>Đã đạt mục tiêu tuần!</b>"
    else:
        status = f"🎯 Còn <b>{dur(remain)}</b> để đạt mục tiêu tuần"
    return (
        f"📊 <b>THỐNG KÊ</b>\n"
        f"├ Hôm nay:  <b>{dur(summary.get('today', 0))}</b>\n"
        f"└ Tuần này: <b>{dur(week)}</b> / {_target_text()}\n"
        f"<code>{bar}</code>  <b>{pct}%</b>\n"
        f"{status}"
    )


def _notes(ws: WorkSession) -> str:
    parts = []
    if ws.note_start:
        parts.append(f"📋 <b>Công việc:</b> {_esc(ws.note_start)}")
    if ws.note_end:
        parts.append(f"✅ <b>Kết quả:</b> {_esc(ws.note_end)}")
    return "\n<blockquote>" + "\n".join(parts) + "</blockquote>" if parts else ""


# ---------- tin nhắn ----------

def msg_start(user: User, ws: WorkSession) -> str:
    note = f"\n<blockquote>📋 <b>Công việc:</b> {_esc(ws.note_start)}</blockquote>" if ws.note_start else ""
    return (
        f"🟢 <b>BẮT ĐẦU PHIÊN LÀM VIỆC</b>\n"
        f"{LINE}\n"
        f"👤 <b>{_esc(user.full_name)}</b>\n"
        f"🕐 Bắt đầu lúc <b>{fmt_hm(ws.started_at)}</b>\n"
        f"📅 {_day_label(ws.started_at)}"
        f"{note}"
    )


def _paused_line(ws: WorkSession) -> str:
    return f"\n⏸ Tạm dừng: {dur(ws.paused_seconds)} (không tính giờ)" if ws.paused_seconds else ""


def msg_stop(user: User, ws: WorkSession, summary: dict) -> str:
    return (
        f"🔴 <b>KẾT THÚC PHIÊN LÀM VIỆC</b>\n"
        f"{LINE}\n"
        f"👤 <b>{_esc(user.full_name)}</b>\n"
        f"🕐 {fmt_hm(ws.started_at)} → {fmt_hm(ws.ended_at)}   ⏱ <b>{dur(ws.duration_seconds)}</b>\n"
        f"📅 {_day_label(ws.started_at)}"
        f"{_paused_line(ws)}"
        f"{_notes(ws)}\n\n"
        f"{_week_block(summary, ws, user.full_name)}"
    )


def msg_auto_stop(user: User, ws: WorkSession, summary: dict) -> str:
    if ws.end_reason == "max_duration":
        why = f"Phiên kéo dài quá {config.MAX_SESSION_HOURS} giờ"
    elif ws.end_reason == "idle":
        why = f"Không có thao tác trên máy quá {config.IDLE_TIMEOUT_MIN} phút (tính giờ đến lần thao tác cuối)"
    else:
        why = f"App mất kết nối quá {config.HEARTBEAT_TIMEOUT_MIN} phút"
    return (
        f"⚠️ <b>PHIÊN TỰ ĐỘNG ĐÓNG</b>\n"
        f"{LINE}\n"
        f"👤 <b>{_esc(user.full_name)}</b>\n"
        f"❗ Lý do: <i>{why}</i>\n"
        f"🕐 {fmt_hm(ws.started_at)} → {fmt_hm(ws.ended_at)}   ⏱ <b>{dur(ws.duration_seconds)}</b>\n"
        f"📅 {_day_label(ws.started_at)}"
        f"{_paused_line(ws)}"
        f"{_notes(ws)}\n\n"
        f"{_week_block(summary, ws, user.full_name)}"
    )


def msg_daily(day: date, rows: list[dict], active_names: list[str], week_totals: dict[int, int]) -> str:
    lines = [
        f"📈 <b>BÁO CÁO NGÀY {day.strftime('%d/%m/%Y')}</b>",
        f"<i>{WEEKDAYS[day.weekday()]}</i>",
        LINE,
    ]
    if not rows:
        lines.append("Hôm nay chưa có phiên làm việc nào.")
    medals = ["🥇", "🥈", "🥉"]
    for i, r in enumerate(rows):
        icon = medals[i] if i < len(medals) else "▫️"
        week = week_totals.get(r["user_id"], 0)
        bar, pct = progress_bar(week, slots=8)
        lines.append(
            f"{icon} <b>{_esc(r['full_name'])}</b>\n"
            f"     Hôm nay <b>{dur(r['total_seconds'])}</b> · {r['sessions']} phiên\n"
            f"     Tuần <code>{bar}</code> {dur(week)}/{_target_text()} ({pct}%)"
        )
    if rows:
        total = sum(r["total_seconds"] for r in rows)
        lines.append(f"{LINE}\n⏱ Tổng cả nhóm hôm nay: <b>{dur(total)}</b>")
    if active_names:
        lines.append("🟢 Đang làm việc: " + ", ".join(f"<b>{_esc(n)}</b>" for n in active_names))
    return "\n".join(lines)
