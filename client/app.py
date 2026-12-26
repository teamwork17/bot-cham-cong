"""WorkSession - app chấm công theo phiên cho nhân viên.

Chỉ dùng thư viện chuẩn của Python (tkinter, urllib, ctypes) để chạy được cả trên máy bật Smart App Control.
"""

import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from tkinter import messagebox, ttk

APP_NAME = "WorkSession"
DEFAULT_SERVER_URL = "https://worksession.windyselfhost.space"
HEARTBEAT_SEC = 60
IDLE_CHECK_SEC = 15
WARN_BEFORE_SEC = 120  # cảnh báo trên thẻ nổi trước khi tự kết thúc

CONFIG_DIR = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), APP_NAME)
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

REASON_TEXT = {"timeout": "tự đóng · mất kết nối", "max_duration": "tự đóng · quá giờ", "idle": "tự đóng · không hoạt động"}
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]


# ---------- hệ thống (Windows) ----------

def system_dark() -> bool:
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except Exception:  # noqa: BLE001
        return False


def enable_dpi_awareness():
    """Per-monitor DPI aware (v2). Nếu chỉ 'system aware', khi kéo cửa sổ sang màn hình khác tỉ lệ (vd 100% ↔ 125%)
    Windows tự co giãn cửa sổ, Tk ép lại kích thước -> vòng lặp vô hạn: thẻ giật tung rồi app treo."""
    try:
        import ctypes
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
            return
    except Exception:  # noqa: BLE001
        pass
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor (Windows 8.1)
    except Exception:  # noqa: BLE001
        pass


def set_app_id():
    """Để taskbar hiện icon WorkSession thay vì icon Python."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WorkSession.Client")
    except Exception:  # noqa: BLE001
        pass


def apply_icon(win):
    try:
        if getattr(sys, "frozen", False):
            win.iconbitmap(default=sys.executable)  # icon nhúng trong file exe
        else:
            ico = os.path.join(app_dir(), "icon.ico")
            if os.path.exists(ico):
                win.iconbitmap(default=ico)
    except tk.TclError:
        pass


def set_dark_titlebar(win, dark: bool):
    try:
        import ctypes
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        value = ctypes.c_int(1 if dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:  # noqa: BLE001
        pass


def idle_seconds() -> float:
    """Số giây kể từ lần cuối có thao tác chuột/bàn phím trên máy (khóa máy, tắt màn hình đều tính là không hoạt động)."""
    try:
        import ctypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((now - lii.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:  # noqa: BLE001
        return 0.0  # không phải Windows -> không kiểm tra


# ---------- cấu hình ----------

def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def default_server_url() -> str:
    """Admin có thể đặt file server.txt (chứa URL server) cạnh file exe."""
    try:
        with open(os.path.join(app_dir(), "server.txt"), encoding="utf-8") as f:
            url = f.read().strip()
            if url:
                return url
    except OSError:
        pass
    return DEFAULT_SERVER_URL


def load_config() -> dict:
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


# ---------- API ----------

class ApiError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class Api:
    def __init__(self, base_url: str, token: str = None):
        self.base = base_url.rstrip("/")
        self.token = token

    def _req(self, method: str, path: str, json_body=None, params=None):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json", "User-Agent": "WorkSession-client"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if method != "GET":
            data = json.dumps(json_body or {}).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read().decode("utf-8")).get("detail")
            except (ValueError, AttributeError):
                detail = None
            if not isinstance(detail, str):
                detail = f"Lỗi server ({e.code})"
            raise ApiError(detail, e.code)
        except (urllib.error.URLError, OSError, ValueError):
            raise ApiError("Không kết nối được tới server. Kiểm tra mạng hoặc địa chỉ server.")

    def login(self, username, password):
        data = self._req("POST", "/api/login", {"username": username, "password": password})
        self.token = data["token"]
        return data

    def logout(self):
        return self._req("POST", "/api/logout")

    def me(self):
        return self._req("GET", "/api/me")

    def start(self, note):
        return self._req("POST", "/api/sessions/start", {"note": note})

    def stop(self, note, idle=None):
        body = {"note": note}
        if idle:
            body["idle_seconds"] = int(idle)
        return self._req("POST", "/api/sessions/stop", body)

    def pause(self):
        return self._req("POST", "/api/sessions/pause")

    def resume(self):
        return self._req("POST", "/api/sessions/resume")

    def heartbeat(self):
        return self._req("POST", "/api/sessions/heartbeat")

    def sessions(self, days=14):
        return self._req("GET", "/api/sessions", params={"days": days})


# ---------- định dạng ----------

def parse_dt(s: str) -> datetime:
    return datetime.fromisoformat(s).astimezone()


def fmt_clock(sec: int) -> str:
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def fmt_dur(sec) -> str:
    sec = int(sec or 0)
    if 0 < sec < 60:
        return "<1m"
    h, rem = divmod(sec, 3600)
    m = rem // 60
    if h and m:
        return f"{h}h{m:02d}m"
    return f"{h}h" if h else f"{m}m"


# ---------- giao diện ----------

LIGHT = dict(
    page="#f4f5f7", surface="#ffffff", surface2="#f1f3f5", text="#191919", text2="#6b7280", border="#e3e6ea",
    accent="#257de0", accent_hover="#1b64be", start="#16a34a", start_hover="#15803d", stop="#dc3c3d",
    stop_hover="#b92f30", good_ink="#0f7a26", good_bg="#e6f6ea", idle_bg="#eef0f3", warn="#b26b00",
    track="#e9ecef", input="#f6f7f9", sel="#dbeafe",
)
DARK = dict(
    page="#0f0f10", surface="#1a1a1c", surface2="#232326", text="#efefef", text2="#9ca3af", border="#2e2e33",
    accent="#338ced", accent_hover="#519ced", start="#16a34a", start_hover="#1fb456", stop="#dc3c3d",
    stop_hover="#e85556", good_ink="#53c556", good_bg="#123019", idle_bg="#26262a", warn="#fbb315",
    track="#2a2a2e", input="#232326", sel="#1e3a5f",
)


def round_rect(c, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


class Card(tk.Canvas):
    """Khung bo góc, nội dung đặt trong self.inner."""

    def __init__(self, master, t, s, pad=16, radius=14):
        super().__init__(master, bg=t["page"], highlightthickness=0, bd=0)
        self.t, self.pad, self.radius = t, int(pad * s), int(radius * s)
        self.inner = tk.Frame(self, bg=t["surface"])
        self._win = self.create_window(self.pad, self.pad, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._fit)
        self.bind("<Configure>", self._redraw)

    def _fit(self, _e=None):
        self.configure(height=self.inner.winfo_reqheight() + 2 * self.pad)

    def _redraw(self, _e=None):
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("bg")
        round_rect(self, 1, 1, w - 1, h - 1, self.radius, fill=self.t["surface"], outline=self.t["border"], tags="bg")
        self.tag_lower("bg")
        self.itemconfigure(self._win, width=max(1, w - 2 * self.pad), height=max(1, h - 2 * self.pad))


class RoundButton(tk.Canvas):
    def __init__(self, master, text, command, bg, hover, fg="#ffffff", parent_bg="#ffffff",
                 height=44, radius=10, font=None):
        super().__init__(master, height=height, bg=parent_bg, highlightthickness=0, bd=0, cursor="hand2")
        self.text, self.command, self.bg_c, self.hover_c, self.fg = text, command, bg, hover, fg
        self.radius, self.font = radius, font
        self.enabled, self.hovering = True, False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._click)

    def configure_button(self, text=None, bg=None, hover=None, fg=None):
        if fg is not None:
            self.fg = fg
        if text is not None:
            self.text = text
        if bg is not None:
            self.bg_c = bg
        if hover is not None:
            self.hover_c = hover
        self._draw()

    def set_enabled(self, on: bool):
        self.enabled = on
        self.configure(cursor="hand2" if on else "arrow")
        self._draw()

    def _hover(self, on):
        self.hovering = on
        self._draw()

    def _click(self, e):
        if self.enabled and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self.command()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        fill = self.hover_c if (self.hovering and self.enabled) else self.bg_c
        round_rect(self, 0, 0, w, h, self.radius, fill=fill, outline=fill)
        label = self.text if self.enabled else "Đang xử lý…"
        self.create_text(w / 2, h / 2, text=label, fill=self.fg, font=self.font)
        if not self.enabled:
            self.create_rectangle(0, 0, w, h, fill=self["bg"], stipple="gray50", outline="")


class ProgressBar(tk.Canvas):
    def __init__(self, master, t, s, height=10):
        super().__init__(master, height=int(height * s), bg=t["surface"], highlightthickness=0, bd=0)
        self.t, self.value, self.color = t, 0.0, t["accent"]
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, value: float, color: str):
        self.value, self.color = max(0.0, min(1.0, value)), color
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        round_rect(self, 0, 0, w, h, h / 2, fill=self.t["track"], outline=self.t["track"])
        if self.value > 0:
            fw = max(h, w * self.value)
            round_rect(self, 0, 0, fw, h, h / 2, fill=self.color, outline=self.color)


class MiniTimer(tk.Toplevel):
    """Thẻ nổi nhỏ luôn nằm trên cùng: đồng hồ + Tạm dừng/Tiếp tục + Kết thúc + mở app. Kéo thả được."""

    KEY = "#010203"  # màu nền trong suốt -> thẻ bo góc

    def __init__(self, app):
        super().__init__(app)
        self.app, t, px = app, app.t, app.px
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=self.KEY)
        try:
            self.attributes("-transparentcolor", self.KEY)
        except tk.TclError:
            pass
        # thẻ 1 dòng dạng viên thuốc: ● 01:23:45   ↗  (❚❚) (■)
        self.BASE_H = px(44)
        self.W, self.H = px(214), self.BASE_H
        cy = self.BASE_H / 2
        c = self.c = tk.Canvas(self, width=self.W, height=self.H, bg=self.KEY, highlightthickness=0, bd=0)
        c.pack()
        round_rect(c, 1, 1, self.W - 2, self.BASE_H - 2, px(21), fill=t["surface"], outline=t["border"], tags="drag")
        self.dot = c.create_oval(px(14), cy - px(4), px(22), cy + px(4), fill=t["start"], outline="", tags="drag")
        self.timer = c.create_text(px(29), cy, anchor="w", text="00:00:00", fill=t["text"],
                                   font=("Segoe UI Semibold", 13), tags="drag")
        # nút mở app (mũi tên nhỏ)
        self.open_btn = c.create_text(self.W - px(80), cy, anchor="center", text="↗", fill=t["accent"],
                                      font=("Segoe UI Semibold", 12), tags="open")
        c.tag_bind("open", "<Button-1>", lambda e: app.show_window())
        c.tag_bind("open", "<Enter>", lambda e: c.configure(cursor="hand2"))
        c.tag_bind("open", "<Leave>", lambda e: c.configure(cursor=""))
        # nút tròn: tạm dừng/tiếp tục + kết thúc
        r = px(15)
        self.btn_pause = self._circle_btn(self.W - px(54), cy, r, "pause", app.pause_toggle)
        self.btn_stop = self._circle_btn(self.W - px(21), cy, r, "stop", app.stop_from_mini)
        # kéo thả
        c.tag_bind("drag", "<ButtonPress-1>", self._drag_start)
        c.tag_bind("drag", "<B1-Motion>", self._drag_move)
        c.tag_bind("drag", "<ButtonRelease-1>", self._drag_end)
        c.tag_bind("drag", "<Double-Button-1>", lambda e: app.show_window())
        self.paused = None
        self._place()

    def _circle_btn(self, cx, cy, r, name, command):
        t, c = self.app.t, self.c
        tag = f"btn_{name}"
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=t["surface2"], outline="", tags=(tag, f"{tag}_bg"))
        c.tag_bind(tag, "<Enter>", lambda e: self._hover(name, True))
        c.tag_bind(tag, "<Leave>", lambda e: self._hover(name, False))
        c.tag_bind(tag, "<ButtonRelease-1>", lambda e: command())
        return dict(cx=cx, cy=cy, r=r, tag=tag, hover=False)

    def _hover(self, name, on):
        # Chỉ đổi màu nền nút. KHÔNG xoá/vẽ lại icon ở đây: xoá item đang nằm dưới chuột làm canvas
        # phát lại Leave/Enter -> gọi lại _hover -> vòng lặp vô hạn -> app treo (lỗi bấm nút nhỏ bị crash).
        b = self.btn_pause if name == "pause" else self.btn_stop
        if b["hover"] == on:
            return
        b["hover"] = on
        self.c.configure(cursor="hand2" if on else "")
        self._paint_bg(name, b)

    def _paint_bg(self, name, b):
        t = self.app.t
        if name == "stop":
            fill = t["stop_hover"] if b["hover"] else t["stop"]
        else:
            fill = t["border"] if b["hover"] else t["surface2"]
        self.c.itemconfigure(f"{b['tag']}_bg", fill=fill)

    def _draw_buttons(self):
        """Vẽ icon nút (chỉ gọi khi đổi trạng thái chạy/tạm dừng). Icon ở state=disabled để chuột
        'xuyên qua' xuống nền tròn -> không sinh sự kiện Enter/Leave khi icon được vẽ lại."""
        t, c, px = self.app.t, self.c, self.app.px
        for name, b in (("pause", self.btn_pause), ("stop", self.btn_stop)):
            tag, cx, cy = b["tag"], b["cx"], b["cy"]
            c.delete(f"{tag}_icon")
            self._paint_bg(name, b)
            ink = "#ffffff" if name == "stop" else t["text"]
            s = px(5)
            kw = dict(outline="", tags=(f"{tag}_icon",), state="disabled")
            if name == "stop":
                c.create_rectangle(cx - s, cy - s, cx + s, cy + s, fill=ink, **kw)
            elif self.paused:  # nút "tiếp tục" = tam giác
                c.create_polygon(cx - s * 0.7, cy - s * 1.1, cx - s * 0.7, cy + s * 1.1, cx + s * 1.2, cy,
                                 fill=t["start"], **kw)
            else:  # nút "tạm dừng" = 2 vạch
                w = px(3)
                for dx in (-s * 0.55, s * 0.55):
                    c.create_rectangle(cx + dx - w / 2, cy - s, cx + dx + w / 2, cy + s, fill=ink, **kw)

    def set_warning(self, text):
        """Hiện/ẩn dải cảnh báo màu vàng ngay dưới thẻ (vd: sắp tự kết thúc vì không hoạt động)."""
        t, c, px = self.app.t, self.c, self.app.px
        c.delete("warn")
        base = self.BASE_H
        if text:
            self.H = base + px(48)
            round_rect(c, 1, base + px(4), self.W - 2, self.H - 2, px(14), fill=t["warn"], outline="", tags=("warn", "drag"))
            c.create_text(px(14), base + px(25), anchor="w", text=text, fill="#1f1300", width=self.W - px(28),
                          font=self.app.f_small, tags=("warn", "drag"))
            self.attributes("-topmost", True)
            self.lift()
        else:
            self.H = base
        if int(c.cget("height")) != self.H:
            c.configure(height=self.H)
            x, y = self._clamp(self.winfo_x(), self.winfo_y(), snap=False)
            self.geometry(f"{self.W}x{self.H}+{x}+{y}")

    def update_state(self, elapsed: int, paused: bool):
        t = self.app.t
        self.c.itemconfigure(self.timer, text=fmt_clock(elapsed), fill=t["text2"] if paused else t["text"])
        if paused != self.paused:
            self.paused = paused
            self.c.itemconfigure(self.dot, fill=t["warn"] if paused else t["start"])
            self._draw_buttons()

    # --- vị trí & kéo thả ---
    def _screen_bounds(self):
        """Vùng của tất cả màn hình (hỗ trợ nhiều màn hình): (left, top, right, bottom)."""
        try:
            import ctypes
            gsm = ctypes.windll.user32.GetSystemMetrics
            x, y, w, h = gsm(76), gsm(77), gsm(78), gsm(79)
            if w and h:
                return x, y, x + w, y + h
        except Exception:  # noqa: BLE001
            pass
        return 0, 0, self.winfo_screenwidth(), self.winfo_screenheight()

    def _clamp(self, x, y, snap=True):
        """Giữ thẻ luôn nằm trong màn hình; gần mép (< 24px) thì hít vào mép, chừa khoảng 12px."""
        left, top, right, bottom = self._screen_bounds()
        margin, zone = self.app.px(12), self.app.px(24)
        x = min(max(x, left), right - self.W)
        y = min(max(y, top), bottom - self.H)
        if snap:
            if x - left < zone:
                x = left + margin
            elif right - (x + self.W) < zone:
                x = right - self.W - margin
            if y - top < zone:
                y = top + margin
            elif bottom - (y + self.H) < zone + self.app.px(48):  # chừa chỗ cho taskbar
                y = bottom - self.H - self.app.px(56)
        return int(x), int(y)

    def _place(self):
        pos = self.app.cfg.get("mini_pos")
        if pos and len(pos) == 2:
            x, y = self._clamp(pos[0], pos[1], snap=False)
        else:  # mặc định: góc phải dưới, trên taskbar
            _, _, right, bottom = self._screen_bounds()
            x, y = right - self.W - self.app.px(24), bottom - self.H - self.app.px(72)
        self.geometry(f"{self.W}x{self.H}+{x}+{y}")

    def _drag_start(self, e):
        # Không dời theo từng sự kiện chuột: vòng lặp ~100 lần/giây đọc vị trí chuột, chỉ dời khi vị trí đổi.
        # (Không dùng vòng kéo native WM_NCLBUTTONDOWN: gọi từ tkinter làm Python crash vì GIL.)
        self._pos = (self.winfo_x(), self.winfo_y())
        self._off = (e.x_root - self._pos[0], e.y_root - self._pos[1])
        self._bounds = self._screen_bounds()
        self._dragging = True
        self.c.configure(cursor="fleur")
        self._drag_loop()

    def _drag_loop(self):
        if not getattr(self, "_dragging", False):
            return
        px_, py_ = self.winfo_pointerxy()
        left, top, right, bottom = self._bounds
        x = min(max(px_ - self._off[0], left), right - self.W)
        y = min(max(py_ - self._off[1], top), bottom - self.H)
        if (x, y) != self._pos:
            self._pos = (x, y)
            self.geometry(f"+{x}+{y}")
        self.after(10, self._drag_loop)

    def _drag_move(self, _e):
        pass  # vị trí được cập nhật trong _drag_loop

    def _drag_end(self, _e):
        if not getattr(self, "_dragging", False):
            return
        self._dragging = False
        self.c.configure(cursor="")
        x, y = self._clamp(*self._pos, snap=True)
        self._pos = (x, y)
        self.geometry(f"+{x}+{y}")
        self.app.cfg["mini_pos"] = [x, y]
        save_config(self.app.cfg)


class App(tk.Tk):
    def __init__(self):
        enable_dpi_awareness()
        set_app_id()
        super().__init__()
        apply_icon(self)
        self.dark = system_dark()
        self.t = DARK if self.dark else LIGHT
        self.s = max(1.0, self.winfo_fpixels("1i") / 96.0)  # hệ số DPI

        self.title("WorkSession")
        self.configure(bg=self.t["page"])
        self.geometry(f"{self.px(470)}x{self.px(860)}")
        self.minsize(self.px(420), self.px(700))
        self.after(10, lambda: set_dark_titlebar(self, self.dark))

        self.cfg = load_config()
        self.api = Api(self.cfg.get("server_url") or default_server_url(), self.cfg.get("token"))
        self.q: queue.Queue = queue.Queue()
        self.frame = None
        self.main_shown = False
        self.user = None
        self.active = None
        self.summary = {}
        self.target_hours = 16.0
        self.idle_limit_min = 15
        self.base_mono = time.monotonic()
        self.base_elapsed = 0
        self.busy = False
        self.hb_inflight = False
        self.paused = False
        self.mini = None

        self._init_fonts_and_style()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.protocol("WM_SAVE_YOURSELF", self._on_shutdown)  # Tk gọi khi Windows tắt máy/đăng xuất
        self.after(100, self._poll_queue)
        self.after(1000, self._tick)
        self.after(HEARTBEAT_SEC * 1000, self._heartbeat)
        self.after(IDLE_CHECK_SEC * 1000, self._check_idle)

        if self.api.token:
            self._show_message("Đang kết nối tới server…")
            self.bg(self.api.me, self._on_me, self._on_auto_login_fail)
        else:
            self.show_login()

    def px(self, v) -> int:
        return int(v * self.s)

    def _init_fonts_and_style(self):
        self.f_body = ("Segoe UI", 10)
        self.f_small = ("Segoe UI", 9)
        self.f_bold = ("Segoe UI Semibold", 10)
        self.f_title = ("Segoe UI Semibold", 15)
        self.f_brand = ("Segoe UI Semibold", 12)
        self.f_timer = ("Segoe UI Semibold", 40)
        self.f_stat = ("Segoe UI Semibold", 15)
        self.f_btn = ("Segoe UI Semibold", 11)
        t = self.t
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Treeview", background=t["surface"], fieldbackground=t["surface"], foreground=t["text"],
                     rowheight=self.px(30), borderwidth=0, font=self.f_small)
        st.map("Treeview", background=[("selected", t["sel"])], foreground=[("selected", t["text"])])
        st.configure("Treeview.Heading", background=t["surface"], foreground=t["text2"], borderwidth=0,
                     relief="flat", font=self.f_small, padding=(4, 6))
        st.map("Treeview.Heading", background=[("active", t["surface"])])
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("Vertical.TScrollbar", background=t["surface2"], troughcolor=t["surface"], bordercolor=t["surface"],
                     arrowcolor=t["text2"], lightcolor=t["surface2"], darkcolor=t["surface2"], gripcount=0)

    # --- widget helpers ---
    def lbl(self, master, text="", fg=None, font=None, bg=None, **kw):
        return tk.Label(master, text=text, fg=fg or self.t["text"], bg=bg or master["bg"],
                        font=font or self.f_body, **kw)

    def entry(self, master, show=""):
        t = self.t
        e = tk.Entry(master, show=show, relief="flat", bg=t["input"], fg=t["text"], insertbackground=t["text"],
                     font=self.f_body, highlightthickness=1, highlightbackground=t["border"],
                     highlightcolor=t["accent"], disabledbackground=t["input"])
        return e

    # --- luồng nền ---
    def bg(self, fn, on_ok=None, on_err=None, *args):
        def run():
            try:
                self.q.put((on_ok, fn(*args)))
            except Exception as e:  # noqa: BLE001
                self.q.put((on_err or self._on_error, e))

        threading.Thread(target=run, daemon=True).start()

    def _poll_queue(self):
        try:
            while True:
                cb, val = self.q.get_nowait()
                if cb:
                    cb(val)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _on_error(self, e):
        self.busy = False
        if self.main_shown:
            self.btn_toggle.set_enabled(True)
        if isinstance(e, ApiError) and e.status == 401:
            messagebox.showwarning(APP_NAME, str(e))
            self._force_login()
            return
        messagebox.showerror(APP_NAME, str(e))

    # --- khung ---
    def _clear(self):
        if self.frame is not None:
            self.frame.destroy()
        self.main_shown = False
        self._sync_mini()
        self.frame = tk.Frame(self, bg=self.t["page"])
        self.frame.pack(fill="both", expand=True, padx=self.px(18), pady=self.px(16))
        return self.frame

    def _show_message(self, text):
        f = self._clear()
        self.lbl(f, text, fg=self.t["text2"]).pack(expand=True)

    def _brand(self, master, big=False):
        row = tk.Frame(master, bg=master["bg"])
        size = self.px(34 if big else 28)
        c = tk.Canvas(row, width=size, height=size, bg=master["bg"], highlightthickness=0)
        round_rect(c, 0, 0, size, size, self.px(8), fill=self.t["accent"], outline=self.t["accent"])
        m, r = size / 2, size * 0.3
        c.create_oval(m - r, m - r, m + r, m + r, outline="#ffffff", width=max(2, self.px(2)))
        c.create_line(m, m - r * 0.6, m, m, m + r * 0.5, m + r * 0.35, fill="#ffffff", width=max(2, self.px(2)),
                      capstyle="round", joinstyle="round")
        c.pack(side="left")
        self.lbl(row, "WorkSession", font=("Segoe UI Semibold", 16 if big else 12)).pack(side="left", padx=(self.px(8), 0))
        return row

    def show_login(self):
        f = self._clear()
        wrap = tk.Frame(f, bg=self.t["page"])
        wrap.place(relx=0.5, rely=0.45, anchor="center", relwidth=1.0)
        self._brand(wrap, big=True).pack(pady=(0, self.px(6)))
        self.lbl(wrap, "Chấm công theo phiên làm việc", fg=self.t["text2"], bg=self.t["page"]).pack(pady=(0, self.px(18)))

        card = Card(wrap, self.t, self.s, pad=22)
        card.pack(fill="x")
        box = card.inner
        self.lbl(box, "Đăng nhập", font=self.f_title).pack(anchor="w")
        self.lbl(box, "Dùng tài khoản được admin cấp", fg=self.t["text2"], font=self.f_small).pack(anchor="w", pady=(0, self.px(10)))

        self.e_server = self._field(box, "Địa chỉ server", self.cfg.get("server_url") or default_server_url())
        self.e_user = self._field(box, "Tài khoản", self.cfg.get("username", ""))
        self.e_pass = self._field(box, "Mật khẩu", "", show="•")

        self.btn_login = RoundButton(box, "Đăng nhập", self._do_login, self.t["accent"], self.t["accent_hover"],
                                     parent_bg=self.t["surface"], height=self.px(42), radius=self.px(10), font=self.f_btn)
        self.btn_login.pack(fill="x", pady=(self.px(16), 0))
        for e in (self.e_server, self.e_user, self.e_pass):
            e.bind("<Return>", lambda _e: self._do_login())
        (self.e_pass if self.e_user.get() else self.e_user).focus_set()

    def _field(self, master, label, value, show=""):
        self.lbl(master, label, fg=self.t["text2"], font=self.f_small).pack(anchor="w", pady=(self.px(8), self.px(3)))
        e = self.entry(master, show=show)
        e.insert(0, value)
        e.pack(fill="x", ipady=self.px(6))
        return e

    def _do_login(self):
        url = self.e_server.get().strip().rstrip("/")
        username = self.e_user.get().strip()
        password = self.e_pass.get()
        if not url or not username or not password:
            messagebox.showwarning(APP_NAME, "Vui lòng nhập đủ địa chỉ server, tài khoản và mật khẩu.")
            return
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        self.api = Api(url)
        self.btn_login.set_enabled(False)

        def work():
            self.api.login(username, password)
            return self.api.me()

        def ok(data):
            self.cfg.update(server_url=url, username=username, token=self.api.token)
            save_config(self.cfg)
            self._on_me(data)

        def err(e):
            self.btn_login.set_enabled(True)
            messagebox.showerror(APP_NAME, str(e))

        self.bg(work, ok, err)

    def _on_auto_login_fail(self, e):
        if isinstance(e, ApiError) and e.status == 401:
            self.cfg.pop("token", None)
            save_config(self.cfg)
        self.show_login()
        if not (isinstance(e, ApiError) and e.status == 401):
            messagebox.showerror(APP_NAME, str(e))

    def _force_login(self):
        self.active = None
        self.cfg.pop("token", None)
        save_config(self.cfg)
        self.api.token = None
        self.show_login()

    def _on_me(self, data):
        self.user = data["user"]
        self.target_hours = float(data.get("target_hours") or 16)
        self.idle_limit_min = int(data.get("idle_timeout_min") or 15)
        if not self.main_shown:
            self.show_main()
        self.lbl_hello.configure(text=self.user["full_name"])
        self._apply_state(data.get("active"), data.get("summary") or {})
        self._load_history()

    # --- màn hình chính ---
    def show_main(self):
        t, px = self.t, self.px
        f = self._clear()
        self.main_shown = True

        # header
        top = tk.Frame(f, bg=t["page"])
        top.pack(fill="x", pady=(0, px(12)))
        self._brand(top).pack(side="left")
        out = self.lbl(top, "Đăng xuất", fg=t["text2"], font=self.f_small, cursor="hand2", bg=t["page"])
        out.pack(side="right")
        out.bind("<Button-1>", lambda e: self._logout())
        self.lbl_hello = self.lbl(top, "", font=self.f_bold, bg=t["page"])
        self.lbl_hello.pack(side="right", padx=(0, px(12)))

        # thẻ phiên
        c1 = Card(f, t, self.s, pad=18)
        c1.pack(fill="x")
        box = c1.inner
        self.lbl_status = tk.Label(box, text="", font=self.f_bold, padx=px(10), pady=px(2))
        self.lbl_status.pack()
        self.lbl_timer = self.lbl(box, "00:00:00", font=self.f_timer)
        self.lbl_timer.pack(pady=(px(2), 0))
        self.lbl_since = self.lbl(box, "", fg=t["text2"], font=self.f_small)
        self.lbl_since.pack()

        self.lbl_note = self.lbl(box, "Công việc", fg=t["text2"], font=self.f_small)
        self.lbl_note.pack(anchor="w", pady=(px(14), px(3)))
        self.ent_note = self.entry(box)
        self.ent_note.pack(fill="x", ipady=px(6))
        self.ent_note.bind("<Return>", lambda _e: self._toggle())

        btn_row = tk.Frame(box, bg=t["surface"])
        btn_row.pack(fill="x", pady=(px(12), 0))
        btn_row.columnconfigure(1, weight=1)
        self.btn_pause = RoundButton(btn_row, "❚❚  Tạm dừng", self.pause_toggle, t["surface2"], t["border"],
                                     fg=t["text"], parent_bg=t["surface"], height=px(48), radius=px(12), font=self.f_btn)
        self.btn_pause.configure(width=px(150))
        self.btn_toggle = RoundButton(btn_row, "", self._toggle, t["start"], t["start_hover"], parent_bg=t["surface"],
                                      height=px(48), radius=px(12), font=self.f_btn)
        self.btn_toggle.grid(row=0, column=1, sticky="ew")
        self.lbl_idle = self.lbl(box, "", fg=t["text2"], font=self.f_small)  # chỉ hiện khi đang làm việc

        # thẻ tiến độ tuần
        c2 = Card(f, t, self.s, pad=16)
        c2.pack(fill="x", pady=(px(10), 0))
        b2 = c2.inner
        row = tk.Frame(b2, bg=t["surface"])
        row.pack(fill="x")
        self.lbl(row, "Tiến độ tuần này", font=self.f_bold).pack(side="left")
        self.lbl_pct = self.lbl(row, "0%", fg=t["text2"], font=self.f_bold)
        self.lbl_pct.pack(side="right")
        self.lbl_week = self.lbl(b2, "", font=self.f_stat)
        self.lbl_week.pack(anchor="w", pady=(px(4), px(6)))
        self.bar = ProgressBar(b2, t, self.s)
        self.bar.pack(fill="x")
        self.lbl_remain = self.lbl(b2, "", fg=t["text2"], font=self.f_small)
        self.lbl_remain.pack(anchor="w", pady=(px(6), 0))

        stats = tk.Frame(b2, bg=t["surface"])
        stats.pack(fill="x", pady=(px(12), 0))
        self.stat_labels = {}
        for i, (key, title) in enumerate([("today", "Hôm nay"), ("month", "Tháng này")]):
            cell = tk.Frame(stats, bg=t["surface2"], padx=px(12), pady=px(8))
            cell.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(5), px(5) if i == 0 else 0))
            stats.columnconfigure(i, weight=1)
            self.lbl(cell, title, fg=t["text2"], font=self.f_small).pack(anchor="w")
            lbl = self.lbl(cell, "0m", font=self.f_stat)
            lbl.pack(anchor="w")
            self.stat_labels[key] = lbl

        # thẻ lịch sử
        c3 = Card(f, t, self.s, pad=14)
        c3.pack(fill="both", expand=True, pady=(px(10), 0))
        b3 = c3.inner
        self.lbl(b3, "Lịch sử 14 ngày", font=self.f_bold).pack(anchor="w", pady=(0, px(4)))
        tree_box = tk.Frame(b3, bg=t["surface"])
        tree_box.pack(fill="both", expand=True)
        cols = ("day", "time", "dur", "note")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", height=5)
        for col, title, w, anchor, stretch in [
            ("day", "Ngày", 58, "w", False), ("time", "Thời gian", 100, "w", False),
            ("dur", "Thời lượng", 74, "e", False), ("note", "Ghi chú", 150, "w", True),
        ]:
            self.tree.heading(col, text=title, anchor=anchor)
            self.tree.column(col, width=px(w), anchor=anchor, stretch=stretch)
        self.tree.tag_configure("odd", background=t["surface2"])
        self.tree.tag_configure("auto", foreground=t["warn"])
        self.tree.pack(side="left", fill="both", expand=True)  # cuộn bằng con lăn chuột

        # footer
        foot = tk.Frame(f, bg=t["page"])
        foot.pack(fill="x", pady=(px(8), 0))
        self.conn_dot = tk.Canvas(foot, width=px(8), height=px(8), bg=t["page"], highlightthickness=0)
        self.conn_dot.pack(side="left")
        self.lbl_conn = self.lbl(foot, "", fg=t["text2"], font=self.f_small, bg=t["page"])
        self.lbl_conn.pack(side="left", padx=(px(6), 0))

    def _set_idle_text(self, text: str, warn: bool = False):
        if not self.main_shown:
            return
        if text:
            self.lbl_idle.configure(text=text, fg=self.t["warn"] if warn else self.t["text2"])
            if not self.lbl_idle.winfo_ismapped():
                self.lbl_idle.pack(pady=(self.px(8), 0))
        else:
            self.lbl_idle.pack_forget()

    def _set_conn(self, ok: bool, text: str):
        if not self.main_shown:
            return
        self.conn_dot.delete("all")
        color = self.t["start"] if ok else self.t["warn"]
        self.conn_dot.create_oval(0, 0, self.px(8), self.px(8), fill=color, outline=color)
        self.lbl_conn.configure(text=text)

    # --- trạng thái ---
    def _apply_state(self, active, summary):
        t = self.t
        self.busy = False
        changed = (self.active is None) != (active is None) or (
            self.active and active and self.active.get("id") != active.get("id"))
        self.active = active
        self.summary = summary
        self.base_mono = time.monotonic()
        self.base_elapsed = active["duration_seconds"] if active else 0
        self.paused = bool(active and active.get("paused"))
        if not self.main_shown:
            return
        self.btn_toggle.set_enabled(True)
        self.btn_pause.set_enabled(True)
        if changed:
            self.ent_note.delete(0, "end")
        if active:
            st = parse_dt(active["started_at"])
            if self.paused:
                self.lbl_status.configure(text="●  Tạm dừng", fg=t["warn"], bg=t["idle_bg"])
            else:
                self.lbl_status.configure(text="●  Đang làm việc", fg=t["good_ink"], bg=t["good_bg"])
            note = f"  ·  {active['note_start']}" if active.get("note_start") else ""
            paused_txt = f"  ·  đã dừng {fmt_dur(active.get('paused_seconds'))}" if active.get("paused_seconds") else ""
            self.lbl_since.configure(text=f"Bắt đầu {st:%H:%M}, {WEEKDAYS[st.weekday()]} {st:%d/%m}{note}{paused_txt}")
            self.lbl_note.configure(text="Kết quả đạt được (không bắt buộc)")
            self.btn_toggle.configure_button("■   Kết thúc", t["stop"], t["stop_hover"])
            if self.paused:
                self.btn_pause.configure_button("►  Tiếp tục", t["start"], t["start_hover"], fg="#ffffff")
                self._set_idle_text("Đang tạm dừng: thời gian này không tính vào giờ làm")
            else:
                self.btn_pause.configure_button("❚❚  Tạm dừng", t["surface2"], t["border"], fg=t["text"])
                self._set_idle_text(f"Tự kết thúc nếu không thao tác trên máy quá {self.idle_limit_min} phút")
            if not self.btn_pause.winfo_ismapped():
                self.btn_pause.grid(row=0, column=0, sticky="w", padx=(0, self.px(10)))
        else:
            self.btn_pause.grid_remove()
            self.lbl_status.configure(text="Chưa bắt đầu", fg=t["text2"], bg=t["idle_bg"])
            self.lbl_since.configure(text="Nhập công việc định làm rồi bấm Bắt đầu")
            self.lbl_note.configure(text="Công việc định làm (không bắt buộc)")
            self.btn_toggle.configure_button("►   Bắt đầu làm việc", t["start"], t["start_hover"])
            self._set_idle_text("")
        self._set_conn(True, "Đã kết nối  ·  " + self.api.base.replace("https://", ""))
        self._sync_mini()
        self._render_clock()

    def _render_clock(self):
        t = self.t
        delta = int(time.monotonic() - self.base_mono) if (self.active and not self.paused) else 0
        self.lbl_timer.configure(text=fmt_clock(self.base_elapsed + delta),
                                 fg=t["text"] if (self.active and not self.paused) else t["text2"])
        if self.mini is not None:
            self.mini.update_state(self.base_elapsed + delta, self.paused)
        for key, lbl in self.stat_labels.items():
            lbl.configure(text=fmt_dur(self.summary.get(key, 0) + delta))
        week = self.summary.get("week", 0) + delta
        target = self.target_hours * 3600
        pct = int(week * 100 / target) if target else 0
        tgt = f"{self.target_hours:g}h"
        self.lbl_week.configure(text=f"{fmt_dur(week)}  /  {tgt}")
        self.lbl_pct.configure(text=f"{pct}%", fg=t["good_ink"] if pct >= 100 else t["text2"])
        done = week >= target
        self.bar.set(week / target if target else 0, t["start"] if done else t["accent"])
        self.lbl_remain.configure(
            text="🏆 Đã đạt mục tiêu tuần!" if done else f"Còn {fmt_dur(target - week)} để đạt mục tiêu tuần",
            fg=t["good_ink"] if done else t["text2"])

    def _tick(self):
        if self.main_shown:
            self._render_clock()
        self.after(1000, self._tick)

    def _load_history(self):
        def ok(data):
            if not self.main_shown:
                return
            self.tree.delete(*self.tree.get_children())
            for i, s in enumerate(data["sessions"]):
                st = parse_dt(s["started_at"])
                if s["active"]:
                    span = f"{st:%H:%M} → …"
                else:
                    span = f"{st:%H:%M} → {parse_dt(s['ended_at']):%H:%M}"
                note = " → ".join(n for n in (s.get("note_start"), s.get("note_end")) if n)
                reason = REASON_TEXT.get(s.get("end_reason"))
                if reason:
                    note = f"⚠ {reason}" + (f" · {note}" if note else "")
                tags = ["odd"] if i % 2 else []
                if reason:
                    tags.append("auto")
                self.tree.insert("", "end", values=(f"{st:%d/%m}", span, fmt_dur(s["duration_seconds"]), note), tags=tags)

        self.bg(self.api.sessions, ok, lambda e: None)

    # --- hành động ---
    def _toggle(self):
        if self.busy:
            return
        note = self.ent_note.get().strip() or None
        if self.active:
            if not messagebox.askyesno(APP_NAME, "Kết thúc phiên làm việc hiện tại?"):
                return
            fn = self.api.stop
        else:
            fn = self.api.start
        self.busy = True
        self.btn_toggle.set_enabled(False)

        def ok(data):
            sess = data["session"]
            self._apply_state(sess if sess["active"] else None, data["summary"])
            self.bg(self.api.me, self._on_me)  # làm mới tên, tổng giờ, lịch sử
            if sess["active"]:
                self.iconify()  # bắt đầu phiên -> thu nhỏ app, chỉ để lại thẻ nổi đếm giờ
            else:
                self.show_window()
                messagebox.showinfo(APP_NAME, f"Đã kết thúc phiên.\nThời lượng: {fmt_dur(sess['duration_seconds'])}")

        def err(e):
            if isinstance(e, ApiError) and e.status == 409:
                messagebox.showwarning(APP_NAME, str(e))
                self.bg(self.api.me, self._on_me)
            else:
                self._on_error(e)

        self.bg(fn, ok, err, note)

    # --- thẻ nổi + tạm dừng ---
    def _sync_mini(self):
        """Hiện thẻ nổi khi đang có phiên, ẩn khi không."""
        want = bool(self.main_shown and self.active)
        if want and self.mini is None:
            self.mini = MiniTimer(self)
        elif not want and self.mini is not None:
            self.mini.destroy()
            self.mini = None

    def show_window(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def pause_toggle(self):
        if self.busy or not self.active:
            return
        self.busy = True
        self.btn_pause.set_enabled(False)
        fn = self.api.resume if self.paused else self.api.pause

        def ok(data):
            sess = data["session"]
            self._apply_state(sess if sess["active"] else None, data["summary"])

        def err(e):
            if isinstance(e, ApiError) and e.status == 409:
                self.busy = False
                self.bg(self.api.me, self._on_me)  # đồng bộ lại trạng thái với server
            else:
                self._on_error(e)

        self.bg(fn, ok, err)

    def stop_from_mini(self):
        if self.busy or not self.active:
            return
        if messagebox.askyesno(APP_NAME, "Kết thúc phiên làm việc hiện tại?", parent=self.mini):
            self._stop_now()

    def _stop_now(self):
        """Kết thúc phiên không hỏi lại (đã xác nhận ở nơi gọi)."""
        self.busy = True
        self.btn_toggle.set_enabled(False)

        def ok(data):
            sess = data["session"]
            self._apply_state(None, data["summary"])
            self.bg(self.api.me, self._on_me)
            self.show_window()
            messagebox.showinfo(APP_NAME, f"Đã kết thúc phiên.\nThời lượng: {fmt_dur(sess['duration_seconds'])}")

        def err(e):
            if isinstance(e, ApiError) and e.status == 409:
                self.busy = False
                self.bg(self.api.me, self._on_me)
            else:
                self._on_error(e)

        self.bg(self.api.stop, ok, err, self.ent_note.get().strip() or None)

    def _check_idle(self):
        """Không thao tác quá lâu (bỏ đi, khóa máy, tắt màn hình, máy ngủ) -> tự kết thúc phiên tại lần thao tác cuối.
        2 phút trước khi tự kết thúc: hiện cảnh báo + đếm ngược trên thẻ nổi, chỉ cần động chuột/phím là hủy."""
        delay = IDLE_CHECK_SEC
        now = time.time()
        gap = now - getattr(self, "_last_idle_check", now)  # máy ngủ/hibernate -> khoảng trống lớn
        self._last_idle_check = now
        warning = None
        try:
            if self.main_shown and self.active and not self.busy and not self.paused:
                idle = idle_seconds()
                if gap > IDLE_CHECK_SEC * 4:
                    idle = max(idle, gap)
                limit = self.idle_limit_min * 60
                if idle >= limit:
                    self._auto_stop_idle(idle)
                elif idle >= limit - WARN_BEFORE_SEC:
                    left = int(limit - idle)
                    warning = (f"⚠ Không hoạt động {int(idle // 60)} phút\n"
                               f"Tự kết thúc sau {left // 60}:{left % 60:02d}")
                    self._set_idle_text(f"⚠ Không thấy thao tác, phiên sẽ tự kết thúc sau {left // 60}:{left % 60:02d}",
                                        warn=True)
                    delay = 1
                else:
                    self._set_idle_text(f"Tự kết thúc nếu không thao tác trên máy quá {self.idle_limit_min} phút")
        finally:
            if self.mini is not None and warning != getattr(self, "_mini_warning", None):
                self._mini_warning = warning
                self.mini.set_warning(warning)
            elif self.mini is None:
                self._mini_warning = None
            self.after(delay * 1000, self._check_idle)

    def _on_shutdown(self):
        """Windows sắp tắt máy/đăng xuất (WM_QUERYENDSESSION) -> kết thúc phiên ngay, chạy đồng bộ."""
        if not self.active:
            return
        try:
            idle = idle_seconds()
            note = self.ent_note.get().strip() if self.main_shown else ""
            self.api.stop(note or "Tự kết thúc do tắt máy / đăng xuất Windows", idle if idle >= 60 else None)
            self.active = None
        except Exception:  # noqa: BLE001 - nếu không gửi được, server sẽ tự đóng theo heartbeat
            pass

    def _auto_stop_idle(self, idle):
        self.busy = True
        self.btn_toggle.set_enabled(False)
        last = datetime.now().timestamp() - idle
        last_txt = datetime.fromtimestamp(last).strftime("%H:%M")

        def ok(data):
            sess = data["session"]
            self._apply_state(None, data["summary"])
            self.bg(self.api.me, self._on_me)
            self.deiconify()
            self.lift()
            messagebox.showwarning(
                APP_NAME,
                f"Phiên làm việc đã tự kết thúc vì không có thao tác trên máy quá {self.idle_limit_min} phút.\n\n"
                f"Giờ làm được tính đến lần thao tác cuối lúc {last_txt}  ({fmt_dur(sess['duration_seconds'])}).\n"
                f"Bấm Bắt đầu để mở phiên mới khi bạn quay lại.",
            )

        def err(e):
            self.busy = False
            self.btn_toggle.set_enabled(True)
            if isinstance(e, ApiError) and e.status == 409:
                self.bg(self.api.me, self._on_me)  # server đã đóng phiên trước đó
            # lỗi mạng: thử lại ở lần kiểm tra sau

        self.bg(self.api.stop, ok, err, None, idle)

    def _heartbeat(self):
        if self.main_shown and self.active and not self.hb_inflight:
            self.hb_inflight = True

            def ok(data):
                self.hb_inflight = False
                if not self.main_shown:
                    return
                if data.get("active"):
                    self._set_conn(True, "Đã kết nối  ·  " + self.api.base.replace("https://", ""))
                else:
                    messagebox.showwarning(
                        APP_NAME,
                        "Phiên làm việc đã được server tự động đóng (mất kết nối quá lâu hoặc quá thời lượng tối đa).\n"
                        "Bấm Bắt đầu để mở phiên mới.",
                    )
                    self.bg(self.api.me, self._on_me)

            def err(e):
                self.hb_inflight = False
                if isinstance(e, ApiError) and e.status == 401:
                    self._on_error(e)
                else:
                    self._set_conn(False, "Mất kết nối tới server, đang thử lại…")

            self.bg(self.api.heartbeat, ok, err)
        self.after(HEARTBEAT_SEC * 1000, self._heartbeat)

    def _logout(self):
        if self.active:
            messagebox.showwarning(APP_NAME, "Bạn đang trong phiên làm việc. Hãy kết thúc phiên trước khi đăng xuất.")
            return
        api = self.api
        self.bg(api.logout, None, lambda e: None)
        self._force_login()

    def on_close(self):
        if self.active:
            ans = messagebox.askyesnocancel(
                APP_NAME,
                "Bạn đang trong phiên làm việc.\n\n"
                "Có: kết thúc phiên rồi thoát\n"
                "Không: thoát mà không kết thúc (server sẽ tự đóng phiên sau vài phút)\n"
                "Hủy: quay lại",
            )
            if ans is None:
                return
            if ans:
                try:
                    self.api.stop(self.ent_note.get().strip() or None)
                except ApiError as e:
                    if e.status != 409 and not messagebox.askyesno(APP_NAME, f"{e}\n\nVẫn thoát?"):
                        return
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
