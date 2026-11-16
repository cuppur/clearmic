"""ClearMic's redesigned desktop layout matching clearmic_v0_6_0.html."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import json
import logging
from math import isqrt, sin
from pathlib import Path
import re
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, ttk

from . import APP_NAME, __version__
from .motion import MotionController, mix_color
from .window_dpi import DEFAULT_SIZE, fit_window, frame_size, top_level_handle, window_display

DISPLAY_VERSION = __version__
CLOSING_MARKS = "，。！？；：、）》〉】」』〕）％…,.!?;:%)]}"
OPENING_MARKS = "（《〈【「『〔([{"
FONT_SIZES = {"small": 11, "body": 13, "action": 12, "section": 14, "brand": 18, "hero": 20, "metric": 12}

# Short labels keep five real processing modes readable inside segmented pills.
MODE_SHORT_NAMES = {
    "环境降噪": "环境降噪",
    "人声隔离": "人声隔离",
    "加强人声隔离": "加强隔离",
    "人声隔离 · FP32": "极净 FP32",
    "声纹复核（实验）": "声纹复核",
}
MODE_BRAND_TAGS = {
    "环境降噪": "环境降噪",
    "人声隔离": "声纹净音",
    "加强人声隔离": "极净会议",
    "人声隔离 · FP32": "极净会议",
    "声纹复核（实验）": "声纹复核",
}
MODE_HINTS = {
    "环境降噪": "多人讨论适用",
    "人声隔离": "单人会议推荐",
    "加强人声隔离": "嘈杂办公首选",
    "人声隔离 · FP32": "听感对比",
    "声纹复核（实验）": "抑制旁人漏音 · 实验",
}


def blend(fg: str, bg: str, alpha: float) -> str:
    """Composite a foreground color over a background color (Tk has no alpha)."""
    def channels(color):
        value = color[1:]
        return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))
    fr, fg_, fb = channels(fg)
    br, bg_, bb = channels(bg)
    return "#%02x%02x%02x" % (
        round(fr * alpha + br * (1 - alpha)),
        round(fg_ * alpha + bg_ * (1 - alpha)),
        round(fb * alpha + bb * (1 - alpha)),
    )


@dataclass(frozen=True)
class Palette:
    bg: str
    card: str
    subtle: str
    hover: str
    text: str
    dim: str
    muted: str
    hero: str
    hero_text: str
    hero_sub: str
    hero_border: str
    accent: str
    accent_hover: str
    accent_soft: str
    listen: str
    listen_soft: str
    listen_border: str
    emerald: str
    amber: str
    wave_idle: str
    wave_active: str
    border: str
    border_strong: str
    logo_bg1: str
    logo_bg2: str
    logo_fg: str


def _palette(*, window, card, subtle, hover, text, dim, muted,
             hero_a, hero_b, hero_text, hero_sub, hero_border,
             accent, accent_hover, listen, listen_border,
             emerald, amber, wave_idle, wave_active,
             logo_bg1, logo_bg2, logo_fg,
             border_rgba, border_strong_rgba, accent_soft_rgba,
             listen_soft_rgba):
    """Resolve every token to a solid hex color Tk can actually render."""
    hero = blend(hero_a, hero_b, .5)
    return Palette(
        bg=window,
        card=card,
        subtle=subtle,
        hover=hover,
        text=text,
        dim=dim,
        muted=muted,
        hero=hero,
        hero_text=hero_text,
        hero_sub=hero_sub,
        hero_border=blend(hero_border, window, .28),
        accent=accent,
        accent_hover=accent_hover,
        accent_soft=blend(accent, card, .12),
        listen=listen,
        listen_soft=blend(listen, card, .12),
        listen_border=blend(listen, card, .36),
        emerald=emerald,
        amber=amber,
        wave_idle=wave_idle,
        wave_active=wave_active,
        border=blend(border_rgba, card, .10),
        border_strong=blend(border_strong_rgba, card, .20),
        logo_bg1=logo_bg1,
        logo_bg2=logo_bg2,
        logo_fg=logo_fg,
    )


PALETTES = {
    "light": _palette(
        window="#eae6df", card="#f5f2ec", subtle="#e4dfd5", hover="#d8d2c6",
        text="#1e2a24", dim="#48564e", muted="#6c7971",
        hero_a="#dce8e1", hero_b="#d0e1d7", hero_text="#153a2e", hero_sub="#3b5e51",
        hero_border="#246a53",
        accent="#246a53", accent_hover="#1b5240", listen="#246a53", listen_border="#246a53",
        emerald="#1f8a5b", amber="#d97706", wave_idle="#246a53", wave_active="#1f8a5b",
        logo_bg1="#246a53", logo_bg2="#1b5240", logo_fg="#e7f4ee",
        border_rgba="#2c352d", border_strong_rgba="#2c352d",
        accent_soft_rgba="#246a53", listen_soft_rgba="#246a53",
    ),
    "dark": _palette(
        window="#181b1e", card="#212529", subtle="#2b3035", hover="#343a40",
        text="#eceff1", dim="#bcc4cc", muted="#8b949e",
        hero_a="#222a27", hero_b="#1c2622", hero_text="#eaf4ef", hero_sub="#a8c2b7",
        hero_border="#3da87e",
        accent="#3da87e", accent_hover="#2f926b", listen="#4cc395", listen_border="#4cc395",
        emerald="#4cc395", amber="#f59e0b", wave_idle="#4cc395", wave_active="#4cc395",
        logo_bg1="#2b7a5f", logo_bg2="#1f5c47", logo_fg="#e7f4ee",
        border_rgba="#ffffff", border_strong_rgba="#ffffff",
        accent_soft_rgba="#3da87e", listen_soft_rgba="#4cc395",
    ),
}


def wrap_text(text, font, width):
    """Break Chinese text at characters, retaining punctuation with its word."""
    lines = []
    for paragraph in text.split("\n"):
        paragraph = re.sub(rf" +(?=[{re.escape(CLOSING_MARKS)}])", "", paragraph)
        tokens = []
        for token in re.findall(r"[A-Za-z0-9]+(?:[./_-][A-Za-z0-9]+)*| +|.", paragraph):
            if tokens and (token[0] in CLOSING_MARKS or tokens[-1][-1] in OPENING_MARKS):
                tokens[-1] += token
            else:
                tokens.append(token)
        rows = [[]]
        for token in tokens:
            row = rows[-1]
            if row and not token.isspace() and font.measure("".join(row) + token) > width:
                boundary = next((i + 1 for i in reversed(range(len(row) - 1))
                                 if row[i].rstrip().endswith(("，", "；", "。", "·"))
                                 and font.measure("".join(row[:i + 1])) >= width / 2
                                 and font.measure("".join(row[i + 1:]) + token) <= width), len(row))
                rows.append(row[boundary:])
                del row[boundary:]
                row = rows[-1]
            if row or not token.isspace():
                row.append(token)
        if len(rows) > 1 and len("".join(rows[-1]).strip()) <= 4:
            previous, last = rows[-2:]
            split = next((i + 1 for i in reversed(range(len(previous) - 1))
                          if previous[i].rstrip().endswith(("，", "、", "；", "。"))), None)
            if split and font.measure("".join(previous[split:] + last).strip()) <= width:
                last[:0] = previous[split:]
                del previous[split:]
            else:
                while (len(previous) > 1 and len("".join(last).strip()) < 5
                       and font.measure("".join(previous[-1:] + last).strip()) <= width):
                    last.insert(0, previous.pop())
        lines.extend("".join(row).strip() for row in rows)
    return lines


class FlowLabel(tk.Label):
    """Width-aware text with a bounded footprint and access to full details."""

    def __init__(self, parent, *, source, font, lines, chars=None, **kwargs):
        # `width` is counted in characters; width=1 collapses to a sliver, so a
        # caller may pin the wrap column with `chars` instead.
        super().__init__(parent, font=font, width=chars or 1, height=lines or 1, padx=0, pady=0, bd=0,
                         anchor="nw", justify="left", **kwargs)
        self.source = source
        self.font = font
        self.lines = lines
        self.pending = None
        self.overflow = False
        self.last_width = 0
        self.trace = source.trace_add("write", self.schedule)
        self.bind("<Configure>", self.width_changed)
        self.bind("<Button-1>", self.details)
        self.bind("<Return>", self.details)

    def schedule(self, *_):
        if self.pending is None:
            self.pending = self.after_idle(self.reflow)

    def width_changed(self, event):
        if event.width != self.last_width:
            self.last_width = event.width
            self.schedule()

    def reflow(self):
        self.pending = None
        width = self.winfo_width()
        if width <= 1:
            return
        text = self.source.get()
        lines = wrap_text(text, self.font, width)
        self.overflow = ((self.lines is not None and len(lines) > self.lines)
                         or any(self.font.measure(line) > width for line in lines))
        visible = "\n".join(lines)
        if self.overflow:
            first_sentence = text.partition("。")[0]
            brief = first_sentence + "…"
            visible = brief if font_fits(self.font, brief, width) else "查看完整信息…"
        height = 1 if self.overflow else len(lines)
        if self.cget("text") != visible or int(self.cget("height")) != height:
            self.configure(text=visible, height=height,
                           cursor="hand2" if self.overflow else "", takefocus=self.overflow)

    def details(self, _=None):
        if self.overflow:
            messagebox.showinfo("详细信息", self.source.get(), parent=self.winfo_toplevel())

    def destroy(self):
        self.source.trace_remove("write", self.trace)
        if self.pending is not None:
            self.after_cancel(self.pending)
        super().destroy()


def font_fits(font, text, width):
    return "\n" not in text and font.measure(text) <= width


def rounded_points(x, y, right, bottom, radius):
    r = min(radius, (right - x) / 2, (bottom - y) / 2)
    k = 0.55228475 * r
    return (x + r, y,
            x + r, y, right - r, y, right - r, y,
            right - r + k, y, right, y + r - k, right, y + r,
            right, y + r, right, bottom - r, right, bottom - r,
            right, bottom - r + k, right - r + k, bottom, right - r, bottom,
            right - r, bottom, x + r, bottom, x + r, bottom,
            x + r - k, bottom, x, bottom - r + k, x, bottom - r,
            x, bottom - r, x, y + r, x, y + r,
            x, y + r - k, x + r - k, y, x + r, y)


def paint_rounded_image(image, radius, fill, stroke=None, border=0):
    def fill_rows(offset, color):
        width, height = image.width() - 2 * offset, image.height() - 2 * offset
        r = max(0, min(radius - offset, width // 2, height // 2))
        for y in range(height):
            dy = max(r - y - 1, y - (height - r), 0)
            inset = r - isqrt(r * r - dy * dy)
            image.put(color, to=(offset + inset, offset + y, offset + width - inset, offset + y + 1))

    image.blank()
    fill_rows(0, stroke or fill)
    if stroke:
        fill_rows(border, fill)


class LevelMeter(tk.Canvas):
    """Gradient level meter with peak hold and a moving highlight."""

    def __init__(self, parent, palette, height):
        super().__init__(parent, bg=parent.cget("bg"), height=height, bd=0, highlightthickness=0)
        self.palette = palette
        self.level = self.target = self.peak_level = 0.0
        self.peak_until = 0.0
        self.timer = None
        self.last_tick = time.monotonic()
        self.phase = 0.0
        self.track = self.create_polygon(0, 0, 0, 0, smooth="raw", fill=palette.subtle, outline="")
        self.bar = self.create_polygon(0, 0, 0, 0, smooth="raw", fill=palette.emerald, outline="")
        self.peak = self.create_line(0, 0, 0, 0, fill="#ffffff", width=2, state="hidden")
        self.shine = self.create_rectangle(0, 0, 0, 0, fill="#ffffff", outline="", state="hidden")
        self.bind("<Configure>", lambda _: self.draw())

    def draw(self):
        width, height = self.winfo_width(), self.winfo_height()
        self.coords(self.track, *rounded_points(0, 0, width, height, height / 2))
        self.itemconfigure(self.bar, state="normal" if self.level else "hidden")
        if self.level:
            bar_width = max(height, width * self.level / 60)
            self.coords(self.bar, *rounded_points(0, 0, bar_width, height, height / 2))
            self.itemconfigure(self.bar, fill=self.bar_color())
            band = max(6, width * .07)
            x = self.phase * (bar_width + band) - band
            if x < bar_width:
                self.itemconfigure(self.shine, state="normal")
                self.coords(self.shine, max(0, x), 0, min(bar_width, x + band), height)
                self.itemconfigure(self.shine, fill=blend("#ffffff", self.bar_color(), .55))
            else:
                self.itemconfigure(self.shine, state="hidden")
        else:
            self.itemconfigure(self.shine, state="hidden")
        self.itemconfigure(self.peak, state="normal" if self.peak_level > 0 else "hidden")
        if self.peak_level > 0:
            position = max(1, min(width - 1, width * self.peak_level / 60))
            self.coords(self.peak, position, 0, position, height)

    def bar_color(self):
        p = self.palette
        ratio = self.level / 60
        if ratio < 0.45:
            return p.emerald
        if ratio < 0.80:
            return mix_color(p.emerald, "#facc15", (ratio - 0.45) / 0.35)
        return mix_color("#facc15", "#f97316", (ratio - 0.80) / 0.20)

    def set_level(self, level):
        self.set_target(level, animate=False)

    def set_target(self, level, *, animate=True, reset=False):
        self.target = max(0.0, min(60.0, level))
        if reset:
            self.stop_animation()
            self.level = self.target = self.peak_level = 0.0
            self.draw()
            return
        now = time.monotonic()
        if self.target >= self.peak_level:
            self.peak_level = self.target
            self.peak_until = now + .75
        if not animate:
            self.stop_animation()
            self.level = self.target
            self.peak_level = self.target
            self.draw()
        elif self.timer is None:
            self.last_tick = now
            self.tick()

    def tick(self):
        self.timer = None
        now = time.monotonic()
        delta = min(.1, max(.001, now - self.last_tick))
        self.last_tick = now
        duration = .045 if self.target > self.level else .24
        self.level += (self.target - self.level) * min(1, delta / duration)
        if abs(self.target - self.level) < .05:
            self.level = self.target
        if now > self.peak_until:
            self.peak_level = max(self.level, self.peak_level - delta * 22)
        self.phase = (self.phase + delta * .55) % 1.0
        self.draw()
        moving = self.level != self.target or self.peak_level > self.level + .05
        if moving:
            self.timer = self.after(16, self.tick)

    def stop_animation(self):
        if self.timer is not None:
            try:
                self.after_cancel(self.timer)
            except tk.TclError:
                pass
            self.timer = None

    def destroy(self):
        self.stop_animation()
        super().destroy()


class WaveCanvas(tk.Canvas):
    """Mini bar-wave animation for the hero card."""

    def __init__(self, parent, width, height, palette):
        super().__init__(parent, bg=palette.hero, width=width, height=height, bd=0, highlightthickness=0)
        self.palette = palette
        self.phase = 0.0
        self.active = False
        self.timer = None
        self.bars = []
        bar_w = 3
        gap = 3
        for i in range(14):
            x = i * (bar_w + gap) + 2
            bar = self.create_rectangle(x, height // 2, x + bar_w, height // 2,
                                        fill=palette.wave_idle, outline="")
            self.bars.append((bar, x, bar_w))

    def set_active(self, active):
        self.active = bool(active)

    def start(self):
        if self.timer is None:
            self.tick()

    def stop(self):
        if self.timer is not None:
            try:
                self.after_cancel(self.timer)
            except tk.TclError:
                pass
            self.timer = None

    def tick(self):
        self.timer = None
        height = self.winfo_height()
        if height <= 1:
            self.timer = self.after(33, self.tick)
            return
        p = self.palette
        color = p.wave_active if self.active else p.wave_idle
        for i, (bar, x, bar_w) in enumerate(self.bars):
            if self.active:
                amp = 5 + abs(sin(self.phase + i * 0.55)) * 18
            else:
                # Idle state keeps a gentle breathing rhythm instead of a flat line.
                amp = 3 + abs(sin(self.phase * 0.5 + i * 0.42)) * 7
            y = (height - amp) / 2
            self.coords(bar, x, y, x + bar_w, y + amp)
            self.itemconfigure(bar, fill=color)
        self.phase += 0.16 if self.active else 0.05
        self.timer = self.after(33, self.tick)

    def destroy(self):
        self.stop()
        super().destroy()


class ActionButton(ttk.Button):
    def cget(self, key):
        if key == "state":
            return "disabled" if self.instate(("disabled",)) else "normal"
        return super().cget(key)


class DesktopUI:
    """Tk controls redesigned to match clearmic_v0_6_0.html."""

    def initialize_desktop(self, appearance_path, modes):
        self.appearance_path = appearance_path
        self.theme = self.load_theme()
        self.palette = PALETTES[self.theme]
        self.title(f"{APP_NAME} · 会议语音净化 v{DISPLAY_VERSION}")
        self.configure(bg=self.palette.bg)
        self.display = window_display()
        self.ui_scale, minimum, outer_size = fit_window(*self.display)
        self.layout_options = []
        self.pixel_options = []
        self.flow_labels = []
        self.button_specs = []
        self.button_faces = {}
        self.button_styles = {}
        self.combo_skins = {}
        self.style_serial = 0
        self.panel_surfaces = []
        self.motion = MotionController(self)
        self.activity_mix = 0.0
        self.diagnostics_window = None
        self.modes = tuple(modes)
        self.selected_scenario = "self"
        self.sim_active = False
        self.sim_timer = None
        self.drawer_open = False
        families = tkfont.families(self)
        section_family = next((family for family in ("Noto Sans SC SemiBold", "Noto Sans SC Medium")
                               if family in families), "Microsoft YaHei UI")
        self.fonts = {}
        for key, size in FONT_SIZES.items():
            family = "Consolas" if key == "metric" else section_family if key == "section" else "Microsoft YaHei UI"
            bold = key in ("brand", "hero", "action") or (key == "section" and family == "Microsoft YaHei UI")
            self.fonts[key] = tkfont.Font(root=self, family=family, size=-self.px(size),
                                          weight="bold" if bold else "normal")
        ttk.Style(self).theme_use("clam")
        self.build_desktop(self.modes)
        self.style_desktop()
        dpi, (left, top, right, bottom) = self.display
        width, height = self.client_size(outer_size, dpi)
        self.set_content_size(minimum, dpi)
        self.last_outer_size = outer_size
        self.logical_size = DEFAULT_SIZE
        x = left + (right - left - outer_size[0]) // 2
        y = top + (bottom - top - outer_size[1]) // 2
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.titlebar_timer = None
        self.focus_timer = None
        self.bind("<Map>", self.schedule_titlebar, add="+")
        self.bind("<FocusIn>", self.schedule_reveal_focus, add="+")
        self.display_timer = self.after(160, self.check_display)

    # ------------------------------------------------------------------ theme

    def style_titlebar(self):
        """Use the Windows title bar's supported dark appearance when available."""
        import ctypes
        from ctypes import wintypes
        if self.titlebar_timer is not None:
            self.after_cancel(self.titlebar_timer)
        self.titlebar_timer = None
        try:
            hwnd = top_level_handle(self)
            setter = ctypes.windll.dwmapi.DwmSetWindowAttribute
            setter.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
            setter.restype = ctypes.c_long
            dark = ctypes.c_int(self.theme == "dark")
            result = setter(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
            if result:
                result = setter(hwnd, 19, ctypes.byref(dark), ctypes.sizeof(dark))
            logging.debug("DWM dark-title HRESULT=%s", result)
            for attribute, color in ((34, self.palette.border_strong), (35, self.palette.bg), (36, self.palette.text)):
                red, green, blue = (int(color[index:index + 2], 16) for index in (1, 3, 5))
                value = wintypes.DWORD(red | green << 8 | blue << 16)
                result = setter(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
                logging.debug("DWM title attribute %s HRESULT=%s", attribute, result)
        except (AttributeError, OSError):
            logging.debug("Window title bar appearance is unavailable", exc_info=True)

    def schedule_titlebar(self, event):
        if event.widget is not self:
            return
        if self.titlebar_timer is not None:
            self.after_cancel(self.titlebar_timer)
        self.titlebar_timer = self.after(80, self.style_titlebar)

    def load_theme(self):
        try:
            config = json.loads(self.appearance_path.read_text(encoding="utf-8"))
            if isinstance(config, dict) and config.get("theme") in PALETTES:
                return config["theme"]
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            logging.warning("Could not read appearance settings", exc_info=True)
        return "dark"

    def toggle_theme(self):
        from .routing import atomic_json

        self.theme = "dark" if self.theme == "light" else "light"
        self.palette = PALETTES[self.theme]
        try:
            atomic_json(self.appearance_path, {"theme": self.theme})
        except OSError:
            logging.warning("Could not save appearance settings", exc_info=True)
        self.rebuild_desktop()
        self.style_titlebar()
        if self.diagnostics_window is not None:
            self.diagnostics_window.destroy()
            self.diagnostics_window = None
        self.sync_controls()

    def theme_caption(self):
        return "切换浅色主题" if self.theme == "light" else "切换深色主题"

    def rebuild_desktop(self):
        """Recreate the widget tree so every surface picks up the new palette."""
        self.destroy_content()
        self.build_desktop(self.modes)
        self.style_desktop()
        self.paint_desktop()

    def destroy_content(self):
        for widget in (getattr(self, "content", None), getattr(self, "viewport", None),
                       getattr(self, "scrollbar", None)):
            if widget is not None:
                try:
                    widget.destroy()
                except tk.TclError:
                    pass
        self.content = self.viewport = self.scrollbar = None
        self.panel_surfaces.clear()
        self.button_specs.clear()
        self.button_faces.clear()
        self.button_styles.clear()
        self.combo_skins.clear()
        self.flow_labels.clear()
        self.layout_options.clear()
        self.pixel_options.clear()
        self.compact_layout = None

    # ----------------------------------------------------------------- window

    def check_display(self):
        import win32con
        import win32gui

        if self.closed:
            return
        self.animate_activity()
        if self.state() in ("normal", "zoomed") and self.winfo_ismapped():
            hwnd = top_level_handle(self)
            display = window_display(hwnd)
            x, y, right, bottom = win32gui.GetWindowRect(hwnd)
            outer_size = (right - x, bottom - y)
            if display != self.display:
                old_dpi, old_work = self.display
                dpi, work = display
                self.display = display
                same_capacity = (old_work[2] - old_work[0], old_work[3] - old_work[1]) == (
                    work[2] - work[0], work[3] - work[1])
                if dpi != old_dpi or not same_capacity:
                    scale, minimum, fitted = fit_window(dpi, work, self.logical_size)
                    if scale != self.ui_scale:
                        self.ui_scale = scale
                        self.scale_desktop()
                    self.set_content_size(minimum, dpi)
                    if self.state() == "normal":
                        width, height = self.client_size(fitted, dpi)
                        self.geometry(f"{width}x{height}")
                        left, top, right, bottom = work
                        x = min(max(x, left), right - fitted[0])
                        y = min(max(y, top), bottom - fitted[1])
                        win32gui.SetWindowPos(hwnd, 0, x, y, 0, 0,
                                              win32con.SWP_NOSIZE | win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)
                    self.last_outer_size = fitted
            elif self.state() == "normal" and outer_size != self.last_outer_size:
                self.last_outer_size = outer_size
                self.logical_size = tuple(round(length / self.ui_scale) for length in outer_size)
        self.display_timer = self.after(160, self.check_display)

    def stop_desktop_timers(self):
        self.after_cancel(self.display_timer)
        if self.titlebar_timer is not None:
            self.after_cancel(self.titlebar_timer)
            self.titlebar_timer = None
        if self.focus_timer is not None:
            self.after_cancel(self.focus_timer)
            self.focus_timer = None
        self.motion.close()
        for meter in (getattr(self, "in_meter", None), getattr(self, "out_meter", None)):
            if meter is not None:
                meter.stop_animation()
        if getattr(self, "hero_wave", None) is not None:
            self.hero_wave.stop()
        self.stop_simulation()
        if getattr(self, "meter_animation", None) is not None:
            self.after_cancel(self.meter_animation)
            self.meter_animation = None

    @staticmethod
    def client_size(outer, dpi):
        return tuple(max(1, length - border) for length, border in zip(outer, frame_size(dpi)))

    def set_content_size(self, minimum, dpi):
        width, height = self.client_size(minimum, dpi)
        self.minsize(width, height)
        self.viewport.configure(yscrollincrement=max(1, self.px(24)))

    def px(self, value):
        return round(value * self.ui_scale)

    def scaled_options(self, options):
        return {key: tuple(self.px(v) for v in value) if isinstance(value, tuple) else self.px(value)
                for key, value in options.items()}

    def place_widget(self, widget, manager="pack", *, spacing=None, **options):
        place = getattr(widget, manager)
        if spacing:
            self.layout_options.append((widget, manager, spacing))
            options.update(self.scaled_options(spacing))
        place(**options)
        return widget

    def set_pixels(self, widget, **options):
        self.pixel_options.append((widget, options))
        widget.configure(**self.scaled_options(options))

    def scale_desktop(self):
        for key, size in FONT_SIZES.items():
            self.fonts[key].configure(size=-self.px(size))
        for widget, options in self.pixel_options:
            if widget.winfo_exists():
                widget.configure(**self.scaled_options(options))
        for widget, manager, options in self.layout_options:
            if widget.winfo_exists() and widget.winfo_manager() == manager:
                getattr(widget, manager + "_configure")(**self.scaled_options(options))
        if self.diagnostics_window is not None:
            self.diagnostics_window.minsize(self.px(320), self.px(120))
        self.style_desktop()
        self.paint_desktop()
        self.compact_layout = None
        self.arrange_cards(self.viewport.winfo_width())
        for label in self.flow_labels:
            if label.winfo_exists():
                label.schedule()

    # --------------------------------------------------------------- controls

    def style_desktop(self):
        p = self.palette
        style = ttk.Style(self)
        style.configure("ClearMic.Vertical.TScrollbar", background=p.subtle, troughcolor=p.bg,
                        bordercolor=p.bg, lightcolor=p.subtle, darkcolor=p.subtle,
                        arrowcolor=p.dim, arrowsize=self.px(10), borderwidth=0)
        style.map("ClearMic.Vertical.TScrollbar", background=[("active", p.hover)])
        self.scrollbar.configure(style="ClearMic.Vertical.TScrollbar")
        dropdown = {"background": p.card, "foreground": p.text, "selectBackground": p.hover,
                    "selectForeground": p.text, "font": self.fonts["body"]}
        for option, value in dropdown.items():
            self.option_add(f"*TCombobox*Listbox.{option}", value)
        for combo in (self.input_combo, self.output_combo, self.latency_combo):
            combo.configure(style=self.paint_combo_skin(style, p.subtle))
            listbox = f"{combo}.popdown.f.l"
            if self.tk.call("winfo", "exists", listbox):
                for option, value in dropdown.items():
                    self.tk.call(listbox, "configure", f"-{option.lower()}", value)

    def paint_combo_skin(self, style, surface):
        p = self.palette
        radius, height, arrow_width, line = (self.px(v) for v in (9, 40, 34, 1))
        key = (radius, height, arrow_width, line, self.px(12), self.theme, surface)
        if key in self.combo_skins:
            return self.combo_skins[key][0]
        self.style_serial += 1
        prefix = f"ClearMic{self.style_serial}"
        name = f"{prefix}.TCombobox"
        field, arrow = f"{prefix}.field", f"{prefix}.downarrow"
        faces = []
        for index, (fill, stroke) in enumerate(((p.card, p.border_strong), (p.hover, p.border_strong),
                                                (p.card, p.accent), (p.card, p.border_strong))):
            face = tk.PhotoImage(master=self, width=2 * radius + 2, height=height)
            paint_rounded_image(face, radius, fill, stroke, self.px(2) if index == 2 else line)
            faces.append(face)
        default, hover, focus, disabled = faces
        style.element_create(field, "image", default, ("disabled", disabled), ("pressed", focus),
                             ("focus", focus), ("active", hover), border=radius, padding=0, sticky="nsew")
        chevron = tk.PhotoImage(master=self, width=arrow_width, height=height)
        span, center = self.px(5), self.px(12)
        for offset in range(-span, span + 1):
            x = center + offset
            y = height // 2 + span // 2 - abs(offset)
            chevron.put(p.dim, to=(x, y, x + line, y + line))
        style.element_create(arrow, "image", chevron, sticky="")
        layout = (field, {"sticky": "nsew", "children": [
            (arrow, {"side": "right", "sticky": ""}),
            ("Combobox.padding", {"sticky": "nsew", "children": [("Combobox.textarea", {"sticky": "nsew"})]}),
        ]})
        style.layout(name, [("background", {"sticky": "nsew", "children": [layout]})])
        style.configure(name, background=surface, padding=(self.px(12), 0, 0, 0), font=self.fonts["body"],
                        foreground=p.text, selectbackground=p.hover, selectforeground=p.text)
        style.map(name, foreground=[("disabled", p.muted)],
                  background=[("disabled", surface), ("active", surface), ("pressed", surface)])
        self.combo_skins[key] = name, faces, chevron
        return name

    def combobox(self, parent, **options):
        combo = ttk.Combobox(parent, state="readonly", **options)
        combo.bind("<Enter>", lambda _: combo.state(["active"]), add="+")
        combo.bind("<Leave>", lambda _: combo.state(["!active"]), add="+")
        return combo

    def paint_desktop(self):
        for surface, fill, radius, stroke in self.panel_surfaces:
            self.paint_panel(surface, fill, radius, stroke)
        self.paint_buttons()
        self.paint_logo()
        for meter in (getattr(self, "in_meter", None), getattr(self, "out_meter", None)):
            if meter is not None:
                meter.itemconfigure(meter.track, fill=self.palette.subtle)

    def label(self, parent, text="", font="body", *, color=None, **options):
        return tk.Label(parent, text=text, font=self.fonts[font], fg=color or self.palette.text,
                        bg=parent.cget("bg"), anchor="w", padx=0, pady=0, bd=0, **options)

    def flow(self, parent, source, lines, *, font="body", color=None, chars=None):
        label = FlowLabel(parent, source=source, font=self.fonts[font], lines=lines, chars=chars,
                          fg=color or self.palette.dim, bg=parent.cget("bg"))
        self.flow_labels.append(label)
        return label

    def button(self, parent, caption, command, variant="normal", *, width=None):
        button = ActionButton(parent, text=caption, command=command, compound="center", width=0, padding=0,
                              cursor="hand2", takefocus=True)
        spec = (button, variant, caption, width)
        self.button_specs.append(spec)
        self.paint_button(*spec)
        for event, hovered in (("<Enter>", True), ("<Leave>", False)):
            button.bind(event, lambda _, hovered=hovered: self.hover_button(spec, hovered), add="+")
        for event in ("<FocusIn>", "<FocusOut>"):
            button.bind(event, lambda _: self.paint_button(*spec), add="+")
        return button

    def hover_button(self, spec, hovered):
        button = spec[0]
        button.hovered = hovered

        def update(value):
            if button.winfo_exists():
                button.hover_mix = value
                self.paint_button(*spec)

        self.motion.tween(("hover", str(button)), 140, update,
                          start=getattr(button, "hover_mix", 0.0), end=float(hovered))

    def button_style(self, surface, foreground):
        key = (surface, foreground)
        if key not in self.button_styles:
            self.style_serial += 1
            name = f"ClearAction{self.style_serial}.TButton"
            style = ttk.Style(self)
            label = ("Button.label", {"sticky": "nsew"})
            style.layout(name, [("background", {"sticky": "nsew", "children": [label]})])
            style.configure(name, background=surface, foreground=foreground, font=self.fonts["action"])
            style.map(name, background=[("disabled", surface), ("active", surface), ("pressed", surface)],
                      foreground=[("disabled", foreground), ("active", foreground), ("pressed", foreground)])
            self.button_styles[key] = name
        return self.button_styles[key]

    def paint_button(self, button, variant, caption, width):
        p = self.palette
        hovered = round(getattr(button, "hover_mix", 0.0) * 10) / 10
        if variant == "hero" and button.cget("text") != caption:
            variant = "stop"
        if button.cget("state") == "disabled":
            bg, fg, border = p.card, p.muted, p.border_strong
        elif variant == "hero":
            bg, fg, border = mix_color(p.accent, p.accent_hover, hovered), "#ffffff", None
        elif variant == "stop":
            bg, fg, border = mix_color("#10b981", "#059669", hovered), "#ffffff", None
        elif variant == "primary":
            bg, fg, border = mix_color(p.listen, p.accent, hovered), "#ffffff", None
        elif variant == "pause":
            bg, fg, border = mix_color(p.subtle, p.hover, hovered), p.text, p.border_strong
        elif variant == "tab":
            selected = button is self.tab_buttons.get(self.selected_tab)
            bg, fg, border = (p.card, p.accent, None) if selected else (mix_color(p.subtle, p.hover, hovered), p.dim, None)
        elif variant == "mode":
            selected = self.quality_var.get() == getattr(button, "mode_name", None)
            bg, fg, border = (p.card, p.accent, None) if selected else (p.subtle, p.dim, None)
        elif variant == "scenario":
            selected = self.selected_scenario == getattr(button, "scene_name", None)
            bg, fg, border = ((p.listen_soft, p.listen, p.listen_border) if selected
                              else (mix_color(p.card, p.hover, hovered), p.dim, p.border))
        elif variant == "ab":
            original = getattr(getattr(self, "live", None), "monitor_original", None)
            raw = bool(original is not None and original.is_set())
            selected = bool(getattr(self, "monitoring", False)) and ((button is getattr(self, "raw_btn", None)) == raw)
            bg, fg, border = (p.hover, p.text, p.accent) if selected else (mix_color(p.card, p.hover, hovered), p.dim, mix_color(p.border, p.accent, hovered))
        elif variant == "pill":
            bg, fg, border = mix_color(p.card, p.hover, hovered), p.text, p.border
        elif variant == "listen":
            if getattr(button, "listen_active", False):
                bg, fg, border = p.amber, "#0f172a", p.amber
            else:
                bg, fg, border = p.listen_soft, p.listen, p.listen_border
        elif variant == "link":
            bg, fg, border = mix_color(p.card, p.listen_soft, hovered), p.listen, None
        else:
            bg, fg, border = mix_color(p.card, p.hover, hovered), p.text, p.border_strong
        focused = button.cget("state") != "disabled" and self.tk.call("focus") == str(button)
        if focused:
            border = p.accent if variant not in ("hero", "primary", "stop", "listen") else "#ffffff"
        font = self.fonts["action"]
        width = max(self.px(width or 0), font.measure(button.cget("text")) + self.px(24))
        height = self.px({"hero": 40, "stop": 40, "primary": 34, "pause": 32, "tab": 28,
                          "ab": 28, "pill": 30, "listen": 32, "mode": 28, "scenario": 26}.get(variant, 32))
        radius, stroke = self.px(7 if variant in ("tab", "ab", "mode") else 9), self.px(2 if focused else 1)
        key = (width, height, radius, stroke, bg, border)
        if key not in self.button_faces:
            face = tk.PhotoImage(master=self, width=width, height=height)
            paint_rounded_image(face, radius, bg, border, stroke)
            self.button_faces[key] = face
        face = self.button_faces[key]
        button.configure(style=self.button_style(button.master.cget("bg"), fg), image=(face, "disabled", face))

    def paint_buttons(self):
        for spec in self.button_specs:
            if spec[0].winfo_exists():
                self.paint_button(*spec)

    def panel(self, parent, hero=False):
        return self.rounded_container(parent, "hero" if hero else "card", 12, 16, 14, "border")

    def rounded_container(self, parent, fill, radius, pad_x, pad_y, stroke=None):
        p = self.palette
        bg = parent.cget("bg")
        outer = tk.Frame(parent, bg=bg)
        surface = tk.Canvas(outer, bg=bg, bd=0, highlightthickness=0)
        surface.place(relwidth=1, relheight=1)
        spec = (surface, fill, radius, stroke)
        self.panel_surfaces.append(spec)
        surface.bind("<Configure>", lambda _: self.paint_panel(*spec))
        body = tk.Frame(outer, bg=getattr(p, fill))
        self.place_widget(body, fill="both", expand=True, spacing={"padx": pad_x, "pady": pad_y})
        return outer, body

    def paint_panel(self, surface, fill, radius, stroke):
        p = self.palette
        width, height = surface.winfo_width(), surface.winfo_height()
        if width <= 1 or height <= 1:
            return
        line = self.px(1)
        inset = line / 2 if stroke else 0
        surface.delete("surface")
        outline = getattr(p, stroke) if stroke else ""
        if surface is getattr(self, "hero_surface", None) and self.activity_mix:
            outline = mix_color(p.border, p.accent, self.activity_mix)
        surface.create_polygon(*rounded_points(inset, inset, width - inset, height - inset, self.px(radius)),
                               smooth="raw", fill=getattr(p, fill), outline=outline,
                               width=line, tags="surface")

    def animate_activity(self):
        visible = bool(self.winfo_ismapped())
        if not visible:
            for meter in (getattr(self, "in_meter", None), getattr(self, "out_meter", None)):
                if meter is not None:
                    meter.stop_animation()
            for button, *_ in self.button_specs:
                self.motion.cancel(("hover", str(button)))
        active = bool(visible and getattr(self, "live", None) and self.busy and not self.paused)
        if getattr(self, "hero_wave", None) is not None:
            self.hero_wave.set_active(active)
        level = .35 + .25 * (1 + sin(time.monotonic() * 2.2)) / 2 if active and self.motion.enabled else 0.0
        if level == self.activity_mix:
            return
        self.activity_mix = level
        for spec in self.panel_surfaces:
            if spec[0] is getattr(self, "hero_surface", None):
                self.paint_panel(*spec)
                break

    def paint_logo(self):
        icon = self.original_icon
        if icon:
            size = self.px(38)
            ratio = Fraction(size, icon.width()).limit_denominator(8)
            self.header_icon = icon.zoom(ratio.numerator).subsample(ratio.denominator)
            self.logo_label.configure(image=self.header_icon)

    def rule(self, parent, *, spacing):
        line = tk.Frame(parent, bg=self.palette.border)
        self.set_pixels(line, height=1)
        self.place_widget(line, fill="x", spacing=spacing)

    # ------------------------------------------------------------------ build

    def build_desktop(self, modes):
        p = self.palette
        pack = self.place_widget
        self.viewport = tk.Canvas(self, bg=p.bg, bd=0, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.viewport.yview)
        self.viewport.configure(yscrollcommand=self.update_scrollbar)
        self.viewport.pack(side="left", fill="both", expand=True)
        root = self.content = tk.Frame(self.viewport, bg=p.bg)
        self.content_window = self.viewport.create_window(0, 0, window=root, anchor="nw")
        self.viewport.bind("<Configure>", self.resize_viewport)
        root.bind("<Configure>", self.resize_content)
        self.bind_all("<MouseWheel>", self.scroll_desktop, add="+")
        root.columnconfigure(0, weight=1)
        self.compact_layout = None

        # The Windows frame already provides the title bar, its window buttons
        # and the app icon, so no simulated one is drawn here. Drawing a second
        # one would duplicate those controls and waste a band of vertical space.

        # ---- body -----------------------------------------------------------
        body = tk.Frame(root, bg=p.bg)
        pack(body, "grid", row=0, column=0, sticky="ew", spacing={"padx": 22, "pady": (17, 14)})
        body.columnconfigure(0, weight=1)

        # ---- header ---------------------------------------------------------
        header = tk.Frame(body, bg=p.bg)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)
        brand_cluster = tk.Frame(header, bg=p.bg)
        brand_cluster.grid(row=0, column=0, sticky="w")
        self.logo_label = self.label(brand_cluster)
        icon_path = Path(__file__).parent / "assets" / "muter.png"
        self.original_icon = tk.PhotoImage(file=icon_path) if icon_path.is_file() else None
        if self.original_icon:
            self.iconphoto(True, self.original_icon)
            self.paint_logo()
        self.logo_label.pack(side="left", padx=(0, self.px(10)))
        brand_text = tk.Frame(brand_cluster, bg=p.bg)
        brand_text.pack(side="left")
        brand_title = tk.Frame(brand_text, bg=p.bg)
        brand_title.pack(anchor="w")
        self.label(brand_title, APP_NAME, "brand").pack(side="left")
        self.brand_tag = tk.Label(brand_title, text="声纹净音", font=self.fonts["small"], fg=p.accent,
                                  bg=p.accent_soft, padx=self.px(7), pady=self.px(2), bd=0)
        self.brand_tag.pack(side="left", padx=self.px(7))
        self.label(brand_text, "本机实时人声隔离 · 会议低延迟净化", "small", color=p.muted).pack(
            anchor="w", pady=(self.px(3), 0))

        header_tools = tk.Frame(header, bg=p.bg)
        header_tools.grid(row=0, column=1, sticky="e")
        self.theme_btn = self.button(header_tools, "深色主题", self.toggle_theme, "pill", width=84)
        self.theme_btn.pack(side="left", padx=self.px(4))
        self.diag_btn = self.button(header_tools, "性能正常 · --", self.show_diagnostics, "pill", width=112)
        self.diag_btn.pack(side="left", padx=self.px(4))
        self.settings_btn = self.button(header_tools, "高级设置", self.toggle_settings, "pill", width=84)
        self.settings_btn.pack(side="left", padx=self.px(4))

        # ---- hero -----------------------------------------------------------
        shell, hero = self.panel(body, hero=True)
        self.hero_surface = self.panel_surfaces[-1][0]
        pack(shell, "grid", row=1, column=0, sticky="ew", spacing={"pady": (14, 12)})
        hero.columnconfigure(0, weight=1)
        hero_info = tk.Frame(hero, bg=p.hero)
        hero_info.grid(row=0, column=0, sticky="w")
        self.state_badge = self.label(hero_info, "●  正在准备", "action", color=p.emerald)
        self.state_badge.pack(anchor="w")
        hero_title_row = tk.Frame(hero_info, bg=p.hero)
        hero_title_row.pack(fill="x", pady=(self.px(9), 0))
        self.label(hero_title_row, "会议降噪", "hero", color=p.hero_text).pack(side="left")
        self.hero_status = tk.Label(hero_title_row, textvariable=self.status_var,
                                    font=self.fonts["body"], fg=p.hero_sub, bg=p.hero,
                                    anchor="w", bd=0, justify="left", wraplength=0)
        self.hero_status.pack(side="left", fill="x", expand=True, padx=(self.px(10), 0))
        hero_actions = tk.Frame(hero, bg=p.hero)
        hero_actions.grid(row=0, column=1, sticky="e", padx=(self.px(20), 0))
        self.hero_wave = WaveCanvas(hero_actions, self.px(88), self.px(30), p)
        self.hero_wave.pack(side="left")
        self.hero_wave.start()
        self.mute_btn = self.button(hero_actions, "暂停传声", self.toggle_mute, "pause", width=92)
        self.mute_btn.pack(side="left", padx=(self.px(12), 0))
        self.quick_btn = self.button(hero_actions, "开启会议降噪", self.toggle_conference, "hero", width=140)
        self.quick_btn.pack(side="left", padx=(self.px(10), 0))

        # ---- workspace ------------------------------------------------------
        core = self.core = tk.Frame(body, bg=p.bg)
        pack(core, "grid", row=2, column=0, sticky="ew", spacing={"pady": (0, 12)})
        core.columnconfigure(0, weight=57, uniform="cards")
        core.columnconfigure(1, weight=43, uniform="cards")
        left, mode = self.panel(core)
        right, monitor = self.panel(core)
        self.mode_card, self.monitor_card = left, right
        left.grid(row=0, column=0, sticky="nsew")
        right.grid(row=0, column=1, sticky="nsew")

        # mode card
        mode_head = tk.Frame(mode, bg=p.card)
        mode_head.pack(fill="x")
        self.section_heading(mode_head, "处理模式与声纹").pack(side="left")
        self.mode_tag = self.label(mode_head, "", "small", color=p.muted)
        self.mode_tag.pack(side="right")
        pill_slot, pill_body = self.rounded_container(mode, "subtle", 9, 4, 4)
        pill_slot.pack(fill="x", pady=(self.px(13), 0))
        self.mode_pill_buttons = []
        for mode_name in modes:
            caption = MODE_SHORT_NAMES.get(mode_name, mode_name)
            btn = self.button(pill_body, caption, lambda m=mode_name: self.select_mode(m), "mode",
                              width=max(0, self.fonts["action"].measure(caption) + self.px(20)))
            btn.mode_name = mode_name
            btn.pack(side="left", expand=True, fill="both")
            self.mode_pill_buttons.append((btn, mode_name))
        self.mode_desc = tk.Label(mode, textvariable=self.mode_hint, font=self.fonts["body"],
                               fg=p.dim, bg=p.card, anchor="w", bd=0, justify="left")
        self.mode_desc.pack(fill="x", pady=(self.px(10), 0))
        self.rule(mode, spacing={"pady": (self.px(23), self.px(13))})

        sample_box = tk.Frame(mode, bg=p.subtle)
        sample_box.pack(fill="x")
        self.set_pixels(sample_box, height=62)
        sample_meta = tk.Frame(sample_box, bg=p.subtle)
        sample_meta.place(relx=0.0, rely=0.5, anchor="w", x=self.px(12))
        self.voice_dot = tk.Canvas(sample_meta, width=self.px(8), height=self.px(8),
                                   bg=p.subtle, bd=0, highlightthickness=0)
        self.voice_dot.pack(side="left")
        self._draw_status_dot(self.voice_dot, p.emerald)
        voice_title = tk.Frame(sample_meta, bg=p.subtle)
        voice_title.pack(side="left", padx=(self.px(6), 0))
        self.voice_summary = tk.Label(voice_title, textvariable=self.voice_summary_var,
                                      font=self.fonts["action"], fg=p.text, bg=p.subtle,
                                      anchor="w", bd=0)
        self.voice_summary.pack(anchor="w")
        self.voice_detail = tk.Label(sample_meta, textvariable=self.voice_var,
                                     font=self.fonts["small"], fg=p.muted, bg=p.subtle,
                                     anchor="w", bd=0)
        self.voice_detail.pack(side="left", padx=(self.px(8), 0))
        sample_actions = tk.Frame(sample_box, bg=p.subtle)
        sample_actions.place(relx=1.0, rely=0.5, anchor="e", x=-self.px(12))
        self.voice_btn = self.button(sample_actions, "重录", self.enroll, width=54)
        self.voice_btn.pack(side="left")
        self.manage_btn = self.button(sample_actions, "管理", self.show_sample_menu, width=54)
        self.manage_btn.pack(side="left", padx=(self.px(7), 0))
        self.sample_menu = tk.Menu(sample_box, tearoff=False, font=self.fonts["body"], bg=p.card,
                                    fg=p.text, activebackground=p.hover, activeforeground=p.text,
                                    disabledforeground=p.muted, bd=0)
        self.sample_menu.add_command(label="导入声音 WAV", command=self.import_voice)
        self.sample_menu.add_command(label="清除声音样本", command=self.delete_voice)
        self.sample_menu.add_command(label="选段详情", command=self.voice_info)

        # monitor card
        monitor_head = tk.Frame(monitor, bg=p.card)
        monitor_head.pack(fill="x")
        head_left = tk.Frame(monitor_head, bg=p.card)
        head_left.pack(side="left", fill="x", expand=True)
        self.section_heading(head_left, "耳机实时试听", teal=True).pack(anchor="w")
        self.monitor_hint = tk.Label(head_left, textvariable=self.test_var, font=self.fonts["small"],
                                     fg=p.muted, bg=p.card, anchor="w", bd=0, justify="left")
        self.monitor_hint.pack(anchor="w", pady=(self.px(5), 0))
        self.test_btn = self.button(monitor_head, "开启实时试听", self.toggle_monitor, "listen", width=118)
        self.test_btn.pack(side="right")
        self.rule(monitor, spacing={"pady": (self.px(15), self.px(12))})
        level_heading = tk.Frame(monitor, bg=p.card)
        level_heading.pack(fill="x")
        self.label(level_heading, "音频电平监控", "action", color=p.text).pack(side="left")
        self.sim_btn = self.button(level_heading, "模拟说话测试", self.toggle_simulation, "link")
        self.sim_btn.pack(side="right")
        self.ab_row = tk.Frame(level_heading, bg=p.card)
        self.raw_btn = self.button(self.ab_row, "原声", lambda: self.monitor_choice(True), "ab", width=46)
        self.raw_btn.pack(side="left")
        self.clean_btn = self.button(self.ab_row, "降噪后", lambda: self.monitor_choice(False), "ab", width=56)
        self.clean_btn.pack(side="left", padx=(self.px(5), 0))
        scenario_row = tk.Frame(monitor, bg=p.card)
        scenario_row.pack(fill="x", pady=(self.px(10), 0))
        self.label(scenario_row, "测试场景:", "small", color=p.muted).pack(side="left")
        self.scenario_buttons = {}
        for scene, caption in (("self", "本人说话"), ("other", "旁人干扰"), ("both", "同时讲话")):
            btn = self.button(scenario_row, caption, lambda s=scene: self.select_scenario(s), "scenario")
            btn.scene_name = scene
            btn.pack(side="left", padx=(self.px(6), 0))
            self.scenario_buttons[scene] = btn
        self.level_panel = tk.Frame(monitor, bg=p.card)
        self.level_panel.pack(fill="x", pady=(self.px(12), 0))
        for title, attr, value in (("麦克风", "in_meter", self.input_level),
                                   ("处理输出", "out_meter", self.output_level)):
            line = tk.Frame(self.level_panel, bg=p.card)
            line.pack(fill="x", pady=(self.px(13), self.px(7)))
            self.label(line, title, "small", color=p.dim).pack(side="left")
            self.label(line, font="metric", color=p.dim, textvariable=value).pack(side="right")
            if attr == "in_meter":
                self.mic_name_label = self.label(line, "", "small", color=p.muted)
                self.mic_name_label.pack(side="left", padx=(self.px(6), 0))
            meter = LevelMeter(self.level_panel, p, self.px(9))
            self.set_pixels(meter, height=9)
            meter.pack(fill="x")
            setattr(self, attr, meter)
        scale = tk.Frame(self.level_panel, bg=p.card)
        scale.pack(fill="x")
        for text in ("-60", "-40", "-20", "-6", "0 dB"):
            self.label(scale, text, "small", color=p.muted).pack(
                side="left", expand=text != "-60")

        # ---- quick device bar ----------------------------------------------
        quick_bar = tk.Frame(body, bg=p.card)
        self.set_pixels(quick_bar, height=44)
        pack(quick_bar, "grid", row=3, column=0, sticky="ew", spacing={"pady": (0, 12)})
        quick_inner = tk.Frame(quick_bar, bg=p.card)
        quick_inner.place(relx=0.0, rely=0.5, anchor="w", x=self.px(12))
        self.quick_mic_label = self.label(quick_inner, "输入: —", "small", color=p.text)
        self.quick_mic_label.pack(side="left", padx=(0, self.px(14)))
        self.quick_out_label = self.label(quick_inner, "输出: —", "small", color=p.text)
        self.quick_out_label.pack(side="left")
        self.quick_expand_btn = self.button(quick_bar, "设备与 PTT 设置 ▾", self.toggle_settings, width=130)
        self.quick_expand_btn.place(relx=1.0, rely=0.5, anchor="e", x=-self.px(12))

        # ---- advanced drawer ------------------------------------------------
        self.settings_card, settings_body = self.panel(body)
        pack(self.settings_card, "grid", row=4, column=0, sticky="ew")
        self.settings_card.grid_remove()  # the drawer starts collapsed
        settings = tk.Frame(settings_body, bg=p.card)
        settings.pack(fill="x", expand=True)
        settings_head = tk.Frame(settings, bg=p.card)
        settings_head.pack(fill="x")
        self.section_heading(settings_head, "高级设置").pack(side="left")
        tab_slot, tabs = self.rounded_container(settings_head, "subtle", 9, 4, 4)
        tab_slot.pack(side="right")
        self.selected_tab = "devices"
        self.settings_pages = {}
        self.tab_buttons = {}
        for key, caption in (("devices", "音频设备"), ("ptt", "传声控制 (PTT)"), ("diagnostics", "缓冲与诊断")):
            tab = self.button(tabs, caption, lambda key=key: self.select_settings_tab(key), "tab")
            tab.pack(side="left")
            self.tab_buttons[key] = tab
            self.settings_pages[key] = tk.Frame(settings, bg=p.card)
        self.rule(settings, spacing={"pady": (self.px(13), self.px(13))})
        self.build_settings()

        # ---- footer ---------------------------------------------------------
        footer = tk.Frame(body, bg=p.bg)
        pack(footer, "grid", row=5, column=0, sticky="ew", spacing={"pady": (self.px(14), self.px(15))})
        self.label(footer, "本机处理 · 实时音频不保存 · 关闭窗口后在托盘运行", "small", color=p.muted).pack(side="left")
        self.label(footer, f"WINDOWS / {DISPLAY_VERSION}", "metric", color=p.muted).pack(side="right")

        self.select_settings_tab("devices")
        if self.drawer_open:
            self.settings_card.grid()
            self.settings_btn.configure(text="收起设置")
            self.quick_expand_btn.configure(text="收起高级设置 ▲")
        self.sync_controls()
    # ---------------------------------------------------------------- pieces

    def section_heading(self, parent, text, teal=False):
        group = tk.Frame(parent, bg=parent.cget("bg"))
        marker = tk.Frame(group, bg=self.palette.listen if teal else self.palette.accent)
        self.set_pixels(marker, width=4, height=15)
        marker.pack(side="left", padx=(0, self.px(8)))
        self.label(group, text, "section").pack(side="left")
        return group

    def _paint_mark(self, canvas, size, radius=None):
        """Draw the ClearMic mark: a rounded tile with four voice bars."""
        canvas.delete("all")
        p = self.palette
        radius = radius if radius is not None else size // 4
        canvas.create_polygon(*rounded_points(1, 1, size - 1, size - 1, radius),
                              smooth="raw", fill=p.logo_bg1, outline="")
        bar_w = max(1, size // 8)
        gap = max(1, size // 13)
        total = 4 * bar_w + 3 * gap
        x0 = (size - total) // 2
        for i, ratio in enumerate((0.42, 0.72, 0.58, 0.32)):
            h = max(2, int((size - 6) * ratio))
            x = x0 + i * (bar_w + gap)
            y = (size - h) // 2
            canvas.create_rectangle(x, y, x + bar_w, y + h, fill=p.logo_fg, outline="")

    def _draw_status_dot(self, canvas, color):
        size = max(6, canvas.winfo_width() or 8)
        canvas.delete("all")
        canvas.create_oval(1, 1, size - 1, size - 1, fill=color, outline="")

    def _titlebar_minimize(self):
        self.iconify()

    def _toggle_width(self):
        """Widen or narrow the window; bound to the native maximise button."""
        import win32con
        import win32gui

        current = self.logical_size[0]
        target = 860 if current >= 1000 else 1020
        self.logical_size = (target, self.logical_size[1])
        hwnd = top_level_handle(self)
        x, y, right, bottom = win32gui.GetWindowRect(hwnd)
        outer_w, outer_h = right - x, bottom - y
        new_w = int(target * self.ui_scale + (outer_w - self.winfo_width()))
        win32gui.SetWindowPos(hwnd, 0, x, y, new_w, outer_h,
                              win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)

    def select_mode(self, mode):
        if self.quality_var.get() == mode:
            return
        self.quality_var.set(mode)
        self.change_model()

    def select_scenario(self, scene):
        self.selected_scenario = scene
        self.paint_buttons()

    def toggle_simulation(self):
        self.sim_active = not self.sim_active
        self.sim_btn.configure(text="停止模拟说话" if self.sim_active else "模拟说话测试")
        self.paint_buttons()
        if self.sim_active:
            self.sim_phase = 0.0
            self.sim_timer = self.after(33, self.simulate_levels)
        else:
            self.stop_simulation()

    def stop_simulation(self):
        if self.sim_timer is not None:
            try:
                self.after_cancel(self.sim_timer)
            except tk.TclError:
                pass
            self.sim_timer = None
        if getattr(self, "live", None) is None and not self.busy:
            self.show_levels()

    def simulate_levels(self):
        self.sim_timer = None
        if not self.sim_active:
            return
        phase = getattr(self, "sim_phase", 0.0)
        self.sim_phase = phase + 0.16
        pulse = max(0.0, sin(phase * 1.4)) * 18
        jitter = sin(phase * 2.7) * 9
        scene = self.selected_scenario
        mode = self.quality_var.get()
        if scene == "self":
            in_level = min(94, max(28, 46 + pulse + jitter))
            out_level = min(86, max(22, in_level * 0.78))
        elif scene == "other":
            in_level = min(86, max(26, 48 + pulse * 0.7 + jitter))
            out_level = in_level * 0.68 if mode == "环境降噪" else max(4, 8 + abs(jitter))
        else:
            in_level = min(96, max(40, 58 + pulse + jitter))
            out_level = min(80, max(26, 42 + pulse * 0.6 + jitter * 0.5))
        in_db = -60 + (in_level / 100) * 56
        out_db = -60 + (out_level / 100) * 56
        self.show_levels(input_db=in_db, output_db=out_db)
        self.sim_timer = self.after(33, self.simulate_levels)

    def monitor_choice(self, original):
        self.set_monitor_audio(original)
        self.paint_buttons()

    # --------------------------------------------------------------- scroll

    def update_scrollbar(self, first, last):
        self.scrollbar.set(first, last)
        needed = float(first) > .001 or float(last) < .999
        if needed and not self.scrollbar.winfo_manager():
            self.scrollbar.pack(side="right", fill="y")
        elif not needed and self.scrollbar.winfo_manager():
            self.scrollbar.pack_forget()

    def resize_viewport(self, event):
        self.viewport.itemconfigure(self.content_window, width=event.width)
        self.arrange_cards(event.width)

    def resize_content(self, _=None):
        self.viewport.configure(scrollregion=self.viewport.bbox("all"))

    def schedule_reveal_focus(self, event):
        if event.widget.winfo_toplevel() is not self:
            return
        if self.focus_timer is not None:
            self.after_cancel(self.focus_timer)
        self.focus_timer = self.after_idle(self.reveal_focus, event.widget)

    def reveal_focus(self, widget):
        self.focus_timer = None
        if self.closed or not widget.winfo_exists() or not widget.winfo_ismapped():
            return
        ancestor = widget
        while ancestor is not self.content:
            ancestor = ancestor.master
            if ancestor is None or ancestor is self:
                return
        top = widget.winfo_rooty() - self.content.winfo_rooty()
        bottom = top + widget.winfo_height()
        start = self.viewport.canvasy(0)
        height, padding = self.viewport.winfo_height(), self.px(10)
        target = start
        if top < start + padding:
            target = top - padding
        elif bottom > start + height - padding:
            target = bottom + padding - height
        if target != start:
            self.motion.cancel("scroll")
            self.viewport.yview_moveto(max(0, target) / max(1, self.content.winfo_height()))

    def arrange_cards(self, width):
        compact = width < self.px(640)
        if compact == self.compact_layout:
            return
        self.compact_layout = compact
        self.core.columnconfigure(0, weight=1 if compact else 57, uniform="" if compact else "cards")
        self.core.columnconfigure(1, weight=0 if compact else 43, uniform="" if compact else "cards")
        self.mode_card.grid_configure(row=0, column=0, padx=(0, 0 if compact else self.px(7)))
        self.monitor_card.grid_configure(row=1 if compact else 0, column=0 if compact else 1,
                                         padx=(0 if compact else self.px(7), 0),
                                         pady=(self.px(14) if compact else 0, 0))

    def scroll_desktop(self, event):
        if not self.winfo_exists() or event.widget.winfo_toplevel() is not self:
            return
        if isinstance(event.widget, ttk.Combobox):
            return
        if self.scrollbar.winfo_manager():
            first, last = self.viewport.yview()
            height = max(1, self.content.winfo_height())
            target = max(0.0, min(1 - (last - first), first - event.delta / 120 * self.px(72) / height))
            self.motion.tween("scroll", 160, self.viewport.yview_moveto, start=first, end=target)

    # -------------------------------------------------------------- settings

    def build_settings(self):
        p = self.palette
        pack = self.place_widget
        devices, ptt, latency = (self.settings_pages[key] for key in ("devices", "ptt", "diagnostics"))
        row = tk.Frame(devices, bg=p.card)
        row.pack(fill="x")
        row.columnconfigure((0, 1), weight=1, uniform="devices")
        for col, title, attr, variable in (
            (0, "输入麦克风", "input_combo", self.input_var),
            (1, "会议输出 · 虚拟声卡", "output_combo", self.output_var),
        ):
            inset = (0, 8) if col == 0 else (8, 0)
            pack(self.label(row, title, "small", color=p.muted), "grid", row=0, column=col,
                 sticky="w", spacing={"padx": inset})
            combo = self.combobox(row, textvariable=variable, width=12)
            pack(combo, "grid", row=1, column=col, sticky="ew",
                 spacing={"padx": inset, "pady": (self.px(7), 0)})
            setattr(self, attr, combo)
        self.output_combo.bind("<<ComboboxSelected>>", lambda _: self.update_route())
        self.rule(devices, spacing={"pady": (self.px(13), self.px(12))})
        actions = tk.Frame(devices, bg=p.card)
        actions.pack(fill="x")
        self.cable_btn = self.button(actions, "检查虚拟麦克风", self.cable_help)
        self.cable_btn.pack(side="right")
        self.refresh_btn = self.button(actions, "刷新设备", self.refresh_devices)
        pack(self.refresh_btn, side="right", spacing={"padx": (0, self.px(8))})
        pack(self.flow(actions, self.route_var, None, font="small"), side="left", fill="x", expand=True,
             spacing={"padx": (0, self.px(12))})

        ptt_row = tk.Frame(ptt, bg=p.card)
        ptt_row.pack(fill="x")
        ptt_meta = tk.Frame(ptt_row, bg=p.subtle)
        ptt_meta.pack(side="left", fill="both", expand=True, padx=(0, self.px(10)))
        self.label(ptt_meta, "启用按键说话 (Push-to-Talk)", "action", color=p.text).pack(
            anchor="w", padx=(self.px(12), 0), pady=(self.px(10), 0))
        self.label(ptt_meta, "仅在按住右 Ctrl 时向会议输出声音，松开自动静音", "small",
                   color=p.muted).pack(anchor="w", padx=(self.px(12), 0), pady=(0, self.px(10)))
        self.ptt_switch = tk.Canvas(ptt_row, bg=p.card, bd=0, highlightthickness=0, cursor="hand2")
        self.set_pixels(self.ptt_switch, width=36, height=20)
        self.ptt_switch.pack(side="right", padx=(0, self.px(12)))
        self.ptt_var.trace_add("write", self._draw_ptt_switch)
        self.ptt_switch.bind("<Button-1>", self._toggle_ptt)
        controls = tk.Frame(ptt, bg=p.card)
        controls.pack(fill="x", pady=(self.px(12), 0))
        self.start_btn = self.button(controls, "手动开始", self.start_live)
        self.start_btn.pack(side="left")
        self.stop_btn = self.button(controls, "停止", self.stop)
        pack(self.stop_btn, side="left", spacing={"padx": self.px(8)})
        self.hold_btn = self.button(controls, "按住传声", lambda: None)
        self.hold_btn.pack(side="left")
        self.hold_btn.bind("<ButtonPress-1>", lambda _: setattr(self, "hold_pressed", True))
        self.hold_btn.bind("<ButtonRelease-1>", lambda _: setattr(self, "hold_pressed", False))
        self.hold_btn.bind("<Leave>", lambda _: setattr(self, "hold_pressed", False), add="+")

        self.label(latency, "输出缓冲策略", "small", color=p.muted).pack(anchor="w")
        self.latency_combo = self.combobox(latency, textvariable=self.latency_var, width=28,
                                           values=("低延迟 · 60 ms 缓冲", "均衡 · 80 ms 缓冲", "稳健 · 160 ms 缓冲"))
        pack(self.latency_combo, anchor="w", spacing={"pady": (self.px(7), self.px(11))})
        self.label(latency, "设备稳定时可降低缓冲；出现断续或爆音时，优先使用「稳健」。", "small",
                   color=p.muted).pack(anchor="w")
        pack(self.label(latency, "这里设置的是输出缓冲，实际总延迟还包括模型与音频设备。", "small",
                        color=p.muted), anchor="w", spacing={"pady": (self.px(6), 0)})

    def _toggle_ptt(self, _=None):
        if self.busy:
            return
        self.ptt_var.set(not self.ptt_var.get())

    def _draw_ptt_switch(self, *_):
        p = self.palette
        canvas = self.ptt_switch
        width = self.px(36)
        height = self.px(20)
        canvas.delete("all")
        on = self.ptt_var.get()
        bg = p.accent if on else p.border_strong
        canvas.create_oval(1, 1, height - 1, height - 1, fill=bg, outline="")
        canvas.create_oval(width - height + 1, 1, width - 1, height - 1, fill=bg, outline="")
        canvas.create_rectangle(height // 2, 1, width - height // 2, height - 1, fill=bg, outline="")
        knob = height - 4
        x = width - 2 - knob if on else 2
        canvas.create_oval(x, 2, x + knob, 2 + knob, fill="#ffffff", outline="")

    def select_settings_tab(self, selected):
        self.selected_tab = selected
        for key, page in self.settings_pages.items():
            if key == selected:
                page.pack(fill="x")
            else:
                page.pack_forget()
        self.paint_buttons()

    def toggle_settings(self):
        if self.settings_card.winfo_manager():
            self.settings_card.grid_remove()
            self.drawer_open = False
            self.settings_btn.configure(text="高级设置")
            self.quick_expand_btn.configure(text="设备与 PTT 设置 ▾")
        else:
            self.settings_card.grid()
            self.drawer_open = True
            self.settings_btn.configure(text="收起设置")
            self.quick_expand_btn.configure(text="收起高级设置 ▲")

    # --------------------------------------------------------------- dialogs

    def show_sample_menu(self):
        if self.busy:
            return
        menu = self.sample_menu
        menu.entryconfigure(1, state="normal" if self.voice is not None else "disabled")
        menu.entryconfigure(2, state="normal" if self.voice_report else "disabled")
        try:
            menu.tk_popup(self.manage_btn.winfo_rootx(),
                          self.manage_btn.winfo_rooty() + self.manage_btn.winfo_height())
        finally:
            menu.grab_release()

    def show_diagnostics(self):
        if self.closed:
            return
        self.show_window()
        if self.diagnostics_window is not None:
            self.diagnostics_window.deiconify()
            self.diagnostics_window.lift()
            return
        p = self.palette
        dialog = tk.Toplevel(self)
        self.diagnostics_window = dialog
        dialog.title("诊断与性能")
        dialog.transient(self)
        dialog.configure(bg=p.card)
        content = tk.Frame(dialog, bg=p.card)
        self.place_widget(content, fill="both", expand=True,
                          spacing={"padx": self.px(15), "pady": self.px(12)})
        self.label(content, "实时性能", "section").pack(anchor="w")
        self.place_widget(self.flow(content, self.stats_var, 3), fill="x",
                          spacing={"pady": (self.px(8), self.px(7))})
        self.theme_btn = self.button(content, self.theme_caption(), self.toggle_theme, width=105)
        self.theme_btn.pack(side="left")
        self.button(content, "导出诊断", self.export_diagnostics, "primary").pack(side="right")
        dialog.geometry(f"{self.px(395)}x{self.px(125)}")
        dialog.minsize(self.px(320), self.px(120))
        dialog.protocol("WM_DELETE_WINDOW", dialog.withdraw)
        dialog.bind("<Escape>", lambda _: dialog.withdraw())

    # ----------------------------------------------------------------- state

    def update_mic_hint(self, *_):
        name = self.input_var.get().split("  ·  ", 1)[-1]
        for prefix in ("Microphone (", "麦克风 (", "耳机 ("):
            if name.startswith(prefix) and name.endswith(")"):
                name = name[len(prefix):-1]
                break
        self.mic_hint.set(name or "等待识别")
        if getattr(self, "mic_name_label", None):
            self.mic_name_label.configure(text=f"({name})")
        if getattr(self, "quick_mic_label", None):
            self.quick_mic_label.configure(text=f"输入: {self.input_var.get() or '—'}")

    def update_output_hint(self, *_):
        if getattr(self, "quick_out_label", None):
            self.quick_out_label.configure(text=f"输出: {self.output_var.get() or '—'}")

    def show_levels(self, input_db=None, output_db=None):
        visible = bool(self.winfo_ismapped())
        for db, label, meter in ((input_db, self.input_level, self.in_meter),
                                 (output_db, self.output_level, self.out_meter)):
            label.set("— dBFS" if db is None else f"{db:.0f} dBFS")
            level = 0 if db is None else min(60, max(0, 60 + db))
            meter.set_target(level, animate=self.motion.enabled and visible, reset=db is None)
