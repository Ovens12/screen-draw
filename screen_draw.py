#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ScreenDraw — рисовалка поверх всего экрана.

Запуск:  python screen_draw.py

При старте делается снимок экрана и поверх него открывается полноэкранный
холст: можно рисовать мышей прямо «по монитору». Никаких сторонних библиотек —
только стандартный Python + tkinter.
"""

from __future__ import annotations

import base64
import math
import struct
import sys
import time
import zlib
from pathlib import Path

import tkinter as tk
import tkinter.font as tkfont

IS_WIN = sys.platform == "win32"
MAGIC = "#010203"  # chroma-key цвет для режима «поверх окон» (не из палитры)

COLORS = [
    ("Красный", "#ff3b30"),
    ("Оранжевый", "#ff9500"),
    ("Жёлтый", "#ffd60a"),
    ("Зелёный", "#34c759"),
    ("Голубой", "#32ade6"),
    ("Синий", "#0a84ff"),
    ("Фиолетовый", "#bf5af2"),
    ("Белый", "#ffffff"),
]
SIZES = [2, 4, 7, 11, 16, 24]
ICON_RADII = [2.2, 3.2, 4.6, 6.2, 8.2, 10.5]

# ---------------------------------------------------------------------------
# Win32 (ctypes)
# ---------------------------------------------------------------------------
if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _u = ctypes.windll.user32
    _g = ctypes.windll.gdi32

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    _u.GetDC.argtypes = [wintypes.HWND]
    _u.GetDC.restype = wintypes.HDC
    _u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _u.ReleaseDC.restype = ctypes.c_int
    _u.GetSystemMetrics.argtypes = [ctypes.c_int]
    _u.GetSystemMetrics.restype = ctypes.c_int
    _u.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _u.GetAsyncKeyState.restype = ctypes.c_short
    _u.GetParent.argtypes = [wintypes.HWND]
    _u.GetParent.restype = wintypes.HWND
    _u.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    _u.SetWindowPos.restype = wintypes.BOOL

    _g.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _g.CreateCompatibleDC.restype = wintypes.HDC
    _g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    _g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    _g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    _g.SelectObject.restype = wintypes.HGDIOBJ
    _g.BitBlt.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
    ]
    _g.BitBlt.restype = wintypes.BOOL
    _g.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
        ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
    ]
    _g.GetDIBits.restype = ctypes.c_int
    _g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _g.DeleteObject.restype = wintypes.BOOL
    _g.DeleteDC.argtypes = [wintypes.HDC]
    _g.DeleteDC.restype = wintypes.BOOL

    if hasattr(_u, "GetWindowLongPtrW"):
        _u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        _u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        _u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        _u.SetWindowLongPtrW.restype = ctypes.c_ssize_t

        def _get_exstyle(hwnd):
            return _u.GetWindowLongPtrW(hwnd, -20)

        def _set_exstyle(hwnd, value):
            _u.SetWindowLongPtrW(hwnd, -20, value)
    else:
        _u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        _u.GetWindowLongW.restype = ctypes.c_long
        _u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        _u.SetWindowLongW.restype = ctypes.c_long

        def _get_exstyle(hwnd):
            return _u.GetWindowLongW(hwnd, -20)

        def _set_exstyle(hwnd, value):
            _u.SetWindowLongW(hwnd, -20, value)


def _init_dpi():
    """Включаем DPI-awareness, чтобы координаты были в реальных пикселях."""
    if not IS_WIN:
        return
    try:
        _u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        _u.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        _u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        _u.SetProcessDPIAware()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# PNG (чистый Python, без Pillow)
# ---------------------------------------------------------------------------
def encode_png(width, height, pixels, channels=4, level=6):
    """Кодирует RGB/RGBA-пиксели (bytes/bytearray) в PNG."""
    stride = width * channels
    raw = bytearray((stride + 1) * height)
    mv = memoryview(pixels)
    for y in range(height):
        dst = y * (stride + 1)
        src = y * stride
        raw[dst + 1: dst + 1 + stride] = mv[src: src + stride]

    color_type = 6 if channels == 4 else 2

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, level))
            + chunk(b"IEND", b""))


def grab_screen_png(x, y, w, h):
    """Снимок области экрана (в координатах виртуального рабочего стола) -> PNG bytes."""
    if not IS_WIN or w <= 0 or h <= 0:
        return None
    screen_dc = None
    mem_dc = None
    bmp = None
    old = None
    try:
        screen_dc = _u.GetDC(None)
        if not screen_dc:
            return None
        mem_dc = _g.CreateCompatibleDC(screen_dc)
        bmp = _g.CreateCompatibleBitmap(screen_dc, w, h)
        if not mem_dc or not bmp:
            return None
        old = _g.SelectObject(mem_dc, bmp)
        SRCCOPY = 0x00CC0020
        ok = _g.BitBlt(mem_dc, 0, 0, w, h, screen_dc, x, y, SRCCOPY)
        # GetDIBits нельзя вызывать, пока битмап выбран в DC
        _g.SelectObject(mem_dc, old)
        old = None
        if not ok:
            return None
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB
        buf = ctypes.create_string_buffer(w * h * 4)
        got = _g.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
        if got == 0:
            return None
        raw = buf.raw  # BGRA
        rgb = bytearray(w * h * 3)
        rgb[0::3] = raw[2::4]
        rgb[1::3] = raw[1::4]
        rgb[2::3] = raw[0::4]
        return encode_png(w, h, rgb, 3, level=2)
    except Exception:
        return None
    finally:
        try:
            if mem_dc and old:
                _g.SelectObject(mem_dc, old)
            if bmp:
                _g.DeleteObject(bmp)
            if mem_dc:
                _g.DeleteDC(mem_dc)
            if screen_dc:
                _u.ReleaseDC(None, screen_dc)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Приложение
# ---------------------------------------------------------------------------
class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("ScreenDraw")
        self.root.overrideredirect(True)
        self.root.configure(bg=MAGIC)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        # виртуальный рабочий стол (все мониторы)
        self.vx = self.vy = 0
        self.vw = self.vh = 0
        if IS_WIN:
            self.vx = _u.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
            self.vy = _u.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
            self.vw = _u.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
            self.vh = _u.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
        if self.vw <= 0 or self.vh <= 0:
            self.vx = self.vy = 0
            self.vw = max(640, self.root.winfo_screenwidth())
            self.vh = max(480, self.root.winfo_screenheight())

        try:
            self.scale = min(3.0, max(1.0, self.root.winfo_fpixels("1i") / 96.0))
        except Exception:
            self.scale = 1.0

        self.root.geometry(f"{self.vw}x{self.vh}+{self.vx}+{self.vy}")
        self.canvas = tk.Canvas(self.root, bg=MAGIC, highlightthickness=0, bd=0,
                                width=self.vw, height=self.vh, cursor="pencil")
        self.canvas.pack(fill="both", expand=True)
        self.root.update_idletasks()

        # --- состояние ---
        self.color = COLORS[0][1]
        self.size_idx = 2
        self.tool = "pen"
        self.ui_visible = True
        self.strokes = []   # [{"item": id, "pts": [(x, y), ...], "color": str, "width": int}]
        self.cur = None
        self.erasing = False
        self.passthrough = False
        self.f8_down = False
        self.bg_img = None
        self.bg_item = None
        self._bg_is_image = False
        self._toast_after = None
        self.bar = (0, 0, 0, 0)
        self.ui_boxes = []

        # фон — снимок текущего экрана (окно ещё скрыто)
        png = grab_screen_png(self.vx, self.vy, self.vw, self.vh)
        if png:
            try:
                self._set_bg_image(png)
            except Exception:
                self.bg_item = None
                self._bg_is_image = False
        if self.bg_item is None:
            self.bg_item = self.canvas.create_rectangle(
                0, 0, self.vw, self.vh, fill="#141416", outline="", tags=("bg",))

        self._build_ui()
        self._bind_events()

        # показать окно поверх всего
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.lift()
        self.root.focus_force()
        self.root.after(60, self.root.focus_force)
        self.root.after(40, self._poll_hotkeys)

    # ------------------------------------------------------------------ фон
    def _set_bg_image(self, png):
        img = tk.PhotoImage(master=self.root, data=base64.b64encode(png).decode("ascii"))
        self.bg_img = img
        if self._bg_is_image and self.bg_item is not None:
            self.canvas.itemconfigure(self.bg_item, image=img, state="normal")
        else:
            if self.bg_item is not None:
                self.canvas.delete(self.bg_item)
            self.bg_item = self.canvas.create_image(0, 0, anchor="nw", image=img, tags=("bg",))
            self._bg_is_image = True
        self.canvas.tag_lower("bg")

    def _refresh_bg(self):
        png = grab_screen_png(self.vx, self.vy, self.vw, self.vh)
        if png:
            try:
                self._set_bg_image(png)
                return
            except Exception:
                pass
        # не вышло — просто показываем прежний фон
        if self.bg_item is not None:
            self.canvas.itemconfigure(self.bg_item, state="normal")
            self.canvas.tag_lower("bg")

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        s = self.scale
        c = self.canvas
        self.font_btn = tkfont.Font(root=self.root, family="Segoe UI", size=-int(round(13 * s)))
        self.font_hint = tkfont.Font(root=self.root, family="Segoe UI", size=-int(round(11 * s)))
        self.font_toast = tkfont.Font(root=self.root, family="Segoe UI", size=-int(round(13 * s)))

        pad = 12 * s
        bar_h = 46 * s
        y0 = 14 * s
        gap = 10 * s
        sw_cell = 30 * s
        sz_cell = 30 * s
        btn_h = 32 * s
        btn_gap = 6 * s
        line_w = max(1, int(round(s)))

        buttons = [("undo", "Отменить"), ("clear", "Очистить"), ("eraser", "Ластик"),
                   ("save", "Сохранить"), ("close", "✕")]
        self.btn_widths = {}
        for key, label in buttons:
            self.btn_widths[key] = (32 * s) if key == "close" else (self.font_btn.measure(label) + 24 * s)
        total = (pad + len(COLORS) * sw_cell + gap + len(SIZES) * sz_cell + gap
                 + sum(self.btn_widths[k] for k, _ in buttons) + btn_gap * (len(buttons) - 1) + pad)
        x0 = max(6 * s, (self.vw - total) / 2.0)
        self.bar = (x0, y0, x0 + total, y0 + bar_h)
        self.ui_boxes = [self.bar]

        # фон панели
        c.create_rectangle(x0, y0, x0 + total, y0 + bar_h, fill="#1c1c1e", outline="#3a3a3c",
                           width=line_w, tags=("ui", "bar"))
        cy = y0 + bar_h / 2.0
        x = x0 + pad

        # --- цвета ---
        self.sw_rings = []
        r_sw = 10 * s
        for i, (name, col) in enumerate(COLORS):
            cx = x + sw_cell * (i + 0.5)
            ring = c.create_oval(cx - r_sw - 3 * s, cy - r_sw - 3 * s, cx + r_sw + 3 * s, cy + r_sw + 3 * s,
                                 outline="#ffffff", width=max(2, int(round(2 * s))),
                                 state=("normal" if i == 0 else "hidden"), tags=("ui", f"sw_{i}"))
            c.create_oval(cx - r_sw, cy - r_sw, cx + r_sw, cy + r_sw, fill=col, outline="#8e8e93",
                          width=1, tags=("ui", f"sw_{i}"))
            self.sw_rings.append(ring)
        x += len(COLORS) * sw_cell + gap
        c.create_rectangle(x - gap / 2.0, cy - 12 * s, x - gap / 2.0 + line_w, cy + 12 * s,
                           fill="#48484a", outline="", tags=("ui", "bar"))

        # --- размеры кисти ---
        self.sz_bgs = []
        self.sz_dots = []
        for i in range(len(SIZES)):
            cx = x + sz_cell * (i + 0.5)
            active = (i == self.size_idx)
            bg = c.create_rectangle(cx - 13 * s, cy - 14 * s, cx + 13 * s, cy + 14 * s,
                                    fill=("#48484a" if active else "#1c1c1e"), outline="",
                                    tags=("ui", f"sz_{i}"))
            rr = ICON_RADII[i] * s
            dot = c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                                fill=("#ffffff" if active else "#d1d1d6"), outline="",
                                tags=("ui", f"sz_{i}"))
            self.sz_bgs.append(bg)
            self.sz_dots.append(dot)
        x += len(SIZES) * sz_cell + gap
        c.create_rectangle(x - gap / 2.0, cy - 12 * s, x - gap / 2.0 + line_w, cy + 12 * s,
                           fill="#48484a", outline="", tags=("ui", "bar"))

        # --- кнопки ---
        self.btn_rects = {}
        for key, label in buttons:
            w = self.btn_widths[key]
            rect = c.create_rectangle(x, cy - btn_h / 2.0, x + w, cy + btn_h / 2.0, fill="#2c2c2e",
                                      outline="", tags=("ui", f"btn_{key}"))
            c.create_text(x + w / 2.0, cy, text=label, font=self.font_btn,
                          fill=("#ff453a" if key == "close" else "#ffffff"),
                          tags=("ui", f"btn_{key}"))
            self.btn_rects[key] = rect
            x += w + btn_gap

        # --- подсказка ---
        hint = ("ЛКМ — рисовать  ·  ПКМ — ластик  ·  колесо — размер кисти  ·  Ctrl+Z — отменить  ·  "
                "C — очистить  ·  S — сохранить  ·  F8 — закрепить поверх окон  ·  Esc — выход")
        tw = self.font_hint.measure(hint)
        hh = 24 * s
        hy = y0 + bar_h + 8 * s
        hx0 = (self.vw - tw) / 2.0 - 14 * s
        hx1 = (self.vw + tw) / 2.0 + 14 * s
        c.create_rectangle(hx0, hy, hx1, hy + hh, fill="#1c1c1e", outline="#3a3a3c",
                           width=1, tags=("ui", "hint"))
        c.create_text(self.vw / 2.0, hy + hh / 2.0, text=hint, font=self.font_hint,
                      fill="#aeaeb2", tags=("ui", "hint"))
        self.ui_boxes.append((hx0, hy, hx1, hy + hh))

    def _bind_events(self):
        c = self.canvas
        c.bind("<Button-1>", self._on_press)
        c.bind("<Button-3>", self._on_press)
        c.bind("<B1-Motion>", self._on_motion)
        c.bind("<B3-Motion>", self._on_motion)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<ButtonRelease-3>", self._on_release)
        c.bind("<MouseWheel>", self._on_wheel)
        c.tag_bind("ui", "<Button-1>", self._on_ui_click)
        c.tag_bind("ui", "<Enter>", self._ui_enter)
        c.tag_bind("ui", "<Leave>", self._ui_leave)
        self.root.bind("<KeyPress>", self._on_key)

    def _in_ui(self, x, y):
        for (x0, y0, x1, y1) in self.ui_boxes:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return True
        return False

    def _tool_cursor(self):
        return "circle" if self.tool == "eraser" else "pencil"

    def _ui_enter(self, _event):
        self.canvas.config(cursor="hand2")

    def _ui_leave(self, _event):
        self.canvas.config(cursor=self._tool_cursor())

    def _on_ui_click(self, _event):
        cur = self.canvas.find_withtag("current")
        if not cur:
            return "break"
        tags = self.canvas.gettags(cur[0])
        for t in tags:
            if t.startswith("sw_"):
                self._select_color(int(t[3:]))
                return "break"
            if t.startswith("sz_"):
                self._select_size(int(t[3:]))
                return "break"
        if "btn_undo" in tags:
            self.undo()
        elif "btn_clear" in tags:
            self.clear()
        elif "btn_eraser" in tags:
            self.toggle_eraser()
        elif "btn_save" in tags:
            self.save()
        elif "btn_close" in tags:
            self.close()
        return "break"

    # ------------------------------------------------------------------ тосты
    def toast(self, text, ms=2500):
        c = self.canvas
        if self._toast_after is not None:
            try:
                self.root.after_cancel(self._toast_after)
            except Exception:
                pass
            self._toast_after = None
        c.delete("toast")
        s = self.scale
        x = self.vw / 2.0
        y = self.vh - 64 * s
        maxw = self.vw - 120 * s
        tw = self.font_toast.measure(text)
        wrapped = tw > maxw
        if wrapped:
            lines = int(math.ceil(tw / maxw)) + 1
            th = lines * 11 * s
            half = maxw / 2.0 + 18 * s
        else:
            th = 17 * s
            half = tw / 2.0 + 18 * s
        c.create_rectangle(x - half, y - th, x + half, y + th, fill="#1c1c1e", outline="#48484a",
                           width=max(1, int(round(s))), tags=("toast",))
        kw = {"width": maxw} if wrapped else {}
        c.create_text(x, y, text=text, font=self.font_toast, fill="#ffffff", justify="center",
                      tags=("toast",), **kw)
        self._toast_after = self.root.after(ms, self._hide_toast)

    def _hide_toast(self):
        self._toast_after = None
        self.canvas.delete("toast")

    # ------------------------------------------------------------------ настройки
    def _brush_width(self):
        return max(1, int(round(SIZES[self.size_idx] * self.scale)))

    def _select_color(self, i):
        self.color = COLORS[i][1]
        for j, ring in enumerate(self.sw_rings):
            self.canvas.itemconfigure(ring, state=("normal" if j == i else "hidden"))
        if self.tool == "eraser":
            self.set_tool("pen")

    def _select_size(self, i):
        self.size_idx = max(0, min(len(SIZES) - 1, i))
        for j, bg in enumerate(self.sz_bgs):
            self.canvas.itemconfigure(bg, fill=("#48484a" if j == self.size_idx else "#1c1c1e"))
        for j, dot in enumerate(self.sz_dots):
            self.canvas.itemconfigure(dot, fill=("#ffffff" if j == self.size_idx else "#d1d1d6"))

    def change_size(self, step, quiet=False):
        new = max(0, min(len(SIZES) - 1, self.size_idx + step))
        if new == self.size_idx:
            return
        self._select_size(new)
        if not quiet:
            self.toast(f"Размер кисти: {self._brush_width()} px", 900)

    def set_tool(self, tool):
        self.tool = tool
        er = tool == "eraser"
        self.canvas.itemconfigure(self.btn_rects["eraser"], fill=("#0a84ff" if er else "#2c2c2e"))
        self.canvas.config(cursor=("circle" if er else "pencil"))

    def toggle_eraser(self):
        self.set_tool("pen" if self.tool == "eraser" else "eraser")

    def toggle_ui(self):
        self.ui_visible = not self.ui_visible
        self.canvas.itemconfigure("ui", state=("normal" if self.ui_visible else "hidden"))

    # ------------------------------------------------------------------ рисование
    def _start_stroke(self, x, y):
        w = self._brush_width()
        item = self.canvas.create_line(x, y, x + 0.01, y, fill=self.color, width=w,
                                       capstyle=tk.ROUND, joinstyle=tk.ROUND, smooth=True,
                                       splinesteps=24, tags=("stroke",))
        self.cur = {"item": item, "pts": [(float(x), float(y))],
                    "color": self.color, "width": w}

    def _extend_stroke(self, x, y):
        pts = self.cur["pts"]
        lx, ly = pts[-1]
        if abs(x - lx) + abs(y - ly) < 1.5:
            return
        pts.append((float(x), float(y)))
        flat = []
        for px, py in pts:
            flat.append(px)
            flat.append(py)
        self.canvas.coords(self.cur["item"], *flat)

    def _finish_stroke(self):
        if self.cur is not None:
            self.strokes.append(self.cur)
            self.cur = None

    def _erase_at(self, x, y):
        rad = self._brush_width() / 2.0 + 8.0 * self.scale
        r2 = rad * rad
        doomed = []
        for idx, st in enumerate(self.strokes):
            pts = st["pts"]
            if len(pts) == 1:
                dx = pts[0][0] - x
                dy = pts[0][1] - y
                if dx * dx + dy * dy <= r2:
                    doomed.append(idx)
                continue
            hit = False
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                vx = bx - ax
                vy = by - ay
                l2 = vx * vx + vy * vy
                if l2 <= 1e-9:
                    t = 0.0
                else:
                    t = ((x - ax) * vx + (y - ay) * vy) / l2
                    if t < 0.0:
                        t = 0.0
                    elif t > 1.0:
                        t = 1.0
                dx = ax + vx * t - x
                dy = ay + vy * t - y
                if dx * dx + dy * dy <= r2:
                    hit = True
                    break
            if hit:
                doomed.append(idx)
        for idx in reversed(doomed):
            st = self.strokes.pop(idx)
            self.canvas.delete(st["item"])

    def undo(self):
        if self.cur is not None:
            self._finish_stroke()
        if not self.strokes:
            return
        st = self.strokes.pop()
        self.canvas.delete(st["item"])

    def clear(self):
        if self.cur is not None:
            self.canvas.delete(self.cur["item"])
            self.cur = None
        self.canvas.delete("stroke")
        self.strokes.clear()
        if self.ui_visible:
            self.toast("Холст очищен", 1100)

    # ------------------------------------------------------------------ события мыши/клавиатуры
    def _on_press(self, e):
        if self.passthrough:
            return
        if self._in_ui(e.x, e.y):
            return
        self.root.focus_force()
        if e.num == 3:
            self.erasing = True
            self._erase_at(e.x, e.y)
        elif e.num == 1:
            if self.tool == "eraser":
                self.erasing = True
                self._erase_at(e.x, e.y)
            else:
                self._start_stroke(e.x, e.y)

    def _on_motion(self, e):
        if self.cur is not None:
            self._extend_stroke(e.x, e.y)
        elif self.erasing:
            self._erase_at(e.x, e.y)

    def _on_release(self, e):
        if e.num == 1:
            self._finish_stroke()
            self.erasing = False
        elif e.num == 3:
            self.erasing = False

    def _on_wheel(self, e):
        if self.passthrough:
            return "break"
        if e.delta:
            self.change_size(1 if e.delta > 0 else -1)
        return "break"

    def _on_key(self, e):
        kc = e.keycode          # аппаратный код клавиши: работает в RU и EN раскладке
        ctrl = bool(e.state & 0x0004)
        if kc == 27:                       # Esc
            self.close()
        elif kc == 90 and ctrl:            # Ctrl+Z
            self.undo()
        elif kc == 83 and ctrl:            # Ctrl+S
            self.save()
        elif kc == 67 and not ctrl:        # C
            self.clear()
        elif kc == 83 and not ctrl:        # S
            self.save()
        elif kc == 69 and not ctrl:        # E
            self.toggle_eraser()
        elif kc == 66 and not ctrl:        # B
            self.set_tool("pen")
        elif kc == 72 and not ctrl:        # H
            self.toggle_ui()
        elif kc == 46:                     # Delete
            self.clear()
        elif kc == 219:                    # [
            self.change_size(-1, quiet=True)
        elif kc == 221:                    # ]
            self.change_size(1, quiet=True)
        return "break"

    # ------------------------------------------------------------------ сохранение
    def _stamp(self, buf, w, h, cx, cy, r, cr, cg, cb):
        x0 = max(0, int(cx - r - 1))
        x1 = min(w - 1, int(cx + r + 1))
        y0 = max(0, int(cy - r - 1))
        y1 = min(h - 1, int(cy + r + 1))
        rp = r + 0.5
        sqrt = math.sqrt
        for py in range(y0, y1 + 1):
            dy = py + 0.5 - cy
            base = py * w * 4
            for px in range(x0, x1 + 1):
                dx = px + 0.5 - cx
                d = sqrt(dx * dx + dy * dy)
                if d >= rp:
                    continue
                cov = rp - d
                if cov > 1.0:
                    cov = 1.0
                sa = int(cov * 255 + 0.5)
                if sa <= 0:
                    continue
                i = base + px * 4
                if sa >= 255:
                    buf[i] = cr
                    buf[i + 1] = cg
                    buf[i + 2] = cb
                    buf[i + 3] = 255
                else:
                    da = buf[i + 3]
                    if da == 0:
                        buf[i] = cr
                        buf[i + 1] = cg
                        buf[i + 2] = cb
                        buf[i + 3] = sa
                    else:
                        fa = 255 - sa
                        oa = sa + (da * fa) // 255
                        buf[i] = (cr * sa + buf[i] * da * fa // 255) // oa
                        buf[i + 1] = (cg * sa + buf[i + 1] * da * fa // 255) // oa
                        buf[i + 2] = (cb * sa + buf[i + 2] * da * fa // 255) // oa
                        buf[i + 3] = oa

    def _render_rgba(self):
        """Рисует все штрихи в RGBA-буфер (прозрачный фон) для сохранения в PNG."""
        w, h = self.vw, self.vh
        buf = bytearray(w * h * 4)
        for st in self.strokes:
            col = st["color"].lstrip("#")
            cr = int(col[0:2], 16)
            cg = int(col[2:4], 16)
            cb = int(col[4:6], 16)
            r = max(0.5, st["width"] / 2.0)
            pts = st["pts"]
            if len(pts) == 1:
                segs = [(pts[0], pts[0])]
            else:
                segs = list(zip(pts, pts[1:]))
            for (x0, y0), (x1, y1) in segs:
                dist = math.hypot(x1 - x0, y1 - y0)
                steps = max(1, int(dist / max(0.5, r * 0.4)))
                for k in range(steps + 1):
                    t = k / steps
                    self._stamp(buf, w, h, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                                r, cr, cg, cb)
        return buf

    def save(self):
        if self.cur is not None:
            self._finish_stroke()
        if not self.strokes:
            self.toast("Нечего сохранять — сначала что-нибудь нарисуй")
            return
        self.toast("Сохраняю рисунок…", 10000)
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        try:
            buf = self._render_rgba()
            data = encode_png(self.vw, self.vh, buf, 4, level=6)
            folder = Path.home() / "Pictures"
            if not folder.is_dir():
                folder = Path.home()
            path = folder / time.strftime("screen_draw_%Y-%m-%d_%H-%M-%S.png")
            try:
                path.write_bytes(data)
            except OSError:
                path = Path(__file__).resolve().parent / path.name
                path.write_bytes(data)
            self.toast(f"Сохранено: {path}", 4500)
        except Exception as ex:
            self.toast(f"Не удалось сохранить: {ex}", 4000)

    # ------------------------------------------------------------------ режим «поверх окон» (F8)
    def _apply_exstyle(self, on):
        if not IS_WIN:
            return
        try:
            hwnd = int(self.root.wm_frame(), 16)
        except Exception:
            hwnd = 0
        if not hwnd:
            hwnd = _u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000
        ex = _get_exstyle(hwnd)
        if on:
            ex |= WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        else:
            # LAYERED тоже снимаем: иначе окно может остаться невидимым
            ex &= ~(WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_LAYERED)
        _set_exstyle(hwnd, ex)
        SWP = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
        _u.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP)

    def _poll_hotkeys(self):
        if IS_WIN:
            try:
                down = bool(_u.GetAsyncKeyState(0x77) & 0x8000)  # VK_F8
                if down and not self.f8_down:
                    self.toggle_passthrough()
                self.f8_down = down
            except Exception:
                pass
        self.root.after(40, self._poll_hotkeys)

    def toggle_passthrough(self):
        if not IS_WIN:
            return
        if self.passthrough:
            # возвращаемся к рисованию: прячем окно, заново снимаем экран, показываем
            self.root.withdraw()
            time.sleep(0.09)
            try:
                self.root.attributes("-transparentcolor", "")
            except Exception:
                pass
            self._apply_exstyle(False)
            self.passthrough = False
            self._refresh_bg()
            self.ui_visible = True
            self.canvas.itemconfigure("ui", state="normal")
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            self._apply_exstyle(False)
            self.root.lift()
            self.root.focus_force()
            self.root.after(50, self.root.focus_force)
            self.canvas.config(cursor=self._tool_cursor())
            self.toast("Режим рисования. F8 — закрепить рисунок поверх окон", 2200)
        else:
            self._finish_stroke()
            self.erasing = False
            self.canvas.delete("toast")
            try:
                self.root.attributes("-transparentcolor", MAGIC)
            except Exception:
                pass
            self.root.update_idletasks()
            self._apply_exstyle(True)
            self.root.attributes("-topmost", True)
            self.canvas.itemconfigure("ui", state="hidden")
            if self.bg_item is not None:
                self.canvas.itemconfigure(self.bg_item, state="hidden")
            self.passthrough = True
            self.toast("Рисунок закреплён поверх окон. Нажми F8, чтобы вернуться к рисованию", 3500)

    # ------------------------------------------------------------------ запуск/выход
    def close(self):
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self):
        self.root.mainloop()


def main():
    _init_dpi()
    app = App()
    app.run()


if __name__ == "__main__":
    main()
