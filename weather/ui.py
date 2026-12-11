"""The window: compact list, details panel, weekly view, settings and place search.

Layout (left to right):

    [rail][ list of places ][ side panel: details | settings | search ]
    [rail][ weekly view ............................................. ]

The rail holds the pin and the "Weekly" and "Settings" tabs. The window
widens and narrows with a short animation when a panel opens or closes.
All weather data comes through `providers`, never directly from a web API.
"""
from __future__ import annotations

import ctypes
import os
import queue
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import traceback
import webbrowser
from ctypes import wintypes
from datetime import datetime

from . import formatting as fmt
from . import icons
from . import models as M
from .models import Place
from .providers import ProviderError, get_provider
from .storage import MAX_LOCATIONS, Store

APP_TITLE = "Weather"
REFRESH_MS = 20 * 60 * 1000      # regular refresh
RETRY_MS = 3 * 60 * 1000         # sooner retry after a failed refresh
TICK_MS = 30 * 1000              # redraw local clocks

# ---- palette: calm, dark, one accent ------------------------------------------
BG = "#0E141B"
RAIL_BG = "#0A0F14"
CARD = "#16202A"
CARD_HOVER = "#1C2733"
CARD_SEL = "#1D2B3A"
LINE = "#232F3C"
SEL_LINE = "#4E7FC6"
THUMB = "#2E3B4A"
TEXT = "#F1F4F8"
TEXT2 = "#A4B0BD"
TEXT3 = "#6F7C8A"
ACCENT = "#7AB2FF"
WARN = "#E8B562"
TIP_BG = "#232D39"

# ---- layout in logical pixels (scaled by px()) ---------------------------------
RAIL_W = 44
LIST_W = 330
SIDE_W = 300
WEEK_W = 790
WIN_H = 392
HEADER_H = 66
FOOTER_H = 36
CARD_H = 86
GAP = 10
PAD = 14

S = 1.0  # display scale, set once the window exists


def px(v: float) -> int:
    return int(round(v * S))


def F(size: int, weight: str = "") -> tuple:
    """Font tuple. weight: '', 'Semibold', 'Semilight' or 'Light'."""
    return (f"Segoe UI {weight}".strip(), size)


_fonts: dict = {}


def _font(f):
    if f not in _fonts:
        _fonts[f] = tkfont.Font(family=f[0], size=f[1])
    return _fonts[f]


def ellipsize(f, text: str, max_w: int) -> str:
    fo = _font(f)
    if fo.measure(text) <= max_w:
        return text
    while text and fo.measure(text + "…") > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def log_error(data_dir: str, what: str) -> None:
    try:
        with open(os.path.join(data_dir, "error_log.txt"), "a", encoding="utf8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {what}\n{traceback.format_exc()}\n")
    except OSError:
        pass


# ============================================================ Windows helpers
def enable_dpi_awareness() -> None:
    """Draw at real resolution instead of letting Windows blur-stretch the window."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def _hwnd(win) -> int:
    return ctypes.windll.user32.GetParent(win.winfo_id())


def _colorref(hex_color: str) -> ctypes.c_int:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return ctypes.c_int(r | (g << 8) | (b << 16))


def style_window(win) -> None:
    """Close button only (no minimize/maximize) and a dark title bar."""
    try:
        u = ctypes.windll.user32
        hwnd = _hwnd(win)
        GWL_STYLE = -16
        style = u.GetWindowLongW(hwnd, GWL_STYLE)
        style &= ~0x00020000  # WS_MINIMIZEBOX
        style &= ~0x00010000  # WS_MAXIMIZEBOX
        u.SetWindowLongW(hwnd, GWL_STYLE, style)
        u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)  # dark mode
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(_colorref(BG)), 4)     # caption
        dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(_colorref(TEXT2)), 4)  # caption text
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(_colorref(LINE)), 4)   # border
    except Exception:  # noqa: BLE001  (older Windows: keep the default frame)
        pass


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def work_area(win) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the usable area of the window's monitor."""
    try:
        u = ctypes.windll.user32
        mon = u.MonitorFromWindow(_hwnd(win), 2)
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if u.GetMonitorInfoW(mon, ctypes.byref(mi)):
            r = mi.rcWork
            return r.left, r.top, r.right, r.bottom
    except Exception:  # noqa: BLE001
        pass
    return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight()


def point_on_screen(x: int, y: int) -> bool:
    try:
        u = ctypes.windll.user32
        return u.MonitorFromPoint(wintypes.POINT(x + 40, y + 20), 0) != 0
    except Exception:  # noqa: BLE001
        return True


# ============================================================== small helpers
class Tooltip:
    def __init__(self, root):
        self.root, self.win, self.job = root, None, None

    def schedule(self, text, x, y):
        self.hide()
        self.job = self.root.after(550, lambda: self._show(text, x, y))

    def _show(self, text, x, y):
        self.job = None
        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        tk.Label(self.win, text=text, bg=TIP_BG, fg=TEXT, font=F(9),
                 padx=px(8), pady=px(4)).pack()
        self.win.geometry(f"+{x}+{y}")

    def hide(self):
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        if self.win:
            self.win.destroy()
            self.win = None


class CanvasKit(tk.Canvas):
    """A canvas with small helpers for clickable glyphs and text links."""

    def __init__(self, master, app, **kw):
        kw.setdefault("bg", BG)
        super().__init__(master, highlightthickness=0, bd=0, **kw)
        self.app = app

    def _clickable(self, tag, cb, on_enter=None, on_leave=None, tip=None):
        def enter(e):
            self.configure(cursor="hand2")
            if on_enter:
                on_enter()
            if tip:
                self.app.tooltip.schedule(tip() if callable(tip) else tip,
                                          e.x_root + px(12), e.y_root + px(16))

        def leave(_e):
            self.configure(cursor="")
            if on_leave:
                on_leave()
            self.app.tooltip.hide()

        self._tag_bind_once(tag, "<Enter>", enter)
        self._tag_bind_once(tag, "<Leave>", leave)
        self._tag_bind_once(tag, "<Button-1>", lambda e: (self.app.tooltip.hide(), cb()))

    def _tag_bind_once(self, tag, seq, fn):
        """Bind each tag/event pair only once and swap the handler behind it.

        The views redraw every 30 seconds. Calling tag_bind on every redraw would
        register a new callback each time and slowly use up memory."""
        handlers = self.__dict__.setdefault("_handlers", {})
        key = (tag, seq)
        first = key not in handlers
        handlers[key] = fn
        if first:
            self.tag_bind(tag, seq, lambda e, k=key: handlers[k](e))

    def glyph_button(self, x, y, name, size, cb, color=TEXT3, hover=TEXT, tag=None,
                     filled=False, tip=None):
        tag = tag or f"g{id(cb)}{x}{y}"
        normal = icons.glyph(name, px(size), color, filled)
        hot = icons.glyph(name, px(size), hover, filled)
        # invisible hit area so the button is easy to click
        r = px(size * 0.85)
        self.create_rectangle(x - r, y - r, x + r, y + r, outline="", fill="", tags=(tag,))
        item = self.create_image(x, y, image=normal, tags=(tag,))
        self._clickable(tag, cb, lambda: self.itemconfigure(item, image=hot),
                        lambda: self.itemconfigure(item, image=normal), tip)
        return item

    def text_button(self, x, y, text, font, cb, color=ACCENT, hover=TEXT, anchor="w", tag=None):
        tag = tag or f"t{id(cb)}{x}{y}"
        item = self.create_text(x, y, text=text, font=font, fill=color, anchor=anchor, tags=(tag,))
        self._clickable(tag, cb, lambda: self.itemconfigure(item, fill=hover),
                        lambda: self.itemconfigure(item, fill=color))
        return item


class ScrollCanvas(CanvasKit):
    """Canvas that scrolls with the mouse wheel and shows a slim thumb when needed."""

    def __init__(self, master, app, view_h, **kw):
        super().__init__(master, app, yscrollincrement=px(24), **kw)
        self.view_h = view_h
        self.content_h = 0
        self.bind("<Enter>", lambda e: setattr(app, "wheel_target", self))
        self.bind("<Leave>", lambda e: setattr(app, "wheel_target", None))

    def set_content_height(self, h, width):
        self.content_h = h
        self.configure(scrollregion=(0, 0, width, max(h, self.view_h)))
        if h <= self.view_h:
            self.yview_moveto(0)
        self.draw_thumb()

    def _wheel(self, e):
        if self.content_h > self.view_h:
            steps = -int(e.delta / 120) or (-1 if e.delta > 0 else 1)
            self.yview_scroll(steps * 2, "units")
            self.draw_thumb()
            self.event_generate("<<Scrolled>>")

    def draw_thumb(self):
        self.delete("thumb")
        if self.content_h <= self.view_h:
            return
        top, bot = self.yview()
        y0 = self.canvasy(0)
        x = int(self["width"]) - px(5)
        self.create_line(x, y0 + top * self.view_h + px(6), x, y0 + bot * self.view_h - px(6),
                         fill=THUMB, width=px(4), capstyle="round", tags="thumb")


class Footer(CanvasKit):
    """'Updated 10:42 AM' on the left, provider credit on the right."""

    def __init__(self, master, app, width, short=False):
        super().__init__(master, app, width=px(width), height=px(FOOTER_H))
        self.w = width
        self.short = short

    def render(self):
        self.delete("all")
        w = px(self.w)
        prov = self.app.provider
        credit = prov.attribution_short if self.short else prov.attribution
        link = self.text_button(w - px(PAD), px(FOOTER_H / 2), credit, F(8),
                                lambda: webbrowser.open(prov.attribution_url),
                                color=TEXT3, hover=TEXT2, anchor="e", tag="attr")
        x0, _, _, _ = self.bbox(link)
        text, color = self.app.status()
        if text:
            avail = x0 - px(PAD) - px(12)
            dot = 0
            if color == WARN:
                r = px(3)
                cy = px(FOOTER_H / 2)
                self.create_oval(px(PAD), cy - r, px(PAD) + 2 * r, cy + r, fill=WARN, outline="")
                dot = px(10)
            self.create_text(px(PAD) + dot, px(FOOTER_H / 2), anchor="w", fill=color, font=F(8),
                             text=ellipsize(F(8), text, avail - dot))
        self.create_line(px(PAD), 0, w - px(PAD), 0, fill=LINE)


# ======================================================================== rail
class Rail(CanvasKit):
    def __init__(self, app):
        super().__init__(app, app, width=px(RAIL_W), height=px(WIN_H), bg=RAIL_BG)

    def render(self):
        self.delete("all")
        a = self.app
        w, cx = px(RAIL_W), px(RAIL_W / 2)
        self.create_line(w - 1, 0, w - 1, px(WIN_H), fill=LINE)
        pinned = a.settings.pinned
        self.glyph_button(cx, px(28), "pin", 20, a.toggle_pin,
                          color=ACCENT if pinned else TEXT3, hover=ACCENT if pinned else TEXT,
                          filled=pinned, tag="pin",
                          tip=lambda: "Stop keeping on top" if a.settings.pinned else "Keep on top")
        self.create_line(px(12), px(54), w - px(12), px(54), fill=LINE)
        self._tab("weekly", "Weekly", "calendar", px(66), a.mode == "weekly", a.toggle_weekly)
        self._tab("settings", "Settings", "gear", px(66 + 124), a.mode == "compact"
                  and a.side in ("settings", "search"), a.toggle_settings)

    def _tab(self, tag, label, glyph, y0, active, cb):
        w, cx = px(RAIL_W), px(RAIL_W / 2)
        h = px(116)
        bg_active = icons.rounded(w - px(10), h, px(10), CARD_SEL)
        bg_hover = icons.rounded(w - px(10), h, px(10), CARD)
        bg = self.create_image(px(5), y0, anchor="nw", image=bg_active if active else "",
                               tags=(tag,))
        # full-size hit area so the whole tab is clickable
        self.create_rectangle(px(5), y0, w - px(5), y0 + h, outline="", fill="", tags=(tag,))
        if active:
            self.create_line(px(2), y0 + px(18), px(2), y0 + h - px(18), fill=ACCENT,
                             width=px(3), capstyle="round")
        color = TEXT if active else TEXT2
        g = self.create_image(cx, y0 + px(22), image=icons.glyph(glyph, px(17), color), tags=(tag,))
        t = self.create_text(cx, y0 + px(72), text=label, angle=90, font=F(9, "Semibold"),
                             fill=color, tags=(tag,))
        if not active:
            def on():
                self.itemconfigure(bg, image=bg_hover)
                self.itemconfigure(t, fill=TEXT)
                self.itemconfigure(g, image=icons.glyph(glyph, px(17), TEXT))

            def off():
                self.itemconfigure(bg, image="")
                self.itemconfigure(t, fill=TEXT2)
                self.itemconfigure(g, image=icons.glyph(glyph, px(17), TEXT2))
            self._clickable(tag, cb, on, off)
        else:
            self._clickable(tag, cb)


# =================================================================== list view
class ListView(tk.Frame):
    def __init__(self, app):
        super().__init__(app, bg=BG)
        self.app = app
        self.view_h = px(WIN_H - HEADER_H - FOOTER_H)
        self.header = CanvasKit(self, app, width=px(LIST_W), height=px(HEADER_H))
        self.canvas = ScrollCanvas(self, app, self.view_h, width=px(LIST_W), height=self.view_h)
        self.footer = Footer(self, app, LIST_W, short=True)
        self.header.pack(fill="x")
        self.canvas.pack(fill="both", expand=True)
        self.footer.pack(fill="x")
        self.hover = None
        self.canvas.bind("<Motion>", self._motion)
        self.canvas.bind("<Leave>", lambda e: (self._set_hover(None),
                                               setattr(app, "wheel_target", None)), add="+")
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<<Scrolled>>", lambda e: self._motion_at_pointer())

    # ---- header
    def render_header(self):
        h, a = self.header, self.app
        h.delete("all")
        h.create_text(px(PAD + 2), px(28), anchor="w", text="Weather", fill=TEXT,
                      font=F(15, "Semibold"))
        h.create_text(px(PAD + 2), px(50), anchor="w", fill=TEXT3, font=F(9),
                      text=datetime.now().strftime("%A, %B ") + str(datetime.now().day))
        n = len(a.settings.locations)
        if 0 < n < MAX_LOCATIONS:
            h.glyph_button(px(LIST_W - PAD - 10), px(30), "plus", 18, a.open_search,
                           tag="add", tip="Add a location")

    # ---- cards
    def render(self):
        self.render_header()
        self.footer.render()
        c, a = self.canvas, self.app
        c.delete("all")
        self.cards = {}
        places = a.settings.locations
        if not places:
            self._empty_state()
            c.set_content_height(0, px(LIST_W))
            return
        y = px(6)
        w = px(LIST_W - 2 * PAD)
        for p in places:
            self._card(p, px(PAD), y, w)
            y += px(CARD_H + GAP)
        c.set_content_height(y - px(GAP) + px(6), px(LIST_W))
        self._motion_at_pointer()

    def _card(self, p: Place, x, y, w):
        c, a = self.canvas, self.app
        h = px(CARD_H)
        sel = a.side == "details" and a.selected == p.id
        tag = f"card:{p.id}"
        imgs = (icons.rounded(w, h, px(14), CARD_SEL if sel else CARD,
                              SEL_LINE if sel else None, 1),
                icons.rounded(w, h, px(14), CARD_SEL if sel else CARD_HOVER,
                              SEL_LINE if sel else None, 1))
        bg = c.create_image(x, y, anchor="nw", image=imgs[0], tags=(tag, "card"))
        self.cards[p.id] = (bg, imgs)
        f = a.forecasts.get(p.id)
        cy = y + h // 2
        unit = a.settings.unit
        kind = f.current.condition.kind if f else M.UNKNOWN
        is_day = f.current.is_day if f else True
        c.create_image(x + px(38), cy, image=icons.weather_icon(kind, is_day, px(48)), tags=(tag,))
        tx = x + px(74)
        temp_text = fmt.temp_str(f.current.temp_c, a.settings.unit) if f else "--"
        right = x + w - px(30)
        temp_item = c.create_text(right, cy - px(1), anchor="e", text=temp_text, fill=TEXT,
                                  font=F(25, "Light"), tags=(tag,))
        tw = c.bbox(temp_item)[0]
        name_w = tw - tx - px(8)
        c.create_text(tx, y + px(26), anchor="w", fill=TEXT, font=F(11, "Semibold"),
                      text=ellipsize(F(11, "Semibold"), p.display_name, name_w), tags=(tag,))
        if f:
            line2 = f.current.condition.text
            local = f.local_now()
            line3 = fmt.clock(local) + " local time"
        else:
            line2 = "Loading…" if p.id in a.loading else "Weather unavailable"
            line3 = p.subtitle
        c.create_text(tx, y + px(47), anchor="w", fill=TEXT2, font=F(9),
                      text=ellipsize(F(9), line2, name_w), tags=(tag,))
        c.create_text(tx, y + px(66), anchor="w", fill=TEXT3, font=F(8),
                      text=ellipsize(F(8), line3, name_w), tags=(tag,))
        c.create_image(x + w - px(15), cy,
                       image=icons.glyph("left" if sel else "right", px(13), ACCENT if sel else TEXT3),
                       tags=(tag,))
        if p.id in a.failed and f:
            r = px(3)
            c.create_oval(x + w - px(14) - r, y + px(13) - r, x + w - px(14) + r, y + px(13) + r,
                          fill=WARN, outline="", tags=(tag,))

    def _empty_state(self):
        c, a = self.canvas, self.app
        cx = px(LIST_W / 2)
        c.create_image(cx, px(62), image=icons.weather_icon(M.PARTLY_CLOUDY, True, px(76)))
        c.create_text(cx, px(124), text="Add your places", fill=TEXT, font=F(13, "Semibold"))
        c.create_text(cx, px(160), width=px(LIST_W - 70), justify="center", fill=TEXT2, font=F(9),
                      text=f"Search for up to {MAX_LOCATIONS} cities to keep an eye on. "
                           "Your list is saved on this PC.")
        bw, bh = px(150), px(34)
        c.create_image(cx, px(214), image=icons.rounded(bw, bh, px(17), CARD_SEL), tags=("addbtn",))
        c.text_button(cx, px(214), "Add a location", F(10, "Semibold"), a.open_search,
                      anchor="center", tag="addbtn")

    # ---- hover and click
    def _card_at(self, x, y):
        c = self.canvas
        for item in c.find_overlapping(c.canvasx(x), c.canvasy(y), c.canvasx(x), c.canvasy(y)):
            for t in c.gettags(item):
                if t.startswith("card:"):
                    return t[5:]
        return None

    def _set_hover(self, pid):
        if pid == self.hover:
            return
        for key, idx in ((self.hover, 0), (pid, 1)):
            if key in getattr(self, "cards", {}):
                bg, imgs = self.cards[key]
                self.canvas.itemconfigure(bg, image=imgs[idx])
        self.hover = pid
        self.canvas.configure(cursor="hand2" if pid else "")

    def _motion(self, e):
        self._set_hover(self._card_at(e.x, e.y))

    def _motion_at_pointer(self):
        self.hover = None
        try:
            x = self.canvas.winfo_pointerx() - self.canvas.winfo_rootx()
            y = self.canvas.winfo_pointery() - self.canvas.winfo_rooty()
        except tk.TclError:
            return
        if 0 <= x < self.canvas.winfo_width() and 0 <= y < self.canvas.winfo_height():
            self._set_hover(self._card_at(x, y))

    def _click(self, e):
        pid = self._card_at(e.x, e.y)
        if pid:
            self.app.select(pid)


# =============================================================== details panel
class DetailsPanel(CanvasKit):
    def __init__(self, app):
        super().__init__(app, app, width=px(SIDE_W), height=px(WIN_H))

    def render(self):
        self.delete("all")
        a = self.app
        p = a.place(a.selected)
        if p is None:
            return
        f = a.forecasts.get(p.id)
        unit = a.settings.unit
        w, P = px(SIDE_W), px(20)
        self.create_line(0, 0, 0, px(WIN_H), fill=LINE)
        self.glyph_button(w - px(24), px(28), "close", 16, a.close_side, tag="close",
                          tip="Close")
        self.create_text(P, px(28), anchor="w", fill=TEXT, font=F(15, "Semibold"),
                         text=ellipsize(F(15, "Semibold"), p.display_name, w - 2 * P - px(26)))
        sub = p.subtitle
        if f:
            sub = (sub + "  ·  " if sub else "") + "Local time " + fmt.clock(f.local_now())
        self.create_text(P, px(51), anchor="w", fill=TEXT3, font=F(9),
                         text=ellipsize(F(9), sub, w - 2 * P))
        if not f:
            msg = ("Loading the forecast…" if p.id in a.loading else
                   "The forecast isn't available right now. The app will keep trying.")
            self.create_text(P, px(90), anchor="nw", width=w - 2 * P, fill=TEXT2, font=F(10),
                             text=msg)
            return
        cur, today = f.current, f.today()
        self.create_image(P + px(34), px(116),
                          image=icons.weather_icon(cur.condition.kind, cur.is_day, px(68)))
        self.create_text(P + px(80), px(110), anchor="w", fill=TEXT, font=F(38, "Light"),
                         text=fmt.temp_str(cur.temp_c, unit))
        self.create_text(P + px(83), px(146), anchor="w", fill=TEXT2, font=F(10),
                         text=ellipsize(F(10), cur.condition.text, w - P - px(90)))

        y = px(184)
        hi = fmt.temp_str(today.high_c if today else None, unit)
        lo = fmt.temp_str(today.low_c if today else None, unit)
        t1 = self.create_text(P, y, anchor="w", fill=TEXT3, font=F(9), text="High")
        x = self.bbox(t1)[2] + px(5)
        t2 = self.create_text(x, y, anchor="w", fill=TEXT, font=F(10, "Semibold"), text=hi)
        x = self.bbox(t2)[2] + px(16)
        t3 = self.create_text(x, y, anchor="w", fill=TEXT3, font=F(9), text="Low")
        x = self.bbox(t3)[2] + px(5)
        self.create_text(x, y, anchor="w", fill=TEXT, font=F(10, "Semibold"), text=lo)
        self.create_line(P, px(204), w - P, px(204), fill=LINE)

        self.create_text(P, px(216), anchor="nw", width=w - 2 * P, fill=TEXT2, font=F(10),
                         text=fmt.day_summary(f, unit))

        stats = [("Sunrise", fmt.clock(today.sunrise) if today else "--"),
                 ("Sunset", fmt.clock(today.sunset) if today else "--"),
                 ("Precip", f"{today.precip_chance}%" if today and today.precip_chance
                  is not None else "--"),
                 ("Wind", fmt.wind_str(today.wind_max_kmh, unit) if today else "--")]
        col = (w - 2 * P) / 4
        self.create_line(P, px(310), w - P, px(310), fill=LINE)
        for i, (label, val) in enumerate(stats):
            sx = P + int(col * i)
            self.create_text(sx, px(328), anchor="w", fill=TEXT3, font=F(8), text=label)
            self.create_text(sx, px(347), anchor="w", fill=TEXT, font=F(9, "Semibold"),
                             text=ellipsize(F(9, "Semibold"), val, int(col) - px(4)))
        if p.id in a.failed and f.fetched_at:
            when = f.fetched_at.astimezone().replace(tzinfo=None)
            self.create_text(P, px(374), anchor="w", fill=WARN, font=F(8),
                             text=f"Couldn't update. Showing data from {fmt.clock(when)}.")


# ============================================================== settings panel
class SettingsPanel(CanvasKit):
    def __init__(self, app):
        super().__init__(app, app, width=px(SIDE_W), height=px(WIN_H))
        self.editing = None
        self.confirm = None
        self.entry = None

    def reset(self):
        self.editing = self.confirm = None

    def render(self):
        self.delete("all")
        if self.entry is not None:
            self.entry.destroy()
            self.entry = None
        a = self.app
        w, P = px(SIDE_W), px(20)
        self.create_line(0, 0, 0, px(WIN_H), fill=LINE)
        self.create_text(P, px(28), anchor="w", fill=TEXT, font=F(15, "Semibold"), text="Settings")
        self.glyph_button(w - px(24), px(28), "close", 16, a.close_side, tag="close", tip="Close")

        # units
        self.create_text(P, px(64), anchor="w", fill=TEXT3, font=F(8, "Semibold"), text="UNITS")
        sw, sh = px(150), px(30)
        self.create_image(P, px(78), anchor="nw", image=icons.rounded(sw, sh, px(9), CARD))
        for i, (u, label) in enumerate((("F", "°F"), ("C", "°C"))):
            x0 = P + i * sw // 2
            on = a.settings.unit == u
            tag = f"unit{u}"
            if on:
                self.create_image(x0 + px(3), px(81), anchor="nw",
                                  image=icons.rounded(sw // 2 - px(6), sh - px(6), px(7), CARD_SEL,
                                                      SEL_LINE, 1))
            self.create_rectangle(x0, px(78), x0 + sw // 2, px(78) + sh, outline="", fill="",
                                  tags=(tag,))
            t = self.create_text(x0 + sw // 4, px(78) + sh // 2, text=label, tags=(tag,),
                                 fill=TEXT if on else TEXT2, font=F(10, "Semibold" if on else ""))
            if not on:
                self._clickable(tag, lambda u=u: a.set_unit(u),
                                lambda t=t: self.itemconfigure(t, fill=TEXT),
                                lambda t=t: self.itemconfigure(t, fill=TEXT2))

        # locations
        places = a.settings.locations
        self.create_text(P, px(130), anchor="w", fill=TEXT3, font=F(8, "Semibold"),
                         text="LOCATIONS")
        self.create_text(w - P, px(130), anchor="e", fill=TEXT3, font=F(8),
                         text=f"{len(places)} of {MAX_LOCATIONS}")
        y, rh = px(144), px(34)
        rw = w - 2 * P
        for i, p in enumerate(places):
            self.create_image(P, y, anchor="nw", image=icons.rounded(rw, rh, px(9), CARD))
            cy = y + rh // 2
            right = P + rw - px(14)
            if self.confirm == p.id:
                self.text_button(right, cy, "Cancel", F(9), self._cancel, color=TEXT2,
                                 anchor="e", tag=f"cancel{i}")
                self.text_button(right - px(52), cy, "Remove", F(9, "Semibold"),
                                 lambda p=p: self._remove(p.id), color=WARN, hover=TEXT,
                                 anchor="e", tag=f"rm{i}")
                name_w = rw - px(130)
            else:
                bx = right - px(2)
                self.glyph_button(bx, cy, "close", 13, lambda p=p: self._ask_remove(p.id),
                                  tag=f"del{i}", tip="Remove")
                bx -= px(24)
                self.glyph_button(bx, cy, "pencil", 14, lambda p=p: self._edit(p.id),
                                  tag=f"ed{i}", tip="Rename")
                bx -= px(24)
                if i < len(places) - 1:
                    self.glyph_button(bx, cy, "down", 14, lambda p=p: a.move_place(p.id, 1),
                                      tag=f"dn{i}", tip="Move down")
                bx -= px(22)
                if i > 0:
                    self.glyph_button(bx, cy, "up", 14, lambda p=p: a.move_place(p.id, -1),
                                      tag=f"up{i}", tip="Move up")
                name_w = bx - px(14) - (P + px(12))
            if self.editing == p.id:
                self._entry(p, P + px(8), cy, name_w + px(4))
            else:
                self.create_text(P + px(12), cy, anchor="w", fill=TEXT, font=F(10),
                                 text=ellipsize(F(10), p.display_name, name_w))
            y += rh + px(4)
        if len(places) < MAX_LOCATIONS:
            self.glyph_button(P + px(9), y + px(18), "plus", 14, a.open_search, color=ACCENT,
                              tag="addplus")
            self.text_button(P + px(22), y + px(18), "Add location", F(10, "Semibold"),
                             a.open_search, tag="addtxt")

    def _entry(self, p, x, cy, width):
        e = tk.Entry(self, bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat",
                     font=F(10), highlightthickness=1, highlightbackground=SEL_LINE,
                     highlightcolor=SEL_LINE, bd=px(2))
        e.insert(0, p.display_name)
        e.select_range(0, "end")
        self.create_window(x, cy, anchor="w", window=e, width=width)
        self.entry = e
        done = {"v": False}

        def save(_e=None):
            if done["v"]:
                return
            done["v"] = True
            self.editing = None
            self.app.rename_place(p.id, e.get())

        def cancel(_e=None):
            done["v"] = True
            self.editing = None
            self.render()

        e.bind("<Return>", save)
        e.bind("<Escape>", cancel)
        e.bind("<FocusOut>", save)
        e.focus_set()

    def _edit(self, pid):
        self.editing, self.confirm = pid, None
        self.render()

    def _ask_remove(self, pid):
        self.confirm, self.editing = pid, None
        self.render()

    def _cancel(self):
        self.confirm = None
        self.render()

    def _remove(self, pid):
        self.confirm = None
        self.app.remove_place(pid)


# ================================================================ search panel
class SearchPanel(CanvasKit):
    MAX_RESULTS = 5

    def __init__(self, app):
        super().__init__(app, app, width=px(SIDE_W), height=px(WIN_H))
        self.results: list[Place] = []
        self.message = ("Type a city name.", TEXT3)
        self.token = 0
        self.job = None
        P = px(20)
        self.entry = tk.Entry(self, bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat",
                              font=F(11), highlightthickness=0, bd=0)
        self.entry.bind("<KeyRelease>", self._typed)
        self.entry.bind("<Return>", lambda e: self._search_now())
        self.entry.bind("<Escape>", lambda e: self.app.close_side())
        self.entry_w = px(SIDE_W) - 2 * P - px(40)

    def reset(self):
        self.entry.delete(0, "end")
        self.results = []
        self.message = ("Type a city name.", TEXT3)

    def focus(self):
        self.entry.focus_set()

    def render(self):
        self.delete("all")
        a = self.app
        w, P = px(SIDE_W), px(20)
        n = len(a.settings.locations)
        self.create_line(0, 0, 0, px(WIN_H), fill=LINE)
        self.create_text(P, px(28), anchor="w", fill=TEXT, font=F(15, "Semibold"),
                         text="Add a location")
        self.glyph_button(w - px(24), px(28), "close", 16, a.close_side, tag="close",
                          tip="Close")
        self.create_text(P, px(51), anchor="w", fill=TEXT3, font=F(9),
                         text=f"{n} of {MAX_LOCATIONS} saved")
        bh = px(38)
        self.create_image(P, px(66), anchor="nw",
                          image=icons.rounded(w - 2 * P, bh, px(10), CARD, LINE, 1))
        self.create_image(P + px(18), px(66) + bh // 2, image=icons.glyph("search", px(15), TEXT3))
        self.create_window(P + px(34), px(66) + bh // 2, anchor="w", window=self.entry,
                           width=self.entry_w, height=px(24))
        text, color = self.message
        if n >= MAX_LOCATIONS:
            text, color = (f"You've saved {MAX_LOCATIONS} locations, the most allowed. "
                           "Remove one in Settings to add another."), WARN
        self.create_text(P, px(118), anchor="nw", width=w - 2 * P, fill=color, font=F(9),
                         text=text)
        y, rh = px(146), px(44)
        saved = {p.id for p in a.settings.locations}
        for i, p in enumerate(self.results[:self.MAX_RESULTS]):
            tag = f"res{i}"
            is_saved = p.id in saved
            hover = icons.rounded(w - 2 * P + px(12), rh, px(10), CARD_HOVER)
            bg = self.create_image(P - px(6), y, anchor="nw", image="", tags=(tag,))
            self.create_rectangle(P - px(6), y, w - P + px(6), y + rh, outline="", fill="",
                                  tags=(tag,))
            name_w = w - 2 * P - px(40)
            self.create_text(P + px(4), y + px(15), anchor="w", fill=TEXT, font=F(10, "Semibold"),
                             text=ellipsize(F(10, "Semibold"), p.name, name_w), tags=(tag,))
            self.create_text(P + px(4), y + px(31), anchor="w", fill=TEXT3, font=F(8),
                             text=ellipsize(F(8), p.subtitle or "", name_w), tags=(tag,))
            if is_saved:
                self.create_text(w - P, y + rh // 2, anchor="e", fill=TEXT3, font=F(8),
                                 text="Saved", tags=(tag,))
            elif n < MAX_LOCATIONS:
                self.create_image(w - P - px(6), y + rh // 2,
                                  image=icons.glyph("plus", px(15), ACCENT), tags=(tag,))
                self._clickable(tag, lambda p=p: self._add(p),
                                lambda bg=bg, hv=hover: self.itemconfigure(bg, image=hv),
                                lambda bg=bg: self.itemconfigure(bg, image=""))
            y += rh + px(2)

    # ---- searching
    def _typed(self, e):
        if e.keysym in ("Return", "Escape", "Tab"):
            return
        if self.job:
            self.after_cancel(self.job)
        self.job = self.after(450, self._search_now)

    def _search_now(self):
        if self.job:
            self.after_cancel(self.job)
            self.job = None
        q = self.entry.get().strip()
        self.token += 1
        if len(q) < 2:
            self.results = []
            self.message = ("Type a city name.", TEXT3)
            self.render()
            return
        self.message = ("Searching…", TEXT3)
        self.render()
        self.app.search_places(q, self.token)

    def on_results(self, token, results, error):
        if token != self.token:
            return  # an older search finished after a newer one started
        if error:
            self.results = []
            self.message = (error, WARN)
        elif not results:
            self.results = []
            self.message = ("No places found. Try another spelling or a nearby city.", TEXT3)
        else:
            self.results = results
            self.message = ("Choose a place to add it.", TEXT3)
        self.render()

    def _add(self, p):
        r = self.app.add_place(p)
        if r == "added":
            self.message = (f"Added {p.name}. Add another, or close this panel.", ACCENT)
        elif r == "exists":
            self.message = (f"{p.name} is already saved.", TEXT3)
        self.render()
        self.entry.focus_set()


# ================================================================= weekly view
class WeeklyView(tk.Frame):
    NAME_W = 176
    ROW_H = 98

    def __init__(self, app):
        super().__init__(app, bg=BG)
        self.app = app
        view_h = px(WIN_H - HEADER_H - FOOTER_H)
        self.header = CanvasKit(self, app, width=px(WEEK_W), height=px(HEADER_H))
        self.canvas = ScrollCanvas(self, app, view_h, width=px(WEEK_W), height=view_h)
        self.footer = Footer(self, app, WEEK_W)
        self.header.pack(fill="x")
        self.canvas.pack(fill="both", expand=True)
        self.footer.pack(fill="x")

    def render(self):
        a, h, c = self.app, self.header, self.canvas
        h.delete("all")
        h.create_text(px(PAD + 2), px(28), anchor="w", text="Weekly", fill=TEXT,
                      font=F(15, "Semibold"))
        h.create_text(px(PAD + 2), px(50), anchor="w", fill=TEXT3, font=F(9),
                      text="Next 7 days for your places, in each place's local time")
        h.text_button(px(WEEK_W - PAD), px(30), "Collapse", F(9, "Semibold"), a.toggle_weekly,
                      color=TEXT2, hover=TEXT, anchor="e", tag="collapse")
        h.glyph_button(px(WEEK_W - PAD - 66), px(30), "left", 13, a.toggle_weekly,
                       color=TEXT2, hover=TEXT, tag="collapse2")
        self.footer.render()

        c.delete("all")
        places = a.settings.locations
        if not places:
            c.create_text(px(WEEK_W / 2), px(120), fill=TEXT2, font=F(10),
                          text="No locations yet. Add some in Settings.")
            c.set_content_height(0, px(WEEK_W))
            return
        y = px(6)
        for p in places:
            self._row(p, px(PAD), y, px(WEEK_W - 2 * PAD))
            y += px(self.ROW_H + GAP)
        c.set_content_height(y - px(GAP) + px(6), px(WEEK_W))

    def _row(self, p, x, y, w):
        c, a = self.canvas, self.app
        unit = a.settings.unit
        h = px(self.ROW_H)
        c.create_image(x, y, anchor="nw", image=icons.rounded(w, h, px(14), CARD))
        f = a.forecasts.get(p.id)
        nx = x + px(16)
        nw = px(self.NAME_W - 24)
        c.create_text(nx, y + px(26), anchor="w", fill=TEXT, font=F(11, "Semibold"),
                      text=ellipsize(F(11, "Semibold"), p.display_name, nw))
        if f:
            now = f"{fmt.temp_str(f.current.temp_c, unit)}  {f.current.condition.text}"
            t = fmt.clock(f.local_now()) + " local time"
        else:
            now = "Loading…" if p.id in a.loading else "Weather unavailable"
            t = p.subtitle
        c.create_text(nx, y + px(50), anchor="w", fill=TEXT2, font=F(9),
                      text=ellipsize(F(9), now, nw))
        c.create_text(nx, y + px(70), anchor="w", fill=TEXT3, font=F(8),
                      text=ellipsize(F(8), t, nw))
        if p.id in a.failed and f:
            r = px(3)
            c.create_oval(x + px(10) - r, y + px(12) - r, x + px(10) + r, y + px(12) + r,
                          fill=WARN, outline="")

        x0 = x + px(self.NAME_W)
        cell = (w - px(self.NAME_W) - px(8)) / 7
        days = fmt.week_days(f) if f else []
        today = f.local_now().date() if f else None
        for i in range(7):
            cx = int(x0 + cell * i + cell / 2)
            d = days[i] if i < len(days) else None
            if d and d.date == today:
                c.create_image(cx, y + h // 2, image=icons.rounded(int(cell) - px(6), h - px(12),
                                                                    px(10), CARD_HOVER))
            label = fmt.weekday_label(d.date, today) if d else "--"
            c.create_text(cx, y + px(20), fill=TEXT if d and d.date == today else TEXT2,
                          font=F(9, "Semibold"), text=label)
            c.create_image(cx, y + px(47), image=icons.weather_icon(
                d.condition.kind if d else M.UNKNOWN, True, px(32)))
            c.create_text(cx - px(3), y + px(77), anchor="e", fill=TEXT, font=F(9, "Semibold"),
                          text=fmt.temp_str(d.high_c, unit) if d else "--")
            c.create_text(cx + px(3), y + px(77), anchor="w", fill=TEXT3, font=F(9),
                          text=fmt.temp_str(d.low_c, unit) if d else "--")


# ========================================================================= app
class App(tk.Tk):
    def __init__(self, data_dir: str, assets_dir: str):
        super().__init__()
        global S
        test_scale = os.environ.get("WEATHER_TEST_SCALE")  # preview other display scalings
        if test_scale:
            self.tk.call("tk", "scaling", 96 * float(test_scale) / 72)
        S = max(1.0, self.winfo_fpixels("1i") / 96.0)
        self.withdraw()
        self.data_dir = data_dir
        self.store = Store(data_dir)
        self.settings = self.store.load_settings()
        ids = {p.id for p in self.settings.locations}
        self.forecasts = {k: v for k, v in self.store.load_cache().items() if k in ids}
        self.provider = get_provider()
        self.failed: set[str] = set()
        self.loading: set[str] = set()
        self.refreshing = False
        self.q: queue.Queue = queue.Queue()
        self._refresh_job = None
        self._anim = None
        self._save_job = None
        self.mode = "compact"          # or "weekly"
        self.side = None               # None, "details", "settings", "search"
        self.selected = None
        self.tooltip = Tooltip(self)
        self.wheel_target = None  # the scrollable view under the mouse, if any
        self.bind_all("<MouseWheel>",
                      lambda e: self.wheel_target._wheel(e) if self.wheel_target else None)

        self.title(APP_TITLE)
        self.configure(bg=BG)
        self.resizable(False, False)
        self._set_icon(assets_dir)

        self.rail = Rail(self)
        self.listv = ListView(self)
        self.panels = {"details": DetailsPanel(self), "settings": SettingsPanel(self),
                       "search": SearchPanel(self)}
        self.weekly = WeeklyView(self)
        self.rail.place(x=0, y=0, width=px(RAIL_W), height=px(WIN_H))
        self.listv.place(x=px(RAIL_W), y=0, width=px(LIST_W), height=px(WIN_H))

        first_run = not self.settings.locations
        if first_run:
            self.side = "search"
        self._place_side()
        self._position(px(self._target_width()))
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind("<Escape>", lambda e: self._escape())
        self.bind("<Configure>", self._on_configure)

        self.render_all()
        if self.side:
            self.panels[self.side].render()
        self.update_idletasks()
        style_window(self)
        self.deiconify()
        self.attributes("-topmost", self.settings.pinned)
        self.after(60, lambda: style_window(self))
        if first_run:
            self.after(120, self.panels["search"].focus)
        self.after(120, self._poll)
        self.after(TICK_MS, self._tick)
        self.refresh()

    # ---- setup
    def _set_icon(self, assets_dir):
        try:
            self._icons = [icons.weather_icon(M.PARTLY_CLOUDY, True, s) for s in (16, 32, 64)]
            self.iconphoto(True, *self._icons)
            ico = os.path.join(assets_dir, "weather.ico")
            if not os.path.exists(ico):
                os.makedirs(assets_dir, exist_ok=True)
                from PIL import Image
                big = icons._draw(M.PARTLY_CLOUDY, True, 256 * 2).resize((256, 256), Image.LANCZOS)
                big.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
        except Exception:  # noqa: BLE001
            log_error(self.data_dir, "icon setup")

    def _position(self, width):
        h = px(WIN_H)
        x, y = self.settings.window_x, self.settings.window_y
        if x is None or y is None or not point_on_screen(x, y):
            x = (self.winfo_screenwidth() - width) // 2
            y = (self.winfo_screenheight() - h) // 3
        self.geometry(f"{width}x{h}+{x}+{y}")

    # ---- data access
    def place(self, pid):
        return next((p for p in self.settings.locations if p.id == pid), None)

    def status(self):
        places = self.settings.locations
        if not places:
            return "", TEXT3
        ids = {p.id for p in places}
        have = [self.forecasts[i] for i in ids if i in self.forecasts]
        failed = self.failed & ids
        if not have:
            if failed and not self.loading:
                return "Can't reach the weather service. Retrying soon.", WARN
            return "Loading weather…", TEXT3
        if failed:
            stale = [self.forecasts[i] for i in failed if i in self.forecasts]
            when = min((f.fetched_at for f in stale if f.fetched_at), default=None)
            return (f"Couldn't update · data from {self._when(when)}" if when
                    else "Couldn't update some places"), WARN
        if self.refreshing:
            return "Updating…", TEXT3
        newest = max((f.fetched_at for f in have if f.fetched_at), default=None)
        return (f"Updated {self._when(newest)}" if newest else ""), TEXT3

    @staticmethod
    def _when(utc_dt):
        if utc_dt is None:
            return "--"
        local = utc_dt.astimezone().replace(tzinfo=None)
        if local.date() == datetime.now().date():
            return fmt.clock(local)
        return f"{local:%b} {local.day}, {fmt.clock(local)}"

    # ---- rendering
    def render_all(self):
        """Redraw the views that show weather. Settings and search redraw themselves."""
        self.rail.render()
        if self.mode == "weekly":
            self.weekly.render()
        else:
            self.listv.render()
            if self.side == "details":
                self.panels["details"].render()

    def _tick(self):
        self.render_all()
        self.after(TICK_MS, self._tick)

    # ---- layout and animation
    def _target_width(self):
        if self.mode == "weekly":
            return RAIL_W + WEEK_W
        return RAIL_W + LIST_W + (SIDE_W if self.side else 0)

    def _place_side(self):
        for name, panel in self.panels.items():
            if name == self.side and self.mode == "compact":
                panel.place(x=px(RAIL_W + LIST_W), y=0, width=px(SIDE_W), height=px(WIN_H))
                tk.Misc.lift(panel)

    def _hide_unused(self):
        for name, panel in self.panels.items():
            if name != self.side or self.mode != "compact":
                panel.place_forget()
        if self.mode != "weekly":
            self.weekly.place_forget()
        if self.mode != "compact":
            self.listv.place_forget()

    def _layout(self):
        self.tooltip.hide()
        if self.mode == "weekly":
            self.weekly.place(x=px(RAIL_W), y=0, width=px(WEEK_W), height=px(WIN_H))
            self.weekly.lift()
            self._hide_unused()
        else:
            self.listv.place(x=px(RAIL_W), y=0, width=px(LIST_W), height=px(WIN_H))
            self.weekly.place_forget()
            if self.side:
                self.panels[self.side].render()
                self._place_side()
                for name, panel in self.panels.items():
                    if name != self.side:
                        panel.place_forget()
        self.render_all()
        self._animate_to(px(self._target_width()), self._hide_unused)

    def _animate_to(self, target, done=None, ms=200):
        if self._anim:
            self.after_cancel(self._anim)
            self._anim = None
        h = px(WIN_H)
        start = self.winfo_width()
        # keep the wider window on screen
        left, _top, right, _bottom = work_area(self)
        x, y = self.winfo_x(), self.winfo_y()
        frame = px(16)
        if x + target + frame > right:
            nx = max(left, right - target - frame)
            self.geometry(f"{start}x{h}+{nx}+{y}")
        if start == target:
            self.geometry(f"{target}x{h}")
            if done:
                done()
            return
        t0 = time.perf_counter()

        def step():
            t = min(1.0, (time.perf_counter() - t0) * 1000 / ms)
            e = 1 - (1 - t) ** 3
            self.geometry(f"{round(start + (target - start) * e)}x{h}")
            if t < 1:
                self._anim = self.after(8, step)
            else:
                self._anim = None
                if done:
                    done()
        step()

    # ---- actions
    def select(self, pid):
        if self.side == "details" and self.selected == pid:
            self.close_side()
            return
        self.selected = pid
        self.side = "details"
        self._layout()

    def open_side(self, name):
        if self.mode == "weekly":
            self.mode = "compact"
        if name in ("settings",):
            self.panels["settings"].reset()
        if name == "search" and self.side != "search":
            self.panels["search"].reset()
        self.side = name
        if name != "details":
            self.selected = None
        self._layout()
        if name == "search":
            self.after(50, self.panels["search"].focus)

    def close_side(self):
        self.side = None
        self.selected = None
        self._layout()

    def open_search(self):
        self.open_side("search")

    def toggle_settings(self):
        if self.mode == "compact" and self.side in ("settings", "search"):
            self.close_side()
        else:
            self.open_side("settings")

    def toggle_weekly(self):
        if self.mode == "weekly":
            self.mode = "compact"
        else:
            self.mode = "weekly"
            self.side = None
            self.selected = None
        self._layout()

    def _escape(self):
        if self.mode == "weekly":
            self.toggle_weekly()
        elif self.side:
            self.close_side()

    def toggle_pin(self):
        self.settings.pinned = not self.settings.pinned
        self.attributes("-topmost", self.settings.pinned)
        self.save_settings()
        self.rail.render()

    def set_unit(self, unit):
        self.settings.unit = unit
        self.save_settings()
        self.render_all()
        self.panels["settings"].render()

    def add_place(self, p: Place) -> str:
        if self.place(p.id):
            return "exists"
        if len(self.settings.locations) >= MAX_LOCATIONS:
            return "full"
        self.settings.locations.append(p)
        self.save_settings()
        self.fetch([p])
        self.render_all()
        return "added"

    def remove_place(self, pid):
        self.settings.locations = [p for p in self.settings.locations if p.id != pid]
        self.forecasts.pop(pid, None)
        self.failed.discard(pid)
        self.save_settings()
        self._save_cache()
        if self.selected == pid:
            self.selected = None
        self.render_all()
        self.panels["settings"].render()

    def rename_place(self, pid, label):
        p = self.place(pid)
        if p:
            label = label.strip()
            p.label = "" if not label or label == p.name else label
            self.save_settings()
        self.render_all()
        self.panels["settings"].render()

    def move_place(self, pid, delta):
        locs = self.settings.locations
        i = next((k for k, p in enumerate(locs) if p.id == pid), None)
        if i is None or not 0 <= i + delta < len(locs):
            return
        locs[i], locs[i + delta] = locs[i + delta], locs[i]
        self.save_settings()
        self.render_all()
        self.panels["settings"].render()

    # ---- background work
    def refresh(self):
        """Fetch every saved place. Runs every 20 minutes."""
        if self._refresh_job:
            self.after_cancel(self._refresh_job)
            self._refresh_job = None
        if self.refreshing:
            return
        places = list(self.settings.locations)
        if not places:
            self._refresh_job = self.after(REFRESH_MS, self.refresh)
            return
        self.fetch(places, full=True)

    def fetch(self, places, full=False):
        self.loading.update(p.id for p in places)
        if full:
            self.refreshing = True
        provider, q = self.provider, self.q

        def work():
            for p in places:
                try:
                    q.put(("forecast", p.id, provider.get_forecast(p)))
                except ProviderError as e:
                    q.put(("error", p.id, str(e)))
                except Exception:  # noqa: BLE001
                    log_error(self.data_dir, f"forecast for {p.name}")
                    q.put(("error", p.id, "Unexpected problem reading the forecast."))
            q.put(("done", full, [p.id for p in places]))

        threading.Thread(target=work, daemon=True).start()

    def search_places(self, query, token):
        provider, q = self.provider, self.q

        def work():
            try:
                q.put(("search", token, provider.search_places(query, 8), None))
            except ProviderError as e:
                q.put(("search", token, [], str(e)))
            except Exception:  # noqa: BLE001
                log_error(self.data_dir, "place search")
                q.put(("search", token, [], "Search hit an unexpected problem."))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        changed = False
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "forecast":
                    _, pid, f = msg
                    if self.place(pid):
                        self.forecasts[pid] = f
                        self.failed.discard(pid)
                        changed = True
                elif kind == "error":
                    _, pid, _err = msg
                    if self.place(pid):
                        self.failed.add(pid)
                        changed = True
                elif kind == "done":
                    _, full, ids = msg
                    self.loading.difference_update(ids)
                    if full:
                        self.refreshing = False
                        delay = RETRY_MS if self.failed else REFRESH_MS
                        self._refresh_job = self.after(delay, self.refresh)
                    self._save_cache()
                    changed = True
                elif kind == "search":
                    _, token, results, err = msg
                    self.panels["search"].on_results(token, results, err)
        except queue.Empty:
            pass
        if changed:
            self.render_all()
            if self.side == "search":
                self.panels["search"].render()
        self.after(120, self._poll)

    # ---- persistence
    def save_settings(self):
        try:
            self.store.save_settings(self.settings)
        except OSError:
            log_error(self.data_dir, "saving settings")

    def _save_cache(self):
        try:
            ids = {p.id for p in self.settings.locations}
            self.store.save_cache({k: v for k, v in self.forecasts.items() if k in ids})
        except OSError:
            log_error(self.data_dir, "saving cache")

    def _remember_position(self):
        self._save_job = None
        if self.state() == "normal":
            self.settings.window_x, self.settings.window_y = self.winfo_x(), self.winfo_y()
            self.save_settings()

    def _on_configure(self, e):
        if e.widget is self and not self._anim:
            if self._save_job:
                self.after_cancel(self._save_job)
            self._save_job = self.after(800, self._remember_position)

    def on_close(self):
        self.tooltip.hide()
        try:
            self.settings.window_x, self.settings.window_y = self.winfo_x(), self.winfo_y()
        except tk.TclError:
            pass
        self.save_settings()
        self._save_cache()
        self.destroy()


def main(base_dir: str | None = None):
    base_dir = base_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    enable_dpi_awareness()
    app = App(os.path.join(base_dir, "data"), os.path.join(base_dir, "assets"))
    app.mainloop()
