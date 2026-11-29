"""Native ClearMic audio workspace, device controls and level displays."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import json
import logging
from math import isqrt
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
FONT_SIZES = {"small": 12, "body": 14, "action": 13, "section": 18, "brand": 23,
              "hero": 27, "metric": 13}


@dataclass(frozen=True)
class Palette:
    bg: str
    card: str
    subtle: str
    hover: str
    text: str
    dim: str
    muted: str
    border: str
    border_strong: str
    accent: str
    accent_hover: str
    on_accent: str
    accent_soft: str
    hero: str
    hero_text: str
    hero_sub: str
    hero_border: str
    hero_button: str
    hero_button_text: str
    listen: str
    listen_soft: str
    emerald: str
    amber: str


PALETTES = {
    "dark": Palette(
        bg="#0c1521", card="#172536", subtle="#101c2a", hover="#22374a",
        text="#edf5fa", dim="#c2d2df", muted="#9fb3c4", border="#2b3e50", border_strong="#486074",
        accent="#93d4f6", accent_hover="#b0e2ff", on_accent="#0a2d41", accent_soft="#213e53",
        hero="#18394e", hero_text="#f4faff", hero_sub="#c5ddea", hero_border="#355d73",
        hero_button="#b1e8fc", hero_button_text="#102f41",
        listen="#86e1c7", listen_soft="#1d403d", emerald="#80dec3", amber="#ffbc75",
    ),
    "light": Palette(
        bg="#eaf0f3", card="#ffffff", subtle="#f1f5f7", hover="#dfeaf0",
        text="#172d3a", dim="#374f5e", muted="#526b79", border="#cddbe2", border_strong="#9db2bc",
        accent="#145e85", accent_hover="#104c6b", on_accent="#ffffff", accent_soft="#ddecf4",
        hero="#143b53", hero_text="#f5faff", hero_sub="#d0e4ef", hero_border="#234a63",
        hero_button="#b1e8fc", hero_button_text="#102f41",
        listen="#09614e", listen_soft="#def3ec", emerald="#167461", amber="#935311",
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
    """Segmented RMS meter with a decaying peak marker and a fixed dBFS scale."""

    def __init__(self, parent, palette, height, *, output=False):
        super().__init__(parent, bg=parent.cget("bg"), height=height, width=1, bd=0, highlightthickness=0)
        self.palette = palette
        self.color = palette.emerald if output else palette.accent
        self.level = self.target = self.peak_level = 0.0
        self.peak_until = 0.0
        self.timer = None
        self.last_tick = time.monotonic()
        self.segments = [self.create_rectangle(0, 0, 0, 0, outline="") for _ in range(36)]
        self.bind("<Configure>", self.resize_segments)

    def resize_segments(self, _=None):
        width, height = self.winfo_width(), self.winfo_height()
        step = width / len(self.segments)
        for index, item in enumerate(self.segments):
            self.coords(item, round(index * step), 0, max(round(index * step) + 1, round((index + 1) * step) - max(1, height // 5)), height)
        self.draw()

    def draw(self):
        count = len(self.segments)
        peak = min(count - 1, int(self.peak_level / 60 * count))
        for index, item in enumerate(self.segments):
            lit = (index + .5) < self.level / 60 * count or (self.peak_level > 0 and index == peak)
            color = self.palette.amber if index >= count * .9 else self.color
            self.itemconfigure(item, fill=color if lit else self.palette.border_strong)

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


class ActionButton(ttk.Button):
    def cget(self, key):
        if key == "state":
            return "disabled" if self.instate(("disabled",)) else "normal"
        return super().cget(key)


class DesktopUI:
    """Build and keep the native desktop workspace in sync with the audio session."""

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
        self.modes = tuple(modes)
        self.drawer_open = False
        self.selected_tab = "devices"
        self.output_hint = tk.StringVar(self)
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
        self.bind_all("<MouseWheel>", self.scroll_desktop, add="+")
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
        self.sync_controls()

    def theme_caption(self):
        return "浅色外观" if self.theme == "dark" else "深色外观"

    def rebuild_desktop(self):
        values = self.input_combo.cget("values"), self.output_combo.cget("values")
        scroll = self.viewport.yview()[0]
        levels = self.in_meter.target, self.out_meter.target
        self.destroy_content()
        self.configure(bg=self.palette.bg)
        self.build_desktop(self.modes)
        self.input_combo.configure(values=values[0])
        self.output_combo.configure(values=values[1])
        for meter, level in zip((self.in_meter, self.out_meter), levels):
            meter.set_target(level, animate=False)
        self.style_desktop()
        self.update_idletasks()
        self.viewport.yview_moveto(scroll)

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
        style.configure("ClearMic.TCheckbutton", background=p.card, foreground=p.text,
                        font=self.fonts["action"], indicatorcolor=p.subtle, focuscolor=p.accent)
        style.map("ClearMic.TCheckbutton", background=[("active", p.card)],
                  foreground=[("disabled", p.muted)], indicatorcolor=[("selected", p.accent)])
        self.style_startup_switches(style)

        dropdown = {"background": p.card, "foreground": p.text, "selectBackground": p.hover,
                    "selectForeground": p.text, "font": self.fonts["body"]}
        for option, value in dropdown.items():
            self.option_add(f"*TCombobox*Listbox.{option}", value)
        for combo in (self.quality_combo, self.input_combo, self.output_combo, self.latency_combo):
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

    def style_startup_switches(self, style):
        p = self.palette
        width, height, margin = (self.px(value) for value in (46, 24, 4))
        key = ("startup-switch", self.theme, width, height, margin)
        if key not in self.combo_skins:
            self.style_serial += 1
            indicator = f"ClearMic{self.style_serial}.indicator"
            name = f"ClearMic{self.style_serial}.TCheckbutton"
            faces = []
            for on, fill, edge, knob in (
                (False, p.subtle, p.border_strong, p.dim),
                (True, p.accent, p.accent, p.on_accent),
                (False, p.subtle, p.border, p.border_strong),
            ):
                face = tk.PhotoImage(master=self, width=width, height=height)
                paint_rounded_image(face, height // 2, fill, edge, max(1, self.px(1)))
                radius = (height - 2 * margin) // 2
                center_x = width - margin - radius if on else margin + radius
                center_y = height // 2
                for dy in range(-radius, radius + 1):
                    span = isqrt(radius * radius - dy * dy)
                    face.put(knob, to=(center_x - span, center_y + dy, center_x + span + 1, center_y + dy + 1))
                faces.append(face)
            off, on, disabled = faces
            style.element_create(indicator, "image", off, ("disabled", disabled), ("selected", on), sticky="")
            style.layout(name, [("Checkbutton.padding", {"sticky": "nsew", "children": [
                (indicator, {"side": "left"}),
                ("Checkbutton.focus", {"side": "left", "children": [
                    ("Checkbutton.label", {"sticky": "w"}),
                ]}),
            ]})])
            self.combo_skins[key] = name, faces
        name = self.combo_skins[key][0]
        style.configure(name, background=p.subtle, foreground=p.text, font=self.fonts["action"],
                        focuscolor=p.accent, padding=(self.px(12), self.px(9)))
        style.map(name, background=[("disabled", p.subtle), ("active", p.hover)],
                  foreground=[("disabled", p.muted)])
        for control in self.startup_switches:
            control.configure(style=name)

    def refresh_startup_switches(self):
        enabled = self.startup_var.get()
        self.startup_switches[0].configure(text=f"  登录 Windows 时启动 ClearMic    {'开启' if enabled else '关闭'}")
        automatic = self.startup_meeting_var.get()
        self.startup_switches[1].configure(
            text=f"  登录启动后自动开启会议降噪    {'开启' if automatic else '关闭'}",
            state="normal" if enabled else "disabled")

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
        surface = button.master.cget("bg")
        disabled = button.cget("state") == "disabled"
        if disabled:
            bg, fg, border = mix_color(surface, p.subtle, .72), p.muted, p.border
        elif variant == "hero":
            bg, fg, border = mix_color(p.hero_button, "#ffffff", hovered * .45), p.hero_button_text, None
        elif variant == "pause":
            bg, fg, border = mix_color(p.hero, p.hero_border, hovered), p.hero_text, p.hero_sub
        elif variant == "primary":
            bg, fg, border = mix_color(p.accent, p.accent_hover, hovered), p.on_accent, None
        elif variant == "tab":
            selected = button is self.tab_buttons.get(self.selected_tab)
            bg, fg, border = (p.accent_soft, p.accent, p.accent) if selected else (mix_color(p.card, p.hover, hovered), p.dim, None)
        elif variant == "ab":
            original = getattr(getattr(self, "live", None), "monitor_original", None)
            raw = bool(original is not None and original.is_set())
            selected = self.monitoring and ((button is getattr(self, "raw_btn", None)) == raw)
            bg, fg, border = (p.listen_soft, p.listen, p.listen) if selected else (p.card, p.dim, p.border_strong)
        elif variant == "listen":
            bg, fg, border = mix_color(p.listen_soft, p.hover, hovered), p.listen, p.listen
        elif variant == "link":
            bg, fg, border = mix_color(surface, p.hover, hovered), p.accent, None
        else:
            bg, fg, border = mix_color(surface, p.hover, hovered), p.text, p.border_strong
        focused = not disabled and self.tk.call("focus") == str(button)
        if focused:
            border = p.hero_button_text if variant == "hero" else p.accent
        font = self.fonts["action"]
        width = max(self.px(width or 0), font.measure(button.cget("text")) + self.px(24))
        height = self.px({"hero": 44, "pause": 38, "ab": 32, "tab": 34, "link": 32}.get(variant, 36))
        radius, stroke = self.px(7), max(1, self.px(2 if focused else 1))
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
        return self.rounded_container(parent, "hero" if hero else "card", 14, 22, 18, "hero_border" if hero else "border")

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
        self.viewport = tk.Canvas(self, bg=p.bg, bd=0, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.viewport.yview)
        self.viewport.configure(yscrollcommand=self.update_scrollbar)
        self.viewport.pack(side="left", fill="both", expand=True)
        self.content = tk.Frame(self.viewport, bg=p.bg)
        self.content_window = self.viewport.create_window(0, 0, window=self.content, anchor="nw")
        self.viewport.bind("<Configure>", self.resize_viewport)
        self.content.bind("<Configure>", self.resize_content)
        self.compact_layout = None
        body = tk.Frame(self.content, bg=p.bg)
        self.place_widget(body, fill="x", spacing={"padx": 24, "pady": (20, 16)})
        self.build_header(body)
        self.build_session(body)

        self.core = tk.Frame(body, bg=p.bg)
        self.core.pack(fill="x")
        self.mode_card, mode = self.panel(self.core)
        self.monitor_card, monitor = self.panel(self.core)
        self.mode_card.grid(row=0, column=0, sticky="nsew")
        self.monitor_card.grid(row=0, column=1, sticky="nsew")
        self.build_mode(mode, modes)
        self.build_monitor(monitor)

        routes, route = self.panel(body)
        self.place_widget(routes, fill="x", spacing={"pady": (14, 0)})
        route.columnconfigure((0, 1), weight=1, uniform="route")
        for col, caption, variable in ((0, "输入麦克风", self.mic_hint), (1, "处理输出", self.output_hint)):
            field = tk.Frame(route, bg=p.card)
            self.place_widget(field, "grid", row=0, column=col, sticky="nsew", spacing={"padx": (0, 12)})
            self.label(field, caption, "small", color=p.muted).pack(anchor="w")
            detail = self.flow(field, variable, None, font="body", color=p.text)
            self.place_widget(detail, fill="x", spacing={"pady": (3, 0)})
        self.settings_btn = self.button(route, "设备与设置", self.toggle_settings)
        self.settings_btn.grid(row=0, column=2, sticky="e")
        self.update_mic_hint()
        self.update_output_hint()

        self.settings_card, settings = self.panel(body)
        head = tk.Frame(settings, bg=p.card)
        head.pack(fill="x")
        self.label(head, "工作台设置", "section").pack(side="left")
        tabs = tk.Frame(head, bg=p.card)
        tabs.pack(side="right")
        self.settings_pages = {}
        self.tab_buttons = {}
        for key, caption in (("devices", "设备"), ("ptt", "传声"), ("diagnostics", "性能"), ("recordings", "对比录音")):
            tab = self.button(tabs, caption, lambda key=key: self.select_settings_tab(key), "tab")
            self.place_widget(tab, side="left", spacing={"padx": (4, 0)})
            self.tab_buttons[key] = tab
            self.settings_pages[key] = tk.Frame(settings, bg=p.card)
        self.rule(settings, spacing={"pady": (12, 14)})
        self.build_settings()
        self.select_settings_tab(self.selected_tab)
        self.footer = tk.Frame(body, bg=p.bg)
        self.place_widget(self.footer, fill="x", spacing={"pady": (14, 0)})
        self.label(self.footer, "实时音频仅在本机处理", "small", color=p.muted).pack(side="left")
        self.label(self.footer, f"ClearMic  /  {DISPLAY_VERSION}", "metric", color=p.muted).pack(side="right")
        if self.drawer_open:
            self.show_settings_card(scroll=False)
        self.sync_controls()

    def build_header(self, body):
        p = self.palette
        header = tk.Frame(body, bg=p.bg)
        header.pack(fill="x")
        self.logo_label = self.label(header)
        icon_path = Path(__file__).parent / "assets" / "muter.png"
        self.original_icon = tk.PhotoImage(file=icon_path) if icon_path.is_file() else None
        if self.original_icon:
            self.iconphoto(True, self.original_icon)
            self.paint_logo()
            self.place_widget(self.logo_label, side="left", spacing={"padx": (0, 10)})
        self.label(header, APP_NAME, "brand").pack(side="left")
        self.diag_btn = self.button(header, "性能诊断", self.show_diagnostics)
        self.diag_btn.pack(side="right")
        self.theme_btn = self.button(header, self.theme_caption(), self.toggle_theme, "link")
        self.place_widget(self.theme_btn, side="right", spacing={"padx": (0, 8)})

    def build_session(self, body):
        p = self.palette
        shell, hero = self.panel(body, hero=True)
        self.place_widget(shell, fill="x", spacing={"pady": (18, 14)})
        hero.columnconfigure(0, weight=1)
        heading = tk.Frame(hero, bg=p.hero)
        heading.grid(row=0, column=0, sticky="w")
        self.label(heading, "会议麦克风", "hero", color=p.hero_text).pack(side="left")
        self.state_badge = self.label(heading, "", "small", color=p.hero_button)
        self.place_widget(self.state_badge, side="left", spacing={"padx": (14, 0)})
        self.hero_status = self.flow(hero, self.status_var, None, font="body", color=p.hero_sub)
        self.place_widget(self.hero_status, "grid", row=1, column=0, sticky="ew", spacing={"pady": (6, 0)})
        actions = tk.Frame(hero, bg=p.hero)
        self.place_widget(actions, "grid", row=0, column=1, rowspan=2, sticky="e", spacing={"padx": (18, 0)})
        self.quick_btn = self.button(actions, "开启会议降噪", self.toggle_conference, "hero", width=144)
        self.quick_btn.pack(side="left")
        self.mute_btn = self.button(actions, "暂停传声", self.toggle_mute, "pause")

    def build_mode(self, mode, modes):
        p = self.palette
        self.section_heading(mode, "声音处理", "sliders").pack(anchor="w")
        self.place_widget(self.label(mode, "处理模式", "small", color=p.dim), anchor="w",
                          spacing={"pady": (14, 5)})
        self.quality_combo = self.combobox(mode, textvariable=self.quality_var, values=modes, width=15)
        self.quality_combo.bind("<<ComboboxSelected>>", self.change_model)
        self.quality_combo.pack(fill="x")
        self.mode_desc = self.flow(mode, self.mode_hint, None, font="body")
        self.place_widget(self.mode_desc, fill="x", spacing={"pady": (7, 0)})
        self.rule(mode, spacing={"pady": (15, 12)})
        self.voice_summary = self.label(mode, "", "action", textvariable=self.voice_summary_var)
        self.voice_summary.pack(anchor="w")
        self.voice_detail = self.flow(mode, self.voice_var, None, font="small", color=p.muted)
        self.place_widget(self.voice_detail, fill="x", spacing={"pady": (4, 8)})
        actions = tk.Frame(mode, bg=p.card)
        actions.pack(fill="x")
        self.voice_btn = self.button(actions, "录入我的声音", self.enroll)
        self.voice_btn.pack(side="left")
        self.manage_btn = self.button(actions, "管理样本", self.show_sample_menu, "link")
        self.place_widget(self.manage_btn, side="left", spacing={"padx": (4, 0)})
        self.sample_menu = tk.Menu(mode, tearoff=False, font=self.fonts["body"], bg=p.card,
                                   fg=p.text, activebackground=p.hover, activeforeground=p.text,
                                   disabledforeground=p.muted, bd=0)
        self.sample_menu.add_command(label="导入声音 WAV", command=self.import_voice)
        self.sample_menu.add_command(label="清除声音样本", command=self.delete_voice)
        self.sample_menu.add_command(label="查看选段详情", command=self.voice_info)

    def build_monitor(self, monitor):
        p = self.palette
        head = tk.Frame(monitor, bg=p.card)
        head.pack(fill="x")
        self.section_heading(head, "信号监听", "headphones").pack(side="left")
        self.label(head, "dBFS", "metric", color=p.muted).pack(side="right")
        shell, display = self.rounded_container(monitor, "subtle", 9, 14, 11)
        self.place_widget(shell, fill="x", spacing={"pady": (14, 12)})
        for title, attr, value in (("麦克风输入", "in_meter", self.input_level),
                                   ("实际输出", "out_meter", self.output_level)):
            line = tk.Frame(display, bg=p.subtle)
            self.place_widget(line, fill="x", spacing={"pady": (0 if attr == "in_meter" else 9, 4)})
            self.label(line, title, "small", color=p.dim).pack(side="left")
            self.label(line, font="metric", color=p.text, textvariable=value).pack(side="right")
            meter = LevelMeter(display, p, self.px(8), output=attr == "out_meter")
            self.set_pixels(meter, height=8)
            meter.pack(fill="x")
            setattr(self, attr, meter)
        scale = tk.Frame(display, bg=p.subtle)
        self.set_pixels(scale, height=18)
        self.place_widget(scale, fill="x", spacing={"pady": (4, 0)})
        for level in (-60, -40, -20, 0):
            anchor = "w" if level == -60 else "e" if level == 0 else "center"
            self.label(scale, str(level), "small", color=p.muted).place(
                relx=(level + 60) / 60, rely=.5, anchor=anchor)
        self.label(monitor, "戴上耳机，可实时切换原声和处理后的声音。", "small", color=p.muted).pack(anchor="w")
        controls = tk.Frame(monitor, bg=p.card)
        self.place_widget(controls, fill="x", spacing={"pady": (9, 0)})
        self.test_btn = self.button(controls, "开启实时试听", self.toggle_monitor, "listen")
        self.test_btn.pack(side="left")
        self.ab_row = tk.Frame(controls, bg=p.card)
        self.raw_btn = self.button(self.ab_row, "原声", lambda: self.monitor_choice(True), "ab")
        self.raw_btn.pack(side="left")
        self.clean_btn = self.button(self.ab_row, "处理后", lambda: self.monitor_choice(False), "ab")
        self.place_widget(self.clean_btn, side="left", spacing={"padx": (4, 0)})

    def section_heading(self, parent, title, icon):
        p = self.palette
        group = tk.Frame(parent, bg=p.card)
        color = p.listen if icon == "headphones" else p.accent
        surface = p.listen_soft if icon == "headphones" else p.accent_soft
        glyph = tk.Canvas(group, bg=surface, highlightthickness=0, bd=0)
        self.set_pixels(glyph, width=28, height=28)
        def draw(_):
            size = glyph.winfo_width() / 28
            glyph.delete("all")
            def path(*coords):
                glyph.create_line(*(c*size for c in coords), fill=color, width=max(1, round(1.6*size)),
                                  capstyle="round", joinstyle="round")
            if icon == "headphones":
                glyph.create_arc(7*size, 6*size, 21*size, 22*size, start=0, extent=180,
                                 outline=color, width=max(1, round(1.6*size)), style="arc")
                path(7, 14, 7, 20, 10, 20, 10, 14, 7, 14)
                path(21, 14, 21, 20, 18, 20, 18, 14, 21, 14)
            else:
                for x, y in ((8, 12), (14, 17), (20, 10)):
                    path(x, 7, x, y - 2)
                    path(x, y + 2, x, 21)
                    path(x-2, y, x+2, y)
        glyph.bind("<Configure>", draw)
        self.place_widget(glyph, side="left", spacing={"padx": (0, 9)})
        self.label(group, title, "section").pack(side="left")
        return group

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
        compact = width < self.px(850)
        if compact == self.compact_layout:
            return
        self.compact_layout = compact
        self.core.columnconfigure(0, weight=1 if compact else 54, uniform="" if compact else "cards")
        self.core.columnconfigure(1, weight=0 if compact else 46, uniform="" if compact else "cards")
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
        devices, ptt, latency, recordings = (self.settings_pages[key]
            for key in ("devices", "ptt", "diagnostics", "recordings"))
        fields = tk.Frame(devices, bg=p.card)
        fields.pack(fill="x")
        fields.columnconfigure((0, 1), weight=1, uniform="devices")
        for col, title, attr, variable in (
            (0, "输入麦克风", "input_combo", self.input_var),
            (1, "处理输出设备", "output_combo", self.output_var),
        ):
            inset = (0, 8) if col == 0 else (8, 0)
            pack(self.label(fields, title, "small", color=p.dim), "grid", row=0, column=col,
                 sticky="w", spacing={"padx": inset})
            combo = self.combobox(fields, textvariable=variable, width=12)
            pack(combo, "grid", row=1, column=col, sticky="ew", spacing={"padx": inset, "pady": (5, 0)})
            setattr(self, attr, combo)
        self.output_combo.bind("<<ComboboxSelected>>", lambda _: self.update_route())
        pack(self.flow(devices, self.route_var, None, font="small"), fill="x", spacing={"pady": (8, 10)})
        actions = tk.Frame(devices, bg=p.card)
        actions.pack(fill="x")
        self.refresh_btn = self.button(actions, "刷新设备", self.refresh_devices)
        self.refresh_btn.pack(side="left")
        self.cable_btn = self.button(actions, "检查虚拟麦克风", self.cable_help, "link")
        pack(self.cable_btn, side="left", spacing={"padx": (6, 0)})
        self.rule(devices, spacing={"pady": (12, 10)})
        self.label(devices, "登录启动", "section").pack(anchor="w")
        self.startup_switches = []
        for variable in (self.startup_var, self.startup_meeting_var):
            control = ttk.Checkbutton(devices, variable=variable, command=self.save_startup, takefocus=True)
            control.bind("<Return>", lambda _, switch=control: switch.invoke())
            pack(control, fill="x", spacing={"pady": (6, 0)})
            self.startup_switches.append(control)
        self.refresh_startup_switches()
        pack(self.label(devices, "自动会议降噪需要先开启登录启动，并录入本人声音。", "small", color=p.dim),
             anchor="w", spacing={"pady": (6, 0)})

        self.ptt_switch = ttk.Checkbutton(ptt, text="按住右 Ctrl 传声", variable=self.ptt_var,
                                          style="ClearMic.TCheckbutton", takefocus=True)
        self.ptt_switch.pack(anchor="w")
        self.ptt_switch.bind("<Return>", lambda _: self.ptt_switch.invoke())
        pack(self.label(ptt, "开启后，会议仅在按住右 Ctrl 或下方按钮时传声。", "small", color=p.muted),
             anchor="w", spacing={"pady": (4, 12)})
        controls = tk.Frame(ptt, bg=p.card)
        controls.pack(fill="x")
        self.start_btn = self.button(controls, "手动开始", self.start_live)
        self.start_btn.pack(side="left")
        self.stop_btn = self.button(controls, "停止处理", self.stop)
        pack(self.stop_btn, side="left", spacing={"padx": 8})
        self.hold_btn = self.button(controls, "按住传声", lambda: None)
        self.hold_btn.pack(side="left")
        self.hold_btn.bind("<ButtonPress-1>", lambda _: setattr(self, "hold_pressed", True))
        for event in ("<ButtonRelease-1>", "<Leave>", "<FocusOut>"):
            self.hold_btn.bind(event, lambda _: setattr(self, "hold_pressed", False), add="+")

        top = tk.Frame(latency, bg=p.card)
        top.pack(fill="x")
        self.label(top, "输出缓冲", "action").pack(side="left")
        self.latency_combo = self.combobox(top, textvariable=self.latency_var, width=24,
                            values=("低延迟 · 60 ms 缓冲", "均衡 · 80 ms 缓冲", "稳健 · 160 ms 缓冲"))
        pack(self.latency_combo, side="left", spacing={"padx": 12})
        self.button(top, "导出诊断", self.export_diagnostics).pack(side="right")
        pack(self.label(latency, "出现断续时可增加缓冲。总延迟还包括模型和音频设备的耗时。",
                        "small", color=p.muted), anchor="w", spacing={"pady": (8, 10)})
        shell, metrics = self.rounded_container(latency, "subtle", 8, 12, 10)
        shell.pack(fill="x")
        self.flow(metrics, self.stats_var, None, font="body", color=p.text).pack(fill="x")

        self.label(recordings, "使用同一段录音比较不同模式。原声和处理结果会保存到本机。", "body").pack(anchor="w")
        sources = tk.Frame(recordings, bg=p.card)
        pack(sources, fill="x", spacing={"pady": (10, 0)})
        self.record_test_btn = self.button(sources, "录制 12 秒", self.test_record)
        self.record_test_btn.pack(side="left")
        self.import_test_btn = self.button(sources, "导入 WAV", self.import_test)
        pack(self.import_test_btn, side="left", spacing={"padx": 8})
        self.reprocess_btn = self.button(sources, "用当前模式重新处理", self.reprocess_test)
        self.reprocess_btn.pack(side="left")
        self.rule(recordings, spacing={"pady": (12, 10)})
        self.flow(recordings, self.test_var, None, font="small").pack(fill="x")
        playback = tk.Frame(recordings, bg=p.card)
        pack(playback, fill="x", spacing={"pady": (8, 0)})
        self.play_raw_btn = self.button(playback, "播放原声", lambda: self.play("original.wav"))
        self.play_raw_btn.pack(side="left")
        self.play_clean_btn = self.button(playback, "播放处理后", lambda: self.play("processed.wav"))
        pack(self.play_clean_btn, side="left", spacing={"padx": 8})
        self.button(playback, "打开录音文件夹", self.open_tests, "link").pack(side="right")

    def select_settings_tab(self, selected):
        self.selected_tab = selected
        for key, page in self.settings_pages.items():
            if key == selected:
                page.pack(fill="x")
            else:
                page.pack_forget()
        self.paint_buttons()

    def show_settings_card(self, *, scroll=True):
        self.drawer_open = True
        self.settings_card.pack(before=self.footer, fill="x", pady=(self.px(12), 0))
        self.settings_btn.configure(text="收起设置")
        self.paint_buttons()
        if scroll:
            self.update_idletasks()
            top = self.settings_card.winfo_rooty() - self.content.winfo_rooty() - self.px(12)
            self.viewport.yview_moveto(max(0, top) / max(1, self.content.winfo_height()))

    def toggle_settings(self):
        if self.drawer_open:
            self.drawer_open = False
            self.settings_card.pack_forget()
            self.settings_btn.configure(text="设备与设置")
            self.paint_buttons()
        else:
            self.show_settings_card()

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
        if not self.closed:
            self.show_window()
            self.select_settings_tab("diagnostics")
            self.show_settings_card()
            self.latency_combo.focus_set()

    def update_mic_hint(self, *_):
        name = self.input_var.get().partition("  ·  ")[2] or self.input_var.get()
        self.mic_hint.set(name or "未选择麦克风")

    def update_output_hint(self, *_):
        name = self.output_var.get().partition("  ·  ")[2] or self.output_var.get()
        self.output_hint.set(name or "未选择输出设备")

    def show_levels(self, input_db=None, output_db=None):
        visible = bool(self.winfo_ismapped())
        for db, label, meter in ((input_db, self.input_level, self.in_meter),
                                 (output_db, self.output_level, self.out_meter)):
            label.set("— dBFS" if db is None else f"{db:.0f} dBFS")
            level = 0 if db is None else min(60, max(0, 60 + db))
            meter.set_target(level, animate=self.motion.enabled and visible, reset=db is None)
