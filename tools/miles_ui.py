#!/usr/bin/env python3
"""Composants d'interface modernes pour les outils de bureau MILES.

Bibliothèque Tkinter autonome (stdlib uniquement, aucune dépendance à
l'exécution) : thème sombre néon, boutons arrondis animés, champs avec focus
animé, barre de progression lissée, cartes arrondies, navigation latérale,
en-tête lumineux, notifications glissantes et journal.

Utilisée par `miles_updates_console.py` et `miles_iso_drop.py`.
"""

from __future__ import annotations

import ctypes
import math
import os
import queue
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional

import tkinter as tk
import tkinter.font as tkfont

# ---------------------------------------------------------------------------
# Palette & polices
# ---------------------------------------------------------------------------

BG = "#060a12"
BG_SIDEBAR = "#080e1a"
BG_CARD = "#0d1627"
BG_CARD_2 = "#111d33"
BG_FIELD = "#0a1220"
BORDER = "#1b2c47"
BORDER_LIGHT = "#27415f"
TEXT = "#eef6ff"
TEXT_DIM = "#93a9c6"
TEXT_MUTED = "#5e7594"
ACCENT = "#22d3ee"
ACCENT_2 = "#2f7dff"
ACCENT_SOFT = "#38bdf8"
GOLD = "#f2b134"
SUCCESS = "#34d399"
DANGER = "#fb7185"
WARNING = "#fbbf24"

ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def _rgb(color: str) -> tuple[int, int, int]:
    try:
        color = color.lstrip("#")
        if len(color) != 6:
            raise ValueError
        return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)
    except (ValueError, AttributeError):
        return 6, 10, 18


def mix(a: str, b: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    return "#%02x%02x%02x" % (
        round(ra + (rb - ra) * t),
        round(ga + (gb - ga) * t),
        round(ba + (bb - ba) * t),
    )


def ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_quint(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 5


def ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def asset_path(name: str) -> Path:
    return ASSETS_DIR / name


def autowrap(label: tk.Label, minimum: int = 120) -> tk.Label:
    """Ajuste automatiquement la largeur de retour à la ligne d'un libellé."""
    try:
        label.configure(wraplength=minimum, anchor="w", justify="left")
    except tk.TclError:
        pass

    def _on_configure(event: Any) -> None:
        try:
            width = max(minimum, int(event.width) - 4)
            if abs(int(float(label.cget("wraplength") or 0)) - width) > 2:
                label.configure(wraplength=width)
        except (tk.TclError, ValueError):
            pass

    label.bind("<Configure>", _on_configure, add="+")
    return label


class Theme:
    """Polices choisies selon les familles réellement disponibles sous Windows."""

    def __init__(self, root: tk.Misc) -> None:
        try:
            families = set(tkfont.families(root))
        except tk.TclError:
            families = set()
        self.ui = next(
            (f for f in ("Segoe UI Variable Text", "Segoe UI", "Arial") if f in families),
            "Arial",
        )
        self.display = next(
            (
                f
                for f in ("Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI", "Arial")
                if f in families
            ),
            self.ui,
        )
        self.mono = next(
            (f for f in ("Cascadia Mono", "Consolas", "Courier New") if f in families),
            "Courier New",
        )

    def font(self, role: str) -> tuple[str, int] | tuple[str, int, str]:
        table: dict[str, tuple[str, int] | tuple[str, int, str]] = {
            "display": (self.display, 22, "bold"),
            "title": (self.display, 17, "bold"),
            "card": (self.display, 12, "bold"),
            "step": (self.ui, 10, "bold"),
            "brand": (self.display, 19, "bold"),
            "kicker": (self.ui, 8, "bold"),
            "body": (self.ui, 10),
            "body_bold": (self.ui, 10, "bold"),
            "body_large": (self.ui, 11),
            "small": (self.ui, 9),
            "small_bold": (self.ui, 9, "bold"),
            "tiny": (self.ui, 8),
            "tiny_bold": (self.ui, 8, "bold"),
            "mono": (self.mono, 9),
            "mono_small": (self.mono, 8),
            "button": (self.ui, 10, "bold"),
            "button_small": (self.ui, 9, "bold"),
            "nav": (self.ui, 10),
            "nav_bold": (self.ui, 10, "bold"),
        }
        return table.get(role, table["body"])


# ---------------------------------------------------------------------------
# Fenêtre & helpers Canvas
# ---------------------------------------------------------------------------

def _dark_titlebar(root: tk.Tk) -> None:
    if os.name != "nt":
        return
    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        if not hwnd:
            hwnd = root.winfo_id()
        value = ctypes.c_int(1)
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Windows 10 2004+ / 11)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(value), ctypes.sizeof(value)
        )
        # 33 = DWMWA_WINDOW_CORNER_PREFERENCE, 2 = ronds (Windows 11)
        corner = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner)
        )
    except Exception:  # noqa: BLE001
        pass


def setup_window(
    root: tk.Tk,
    title: str,
    width: int,
    height: int,
    min_width: int,
    min_height: int,
    *,
    icon_name: str = "miles-logo.ico",
) -> None:
    root.title(title)
    root.configure(bg=BG)
    root.minsize(min_width, min_height)
    try:
        root.update_idletasks()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        x = max(0, (sw - width) // 2)
        y = max(0, (sh - height) // 2 - 20)
        root.geometry(f"{width}x{height}+{x}+{y}")
    except tk.TclError:
        root.geometry(f"{width}x{height}")
    icon_candidates = [asset_path(icon_name), ASSETS_DIR.parent / icon_name]
    for icon in icon_candidates:
        if icon.is_file():
            try:
                root.iconbitmap(default=str(icon))
                break
            except tk.TclError:
                continue
    _dark_titlebar(root)
    # Fondu d'ouverture
    try:
        root.attributes("-alpha", 0.0)
        steps = 12

        def fade(step: int = 1) -> None:
            try:
                root.attributes("-alpha", ease_out(step / steps))
                if step < steps:
                    root.after(18, lambda: fade(step + 1))
            except tk.TclError:
                pass

        root.after(15, fade)
    except tk.TclError:
        pass


def rr_points(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    r = max(0.0, min(float(r), (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    return [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]


def draw_round_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    r: float,
    **kwargs: Any,
) -> int:
    pts = rr_points(x1, y1, x2, y2, r)
    opts = {"smooth": True, "splinesteps": 36}
    opts.update(kwargs)
    return canvas.create_polygon(pts, **opts)


def update_round_rect(
    canvas: tk.Canvas,
    item: int,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    r: float,
    **kwargs: Any,
) -> None:
    canvas.coords(item, *rr_points(x1, y1, x2, y2, r))
    if kwargs:
        canvas.itemconfigure(item, **kwargs)


# ---------------------------------------------------------------------------
# Champ de saisie
# ---------------------------------------------------------------------------

class NeonEntry(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        textvariable: Optional[tk.StringVar] = None,
        *,
        show: Optional[str] = None,
        width: int = 30,
        font_role: str = "body",
    ) -> None:
        super().__init__(
            parent,
            bg=BG_FIELD,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=BORDER,
            bd=0,
        )
        self._t = 0.0
        self._target = 0.0
        self._anim: Optional[str] = None
        self.entry = tk.Entry(
            self,
            textvariable=textvariable,
            show=show or "",
            bg=BG_FIELD,
            fg=TEXT,
            insertbackground=ACCENT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=theme.font(font_role),
            width=width,
            selectbackground=ACCENT_2,
            selectforeground=TEXT,
            disabledbackground=BG_FIELD,
            disabledforeground=TEXT_MUTED,
            readonlybackground=BG_FIELD,
        )
        self.entry.pack(fill="both", expand=True, padx=12, pady=10)
        self.entry.bind("<FocusIn>", lambda _e: self._animate(1.0), add="+")
        self.entry.bind("<FocusOut>", lambda _e: self._animate(0.0), add="+")

    def _animate(self, target: float) -> None:
        self._target = target
        if self._anim is None:
            self._step()

    def _step(self) -> None:
        self._anim = None
        delta = self._target - self._t
        if abs(delta) <= 0.03:
            self._t = self._target
            self.configure(highlightbackground=mix(BORDER, ACCENT, self._t))
            return
        self._t += delta * 0.32
        self.configure(highlightbackground=mix(BORDER, ACCENT, self._t))
        self._anim = self.after(16, self._step)

    def get(self) -> str:
        return self.entry.get()

    def set(self, value: str) -> None:
        self.entry.delete(0, "end")
        self.entry.insert(0, value)


# ---------------------------------------------------------------------------
# Bouton arrondi animé
# ---------------------------------------------------------------------------

class NeonButton(tk.Canvas):
    _STYLES: dict[str, dict[str, str]] = {
        "primary": {
            "fill": "#158df2",
            "fill_hover": "#2cb6ff",
            "border": "#42c2ff",
            "border_hover": "#9be7ff",
            "text": "#ffffff",
            "glow": "#1e9bff",
        },
        "secondary": {
            "fill": "#11213a",
            "fill_hover": "#1a3358",
            "border": "#29476d",
            "border_hover": "#45a8ff",
            "text": "#dbeafe",
            "glow": "#2f7dff",
        },
        "ghost": {
            "fill": BG,
            "fill_hover": "#0f1e35",
            "border": BG,
            "border_hover": "#1f3858",
            "text": "#9db3d1",
            "glow": "#1f3858",
        },
        "danger": {
            "fill": "#2b1520",
            "fill_hover": "#48202e",
            "border": "#602838",
            "border_hover": "#fb7185",
            "text": "#ffc4ce",
            "glow": "#fb7185",
        },
        "approve": {
            "fill": "#0e8a79",
            "fill_hover": "#14ad98",
            "border": "#34d3bd",
            "border_hover": "#9cf3e5",
            "text": "#ffffff",
            "glow": "#2dd4bf",
        },
        "disabled": {
            "fill": "#0f1a2d",
            "fill_hover": "#0f1a2d",
            "border": "#1a2b44",
            "border_hover": "#1a2b44",
            "text": "#4c617e",
            "glow": "#0f1a2d",
        },
    }

    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        text: str,
        command: Optional[Callable[[], None]] = None,
        *,
        kind: str = "primary",
        height: int = 44,
        width: int = 200,
        font_role: str = "button",
        radius: int = 13,
        bg: Optional[str] = None,
    ) -> None:
        parent_bg = bg or _widget_bg(parent)
        super().__init__(
            parent,
            height=height,
            width=width,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            takefocus=1,
        )
        self.theme = theme
        self.kind = kind
        self.command = command
        self.height_px = height
        self.radius = radius
        self.base_bg = parent_bg
        self.font = theme.font(font_role)
        self._text = text
        self._hover = 0.0
        self._hover_target = 0.0
        self._anim: Optional[str] = None
        self._enabled = True
        self._pressed = False
        self._focused = False
        self._glow_item = draw_round_rect(
            self, 1, 1, width - 1, height - 1, radius, fill="", outline=parent_bg, width=2
        )
        self._bg_item = draw_round_rect(
            self, 2, 2, width - 2, height - 2, radius - 1, fill="#158df2", outline=BORDER, width=1
        )
        self._text_item = self.create_text(
            width / 2, height / 2, text=text, fill=TEXT, font=self.font
        )
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Return>", lambda _e: self._invoke())
        self.bind("<space>", lambda _e: self._invoke())
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        if self._enabled == enabled:
            return
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        if not enabled:
            self._hover_target = 0.0
            self._animate_hover()
        self._draw()

    def set_text(self, text: str) -> None:
        self._text = text
        self.itemconfigure(self._text_item, text=text)
        self._draw()

    def _style(self) -> dict[str, str]:
        return self._STYLES["disabled"] if not self._enabled else self._STYLES[self.kind]

    def _on_enter(self, _e: Any) -> None:
        if not self._enabled:
            return
        self._hover_target = 1.0
        self._animate_hover()

    def _on_leave(self, _e: Any) -> None:
        self._hover_target = 0.0
        self._pressed = False
        self._animate_hover()

    def _on_press(self, _e: Any) -> None:
        if not self._enabled:
            return
        self._pressed = True
        self._draw()

    def _on_release(self, event: Any) -> None:
        if not self._enabled:
            return
        inside = 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
        was_pressed = self._pressed
        self._pressed = False
        if was_pressed and inside:
            self._draw()
            self._invoke()
        else:
            self._draw()

    def _on_focus_in(self, _e: Any) -> None:
        self._focused = True
        self._draw()

    def _on_focus_out(self, _e: Any) -> None:
        self._focused = False
        self._draw()

    def _invoke(self) -> None:
        if self._enabled and self.command:
            self.command()

    def _animate_hover(self) -> None:
        if self._anim is None:
            self._hover_step()

    def _hover_step(self) -> None:
        self._anim = None
        delta = self._hover_target - self._hover
        if abs(delta) <= 0.03:
            self._hover = self._hover_target
            self._draw()
            return
        self._hover += delta * 0.34
        self._draw()
        self._anim = self.after(16, self._hover_step)

    def _draw(self) -> None:
        w = max(self.winfo_width(), 20)
        h = max(self.winfo_height(), 20)
        style = self._style()
        t = self._hover if self._enabled else 0.0
        fill = mix(style["fill"], style["fill_hover"], t)
        border = mix(style["border"], style["border_hover"], t)
        text_color = style["text"]
        glow = mix(self.base_bg, style["glow"], 0.28 * t) if self._enabled else self.base_bg
        if self._focused and self._enabled:
            glow = mix(self.base_bg, ACCENT, 0.75)
        if self._pressed:
            fill = mix(fill, "#000000", 0.14)
        offset = 1 if self._pressed else 0
        update_round_rect(self, self._glow_item, 1, 1, w - 1, h - 1, self.radius, outline=glow, width=2)
        update_round_rect(
            self,
            self._bg_item,
            2,
            2 + offset,
            w - 2,
            h - 2 + offset,
            max(1, self.radius - 1),
            fill=fill,
            outline=border,
            width=1,
        )
        self.coords(self._text_item, w / 2, h / 2 + offset)
        self.itemconfigure(self._text_item, fill=text_color, text=self._text)


# ---------------------------------------------------------------------------
# Carte arrondie
# ---------------------------------------------------------------------------

class RoundedCard(tk.Canvas):
    def __init__(
        self,
        parent: tk.Misc,
        *,
        pad: int = 20,
        radius: int = 18,
        fill: str = BG_CARD,
        outline: str = BORDER,
        bg: Optional[str] = None,
        height: int = 80,
    ) -> None:
        parent_bg = bg or _widget_bg(parent)
        super().__init__(
            parent,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            height=height,
            **{},
        )
        self.pad = pad
        self.radius = radius
        self.fill = fill
        self.outline = outline
        self.body = tk.Frame(self, bg=fill)
        self._shape = draw_round_rect(
            self, 1, 1, 100, height - 1, radius, fill=fill, outline=outline, width=1
        )
        self._window = self.create_window(pad, pad, anchor="nw", window=self.body)
        self.bind("<Configure>", self._on_configure)
        self.body.bind("<Configure>", self._on_body)
        self.after_idle(self._sync)

    def _on_configure(self, _event: Any) -> None:
        self._sync()

    def _on_body(self, _event: Any) -> None:
        self._sync()

    def _sync(self) -> None:
        try:
            w = self.winfo_width()
            h = self.winfo_height()
        except tk.TclError:
            return
        if w <= 2:
            return
        update_round_rect(self, self._shape, 1, 1, w - 1, h - 1, self.radius, fill=self.fill, outline=self.outline)
        self.coords(self._window, self.pad, self.pad)
        self.itemconfigure(self._window, width=max(1, w - 2 * self.pad))
        req = self.body.winfo_reqheight() + 2 * self.pad
        if req > 4 and abs(req - h) > 1:
            self.configure(height=req)

    def set_colors(self, fill: Optional[str] = None, outline: Optional[str] = None) -> None:
        if fill is not None:
            self.fill = fill
            self.body.configure(bg=fill)
        if outline is not None:
            self.outline = outline
        self._sync()


def _widget_bg(widget: tk.Misc) -> str:
    try:
        return str(widget.cget("bg"))
    except Exception:  # noqa: BLE001
        try:
            return str(widget.cget("background"))
        except Exception:  # noqa: BLE001
            return BG


# ---------------------------------------------------------------------------
# Barre de progression lissée
# ---------------------------------------------------------------------------

class NeonProgress(tk.Canvas):
    def __init__(self, parent: tk.Misc, *, height: int = 10, bg: Optional[str] = None) -> None:
        super().__init__(
            parent,
            height=height,
            bg=bg or _widget_bg(parent),
            highlightthickness=0,
            bd=0,
        )
        self.height_px = height
        self._value = 0.0
        self._target = 0.0
        self._shimmer = 0.0
        self._anim: Optional[str] = None
        self._track = draw_round_rect(self, 0, 1, 10, height - 1, height / 2, fill="#12233b", outline="")
        self._fill = draw_round_rect(self, 0, 1, 0, height - 1, height / 2, fill=ACCENT, outline="")
        self._shine = draw_round_rect(self, 0, 2, 0, height - 2, max(1, height / 2 - 1), fill="#c8f6ff", outline="")
        self._glow = draw_round_rect(self, 0, 1, 0, height - 1, height / 2, fill="", outline="", width=1)
        self.bind("<Configure>", lambda _e: self._draw())
        self.after_idle(self._draw)

    def set(self, value: float, animate: bool = True) -> None:
        self._target = max(0.0, min(100.0, float(value)))
        if not animate:
            self._value = self._target
            self._draw()
            return
        self._ensure_anim()

    def reset(self) -> None:
        self._target = 0.0
        self._value = 0.0
        self._draw()

    def _ensure_anim(self) -> None:
        if self._anim is None:
            self._anim = self.after(30, self._step)

    def _step(self) -> None:
        self._anim = None
        delta = self._target - self._value
        active = abs(delta) > 0.25
        if active:
            self._value += delta * (0.24 if delta > 0 else 0.35)
            if abs(self._target - self._value) <= 0.2:
                self._value = self._target
        if 0.5 < self._target < 99.5 or active:
            self._shimmer = (self._shimmer + 0.035) % 1.0
        self._draw()
        if active:
            self._anim = self.after(30, self._step)
        elif 0.5 < self._target < 99.5:
            self._anim = self.after(45, self._step)

    def _draw(self) -> None:
        try:
            w = max(self.winfo_width(), 10)
        except tk.TclError:
            return
        h = self.height_px
        update_round_rect(self, self._track, 0, 1, w, h - 1, h / 2, fill="#12233b")
        filled = w * (self._value / 100.0)
        if filled < 2:
            for item in (self._fill, self._shine, self._glow):
                self.coords(item, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
            return
        r = h / 2
        update_round_rect(self, self._fill, 0, 1, max(filled, h), h - 1, r, fill=ACCENT_2)
        update_round_rect(self, self._glow, 0, 1, max(filled, h), h - 1, r, outline=mix(BG, ACCENT, 0.35), width=1)
        # Reflet lumineux qui glisse dans la barre remplie
        if filled > 46:
            span = filled - 28
            sx = (span * self._shimmer) if span > 0 else 0
            update_round_rect(self, self._shine, sx + 4, 2.5, sx + 30, h - 2.5, max(1.0, (h - 5) / 2), fill="#7fe3ff")
        else:
            self.coords(self._shine, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)


# ---------------------------------------------------------------------------
# En-tête animé (aurore)
# ---------------------------------------------------------------------------

class AuroraHeader(tk.Canvas):
    def __init__(self, parent: tk.Misc, theme: Theme, *, height: int = 106) -> None:
        super().__init__(parent, height=height, bg=BG, highlightthickness=0, bd=0)
        self.theme = theme
        self.height_px = height
        self._phase = 0.0
        self._orbs: list[tuple[int, float, float, float, str]] = []
        # Deux halos doux dessinés par anneaux concentriques
        for ox, oy, radius, color in (
            (0.80, 0.38, 190, "#0e4f86"),
            (0.95, 0.85, 150, "#123a6b"),
        ):
            for step in range(14):
                frac = step / 13.0
                r = radius * (1.0 - frac * 0.92)
                col = mix(BG, color, 0.04 + frac**2.2 * 0.34)
                item = self.create_oval(0, 0, 0, 0, outline="", fill=col)
                self._orbs.append((item, ox, oy, r, col))
        self._line = self.create_line(0, height - 1, 9999, height - 1, fill="#101e33")
        self._kicker = self.create_text(32, 22, anchor="w", text="", fill=ACCENT, font=theme.font("kicker"))
        self._title = self.create_text(32, 46, anchor="w", text="", fill=TEXT, font=theme.font("title"))
        self._subtitle = self.create_text(32, 76, anchor="w", text="", fill=TEXT_DIM, font=theme.font("small"))
        self._title_x = 32.0
        self._title_target = 32.0
        self._title_anim: Optional[str] = None
        self.bind("<Configure>", lambda _e: self._draw())
        self.after(40, self._tick)

    def set_text(self, title: str, subtitle: str, kicker: str = "MILES") -> None:
        self.itemconfigure(self._kicker, text=kicker.upper())
        self.itemconfigure(self._title, text=title)
        self.itemconfigure(self._subtitle, text=subtitle)
        self._title_x = 44.0
        self._title_target = 32.0
        if self._title_anim is None:
            self._title_step()

    def _title_step(self) -> None:
        self._title_anim = None
        delta = self._title_target - self._title_x
        if abs(delta) <= 0.4:
            self._title_x = self._title_target
        else:
            self._title_x += delta * 0.32
            self._title_anim = self.after(16, self._title_step)
        self.coords(self._title, self._title_x, 46)
        self.coords(self._subtitle, self._title_x, 76)

    def _tick(self) -> None:
        self._phase += 0.055
        self._draw()
        self.after(85, self._tick)

    def _draw(self) -> None:
        try:
            w = max(self.winfo_width(), 100)
        except tk.TclError:
            return
        self.coords(self._line, 0, self.height_px - 1, w, self.height_px - 1)
        for idx, (item, ox, oy, radius, _col) in enumerate(self._orbs):
            drift = math.sin(self._phase + idx * 0.17) * 10
            cx = w * ox + drift * 0.6
            cy = self.height_px * oy + math.cos(self._phase * 0.8 + idx * 0.1) * 4
            x0 = cx - radius + drift * 0.25
            y0 = cy - radius * 0.62
            x1 = cx + radius + drift * 0.25
            y1 = cy + radius * 0.62
            self.coords(item, x0, y0, x1, y1)


# ---------------------------------------------------------------------------
# Barre latérale & navigation
# ---------------------------------------------------------------------------

def _draw_icon(canvas: tk.Canvas, kind: str, cx: float, cy: float, color: str, tag: str = "icon") -> None:
    w = 2.0
    if kind == "upload":
        canvas.create_line(cx, cy + 6, cx, cy - 6, fill=color, width=w, capstyle="round", tags=tag)
        canvas.create_line(cx - 4, cy - 2, cx, cy - 6, fill=color, width=w, capstyle="round", tags=tag)
        canvas.create_line(cx + 4, cy - 2, cx, cy - 6, fill=color, width=w, capstyle="round", tags=tag)
        canvas.create_line(cx - 6, cy + 6, cx + 6, cy + 6, fill=color, width=w, capstyle="round", tags=tag)
    elif kind == "check":
        canvas.create_line(cx - 6, cy + 1, cx - 2, cy + 5, fill=color, width=w, capstyle="round", tags=tag)
        canvas.create_line(cx - 2, cy + 5, cx + 6, cy - 5, fill=color, width=w, capstyle="round", tags=tag)
    elif kind == "settings":
        for i, dy in enumerate((-5, 0, 5)):
            canvas.create_line(cx - 7, cy + dy, cx + 7, cy + dy, fill=color, width=w, capstyle="round", tags=tag)
            knob_x = cx + (-3, 3, -1)[i]
            canvas.create_oval(
                knob_x - 2.2, cy + dy - 2.2, knob_x + 2.2, cy + dy + 2.2,
                fill=BG_SIDEBAR, outline=color, width=w, tags=tag,
            )
    elif kind == "log":
        for i, width in enumerate((14, 10, 12)):
            y = cy - 5 + i * 5
            canvas.create_oval(cx - 7, y - 1.3, cx - 4.4, y + 1.3, fill=color, outline="", tags=tag)
            canvas.create_line(cx - 2, y, cx - 2 + width, y, fill=color, width=w, capstyle="round", tags=tag)
    elif kind == "iso":
        canvas.create_oval(cx - 7, cy - 7, cx + 7, cy + 7, outline=color, width=w, tags=tag)
        canvas.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill=color, outline="", tags=tag)
        canvas.create_arc(cx - 10, cy - 10, cx + 10, cy + 10, start=210, extent=90, style="arc", outline=color, width=1.4, tags=tag)
    else:
        canvas.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, outline=color, width=w, tags=tag)


class NavItem(tk.Canvas):
    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        label: str,
        glyph: str,
        command: Callable[[], None],
        *,
        height: int = 44,
    ) -> None:
        super().__init__(parent, height=height, bg=BG_SIDEBAR, highlightthickness=0, bd=0, cursor="hand2")
        self.theme = theme
        self.command = command
        self._label = label
        self._glyph = glyph
        self._active = 0.0
        self._active_target = 0.0
        self._hover = 0.0
        self._hover_target = 0.0
        self._anim: Optional[str] = None
        self._badge = 0
        self._badge_scale = 1.0
        self._badge_anim: Optional[str] = None
        self._pill = draw_round_rect(self, 0, 4, 200, height - 4, 12, fill=BG_SIDEBAR, outline="")
        self._bar = draw_round_rect(self, 0, 12, 3, height - 12, 2, fill=BG_SIDEBAR, outline="")
        self._label_id = self.create_text(46, height / 2, anchor="w", text=label, fill=TEXT_MUTED, font=theme.font("nav"))
        self._icon_tag = f"icon{id(self)}"
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", lambda _e: self._set_hover(1.0))
        self.bind("<Leave>", lambda _e: self._set_hover(0.0))
        self.bind("<Button-1>", lambda _e: self.command())
        self.after_idle(self._draw)

    def set_active(self, active: bool) -> None:
        target = 1.0 if active else 0.0
        if target == self._active_target:
            return
        self._active_target = target
        self._ensure_anim()

    def set_badge(self, count: int) -> None:
        if count != self._badge:
            self._badge = max(0, int(count))
            self._badge_scale = 1.45
            self._ensure_anim()
        self._draw()

    def _set_hover(self, value: float) -> None:
        self._hover_target = value
        self._ensure_anim()

    def _ensure_anim(self) -> None:
        if self._anim is None:
            self._anim = self.after(16, self._step)

    def _step(self) -> None:
        self._anim = None
        busy = False
        for attr, target in (("_active", self._active_target), ("_hover", self._hover_target)):
            cur = getattr(self, attr)
            delta = target - cur
            if abs(delta) > 0.02:
                setattr(self, attr, cur + delta * 0.3)
                busy = True
        if self._badge_scale > 1.001:
            self._badge_scale += (1.0 - self._badge_scale) * 0.26
            if abs(self._badge_scale - 1.0) <= 0.002:
                self._badge_scale = 1.0
            busy = True
        self._draw()
        if busy:
            self._anim = self.after(16, self._step)

    def _draw(self) -> None:
        try:
            w = max(self.winfo_width(), 60)
            h = self.winfo_height()
        except tk.TclError:
            return
        active = self._active
        hover = self._hover * (1.0 - active * 0.5)
        fill = mix(BG_SIDEBAR, "#0e2138", max(active, hover * 0.55))
        bar = mix(BG_SIDEBAR, ACCENT, active)
        update_round_rect(self, self._pill, 0, 4, w, h - 4, 12, fill=fill, outline="")
        update_round_rect(self, self._bar, 0, 12, 3.2, h - 12, 1.6, fill=bar)
        text_color = mix(TEXT_MUTED, TEXT, max(active, hover * 0.7))
        icon_color = mix(TEXT_MUTED, ACCENT if self._active_target else TEXT, max(active, hover * 0.7))
        self.itemconfigure(self._label_id, fill=text_color, font=self.theme.font("nav_bold" if active > 0.5 else "nav"))
        self.delete(self._icon_tag)
        _draw_icon(self, self._glyph, 25, h / 2, icon_color, tag=self._icon_tag)
        self.delete("badge")
        if self._badge > 0:
            text = str(self._badge)
            cx = w - 24
            cy = h / 2
            r = 9.5 * self._badge_scale
            self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=GOLD, outline="#ffe2a3", width=1, tags="badge")
            self.create_text(cx, cy, text=text, fill="#1c1302", font=self.theme.font("tiny_bold"), tags="badge")


class Sidebar(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        *,
        app_name: str,
        tagline: str,
    ) -> None:
        super().__init__(parent, bg=BG_SIDEBAR, width=242)
        self.theme = theme
        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        brand = tk.Frame(self, bg=BG_SIDEBAR)
        brand.grid(row=0, column=0, sticky="ew", padx=20, pady=(24, 18))
        self._logo_img: Optional[tk.PhotoImage] = None
        logo_file = asset_path("miles-logo-64.png")
        if logo_file.is_file():
            try:
                self._logo_img = tk.PhotoImage(file=str(logo_file))
                self._logo_img = self._logo_img.subsample(1, 1)
                logo = tk.Label(brand, image=self._logo_img, bg=BG_SIDEBAR, bd=0)
                # redimensionnement exact via la variante 48 px
                small = asset_path("miles-logo-48.png")
                if small.is_file():
                    self._logo_img = tk.PhotoImage(file=str(small))
                    logo.configure(image=self._logo_img)
                logo.pack(side="left")
            except tk.TclError:
                pass
        text_box = tk.Frame(brand, bg=BG_SIDEBAR)
        text_box.pack(side="left", padx=(12, 0))
        tk.Label(
            text_box,
            text=app_name,
            bg=BG_SIDEBAR,
            fg=TEXT,
            font=theme.font("brand"),
        ).pack(anchor="w")
        tk.Label(
            text_box,
            text=tagline.upper(),
            bg=BG_SIDEBAR,
            fg=ACCENT,
            font=theme.font("tiny_bold"),
        ).pack(anchor="w", pady=(1, 0))

        tk.Label(
            self,
            text="NAVIGATION",
            bg=BG_SIDEBAR,
            fg=TEXT_MUTED,
            font=theme.font("tiny_bold"),
        ).grid(row=1, column=0, sticky="w", padx=24, pady=(8, 6))

        self.nav_box = tk.Frame(self, bg=BG_SIDEBAR)
        self.nav_box.grid(row=2, column=0, sticky="new", padx=12)
        self.items: dict[str, NavItem] = {}

        self.bottom = tk.Frame(self, bg=BG_SIDEBAR)
        self.bottom.grid(row=3, column=0, sticky="ew", padx=16, pady=(10, 18))
        self.status_card = RoundedCard(
            self.bottom,
            pad=12,
            radius=13,
            fill="#0a1526",
            outline="#172b47",
            bg=BG_SIDEBAR,
            height=64,
        )
        self.status_card.pack(fill="x")
        row = tk.Frame(self.status_card.body, bg="#0a1526")
        row.pack(fill="x")
        self._dot = tk.Canvas(row, width=18, height=18, bg="#0a1526", highlightthickness=0, bd=0)
        self._dot.pack(side="left", anchor="n")
        self._dot_item = self._dot.create_oval(4, 4, 14, 14, fill=TEXT_MUTED, outline="")
        self._dot_ring = self._dot.create_oval(2, 2, 16, 16, fill="", outline="", width=1.5)
        info = tk.Frame(row, bg="#0a1526")
        info.pack(side="left", padx=(8, 0), fill="x", expand=True)
        self._status_title = tk.Label(
            info, text="Non connecté", bg="#0a1526", fg=TEXT, font=theme.font("small_bold"), anchor="w"
        )
        self._status_title.pack(fill="x")
        self._status_sub = tk.Label(
            info, text="Jeton GitHub requis", bg="#0a1526", fg=TEXT_MUTED, font=theme.font("tiny"), anchor="w"
        )
        self._status_sub.pack(fill="x", pady=(1, 0))
        self._status_color = TEXT_MUTED
        self._phase = 0.0
        self._pulse()

    def add_nav(self, key: str, label: str, glyph: str, command: Callable[[], None]) -> NavItem:
        item = NavItem(self.nav_box, self.theme, label, glyph, command)
        item.pack(fill="x", pady=2)
        self.items[key] = item
        return item

    def set_active(self, key: str) -> None:
        for item_key, item in self.items.items():
            item.set_active(item_key == key)

    def set_badge(self, key: str, count: int) -> None:
        item = self.items.get(key)
        if item is not None:
            item.set_badge(count)

    def set_status(self, title: str, subtitle: str, state: str = "ok") -> None:
        color = {"ok": SUCCESS, "warn": WARNING, "off": DANGER, "idle": TEXT_MUTED}.get(state, TEXT_MUTED)
        self._status_color = color
        self._status_title.configure(text=title)
        self._status_sub.configure(text=subtitle)
        self._dot.itemconfigure(self._dot_item, fill=color)
        self._pulse(force=True)

    def _pulse(self, force: bool = False) -> None:
        self._phase = (self._phase + 0.09) % (2 * math.pi)
        if self._status_color in (SUCCESS, WARNING, ACCENT, DANGER):
            glow = 0.5 + 0.5 * math.sin(self._phase)
            ring = mix("#0a1526", self._status_color, 0.25 + 0.45 * glow)
            self._dot.itemconfigure(self._dot_ring, outline=ring)
        else:
            self._dot.itemconfigure(self._dot_ring, outline="")
        self.after(70, self._pulse)


# ---------------------------------------------------------------------------
# Zone de dépôt
# ---------------------------------------------------------------------------

class DropZone(tk.Canvas):
    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        *,
        title: str,
        subtitle: str,
        command: Callable[[], None],
        glyph: str = "upload",
        height: int = 148,
    ) -> None:
        super().__init__(
            parent,
            height=height,
            bg=_widget_bg(parent),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.theme = theme
        self.command = command
        self.title = title
        self.subtitle = subtitle
        self.glyph = glyph
        self.height_px = height
        self._hover = 0.0
        self._hover_target = 0.0
        self._drag = False
        self._anim: Optional[str] = None
        self._selected = False
        self._meta_text = ""
        self._zone = draw_round_rect(self, 2, 2, 100, height - 2, 16, fill=BG_FIELD, outline=BORDER, width=1)
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", lambda _e: self._set_hover(1.0))
        self.bind("<Leave>", lambda _e: self._set_hover(0.0))
        self.bind("<Button-1>", lambda _e: self.command())

    def _set_hover(self, value: float) -> None:
        self._hover_target = value
        if self._anim is None:
            self._anim = self.after(16, self._step)

    def _step(self) -> None:
        self._anim = None
        delta = self._hover_target - self._hover
        if abs(delta) <= 0.02:
            self._hover = self._hover_target
            self._draw()
            return
        self._hover += delta * 0.3
        self._draw()
        self._anim = self.after(16, self._step)

    def set_drag(self, active: bool) -> None:
        self._drag = active
        self._draw()

    def set_file(self, name: str, meta: str = "", ok: bool = True) -> None:
        self._selected = True
        self.title = name
        self.subtitle = meta
        self._meta_text = meta
        self._ok = ok
        self._draw()

    def reset(self, title: str, subtitle: str) -> None:
        self._selected = False
        self.title = title
        self.subtitle = subtitle
        self._draw()

    def _draw(self) -> None:
        try:
            w = max(self.winfo_width(), 100)
            h = self.winfo_height()
        except tk.TclError:
            return
        hot = self._drag or self._hover > 0.02
        t = 1.0 if self._drag else self._hover
        fill = mix(BG_FIELD, "#0d2138", t * 0.8)
        outline = mix(BORDER, ACCENT, max(t, 0.35 if self._selected else 0.0))
        update_round_rect(self, self._zone, 2, 2, w - 2, h - 2, 16, fill=fill, outline=outline, width=2 if hot else 1)
        self.delete("content")
        cx = w / 2
        cy = h / 2
        # Pastille icône
        box = 44
        top = cy - 50
        draw_round_rect(
            self, cx - box / 2, top, cx + box / 2, top + box, 13,
            fill=mix(BG_CARD, ACCENT, 0.16 if hot else 0.08), outline=mix(BORDER, ACCENT, 0.4 if hot else 0.15), width=1, tags="content",
        )
        _draw_icon(self, self.glyph, cx, top + box / 2, ACCENT if hot or self._selected else TEXT_DIM, tag="content")
        title_font = self.theme.font("body_large") if not self._selected else self.theme.font("body_bold")
        self.create_text(
            cx, top + box + 20, text=self.title, fill=TEXT, font=title_font, width=max(100, w - 60), justify="center", tags="content"
        )
        sub_color = TEXT_DIM if not self._selected else (SUCCESS if getattr(self, "_ok", True) else DANGER)
        self.create_text(
            cx, top + box + 42, text=self.subtitle, fill=sub_color, font=self.theme.font("small"),
            width=max(100, w - 60), justify="center", tags="content",
        )
        for item in self.find_withtag("content"):
            self.tag_raise(item)


# ---------------------------------------------------------------------------
# Liste de résultats / puces
# ---------------------------------------------------------------------------

def make_chip(
    parent: tk.Misc,
    theme: Theme,
    text: str,
    *,
    fg: str = ACCENT,
    bg: Optional[str] = None,
    font_role: str = "tiny_bold",
) -> tk.Label:
    back = bg or mix(BG_CARD_2, fg, 0.14)
    return tk.Label(
        parent,
        text=text,
        bg=back,
        fg=fg,
        font=theme.font(font_role),
        padx=9,
        pady=3,
        bd=0,
    )


# ---------------------------------------------------------------------------
# Frise d'étapes (Miles Updates)
# ---------------------------------------------------------------------------

class StepTimeline(tk.Canvas):
    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        steps: list[tuple[str, str]],
        *,
        bg: Optional[str] = None,
    ) -> None:
        self.steps = steps
        self.step_height = 66
        height = 24 + self.step_height * len(steps) + 8
        super().__init__(
            parent,
            height=height,
            bg=bg or _widget_bg(parent),
            highlightthickness=0,
            bd=0,
        )
        self.theme = theme
        self.height_px = height
        self.states = ["idle"] * len(steps)
        self._phase = 0.0
        self._pulse_id: Optional[str] = None
        self.bind("<Configure>", lambda _e: self._draw())
        self.after_idle(self._draw)

    def set_states(self, states: list[str]) -> None:
        self.states = list(states) + ["idle"] * max(0, len(self.steps) - len(states))
        self._draw()
        if any(s == "active" for s in self.states):
            if self._pulse_id is None:
                self._pulse_id = self.after(75, self._pulse)
        elif self._pulse_id is not None:
            try:
                self.after_cancel(self._pulse_id)
            except Exception:  # noqa: BLE001
                pass
            self._pulse_id = None

    def _pulse(self) -> None:
        self._pulse_id = None
        if not any(s == "active" for s in self.states):
            return
        self._phase = (self._phase + 0.16) % (2 * math.pi)
        self._draw()
        self._pulse_id = self.after(75, self._pulse)

    def _draw(self) -> None:
        try:
            w = max(self.winfo_width(), 120)
        except tk.TclError:
            return
        self.delete("all")
        x_node = 22
        x_text = 48
        wrap = max(80, w - x_text - 8)
        for idx, (title, desc) in enumerate(self.steps):
            state = self.states[idx] if idx < len(self.states) else "idle"
            base_y = 26 + idx * self.step_height
            # Ligne verticale vers l'étape suivante
            if idx < len(self.steps) - 1:
                next_state = self.states[idx + 1] if idx + 1 < len(self.states) else "idle"
                line_col = ACCENT if state == "done" and next_state in ("active", "done") else "#1c304e"
                self.create_line(x_node, base_y + 11, x_node, base_y + self.step_height - 11, fill=line_col, width=2, capstyle="round")
            if state == "active":
                pulse = 0.5 + 0.5 * math.sin(self._phase)
                glow_r = 17 + 4 * pulse
                ring_col = mix(BG_CARD, ACCENT, 0.25 + 0.4 * pulse)
                self.create_oval(x_node - glow_r, base_y - glow_r + 11, x_node + glow_r, base_y + glow_r + 11, fill="", outline=ring_col, width=1.5)
                node_fill = ACCENT
                node_outline = "#c8f7ff"
                label_col = "#04131a"
            elif state == "done":
                node_fill = "#0f7f6e"
                node_outline = SUCCESS
                label_col = "#eafffb"
            elif state == "error":
                node_fill = "#4a1b27"
                node_outline = DANGER
                label_col = "#ffd5dc"
            else:
                node_fill = "#0f1e33"
                node_outline = "#263f61"
                label_col = TEXT_MUTED
            self.create_oval(x_node - 10, base_y + 1, x_node + 10, base_y + 21, fill=node_fill, outline=node_outline, width=1.5)
            if state == "done":
                self.create_line(x_node - 4, base_y + 11, x_node - 1, base_y + 14, fill=label_col, width=2, capstyle="round")
                self.create_line(x_node - 1, base_y + 14, x_node + 5, base_y + 6, fill=label_col, width=2, capstyle="round")
            elif state == "error":
                self.create_text(x_node, base_y + 11, text="!", fill=label_col, font=self.theme.font("tiny_bold"))
            else:
                self.create_text(x_node, base_y + 11, text=str(idx + 1), fill=label_col, font=self.theme.font("tiny_bold"))
            title_col = TEXT if state in ("active", "done") else (TEXT_DIM if state == "idle" else label_col)
            self.create_text(x_text, base_y + 1, anchor="nw", text=title, fill=title_col, font=self.theme.font("step"))
            self.create_text(x_text, base_y + 21, anchor="nw", text=desc, fill=TEXT_MUTED if state == "idle" else TEXT_DIM, font=self.theme.font("small"), width=wrap, justify="left")


# ---------------------------------------------------------------------------
# Notifications toast
# ---------------------------------------------------------------------------

class Toast(tk.Canvas):
    WIDTH = 356
    HEIGHT = 70

    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        title: str,
        message: str,
        kind: str,
        on_close: Callable[["Toast"], None],
    ) -> None:
        super().__init__(
            parent,
            width=self.WIDTH,
            height=self.HEIGHT,
            bg=BG,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.theme = theme
        self.on_close = on_close
        colors = {
            "info": ACCENT,
            "success": SUCCESS,
            "warn": WARNING,
            "error": DANGER,
            "approval": GOLD,
        }
        self.accent = colors.get(kind, ACCENT)
        draw_round_rect(self, 1, 1, self.WIDTH - 1, self.HEIGHT - 1, 14, fill="#111f35", outline=mix(BG, self.accent, 0.55), width=1)
        draw_round_rect(self, 1, 1, 5, self.HEIGHT - 1, 2, fill=self.accent, outline="")
        self.create_oval(20, 25, 38, 43, fill=mix("#111f35", self.accent, 0.25), outline=self.accent, width=1.5)
        self.create_text(29, 34, text="!", fill=self.accent, font=theme.font("small_bold"))
        self.create_text(50, 14, anchor="nw", text=title, fill=TEXT, font=theme.font("small_bold"))
        self.create_text(
            50, 33, anchor="nw", text=message[:120] + ("…" if len(message) > 120 else ""),
            fill=TEXT_DIM, font=theme.font("small"), width=286, justify="left",
        )
        self.bind("<Button-1>", lambda _e: self.on_close(self))


# ---------------------------------------------------------------------------
# Zone de défilement discrète (molette)
# ---------------------------------------------------------------------------

class ScrollArea(tk.Frame):
    def __init__(self, parent: tk.Misc, *, height: int = 220, bg: Optional[str] = None) -> None:
        fill = bg or _widget_bg(parent)
        super().__init__(parent, bg=fill, height=height)
        self.pack_propagate(False)
        self.canvas = tk.Canvas(self, bg=fill, highlightthickness=0, bd=0, height=height)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=fill)
        self._window = self.canvas.create_window((0, 0), anchor="nw", window=self.inner)
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._on_wheel))
        self.canvas.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))
        self.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._on_wheel))
        self.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def _on_inner(self, _event: Any) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event: Any) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)

    def _on_wheel(self, event: Any) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120), "units")


# ---------------------------------------------------------------------------
# Coque d'application (sidebar + header + vues + toasts + journal)
# ---------------------------------------------------------------------------

class MilesShell:
    def __init__(
        self,
        root: tk.Tk,
        *,
        window_title: str,
        app_name: str,
        tagline: str,
        width: int = 1120,
        height: int = 760,
        min_width: int = 1000,
        min_height: int = 690,
    ) -> None:
        self.root = root
        self.theme = Theme(root)
        setup_window(root, window_title, width, height, min_width, min_height)
        root.configure(bg=BG)
        root.grid_rowconfigure(0, weight=1)
        root.grid_columnconfigure(1, weight=1)

        self.sidebar = Sidebar(root, self.theme, app_name=app_name, tagline=tagline)
        self.sidebar.grid(row=0, column=0, sticky="nsew")

        self.main = tk.Frame(root, bg=BG)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(1, weight=1)
        self.main.grid_columnconfigure(0, weight=1)
        self.header = AuroraHeader(self.main, self.theme)
        self.header.grid(row=0, column=0, sticky="ew")
        self.content_host = tk.Frame(self.main, bg=BG)
        self.content_host.grid(row=1, column=0, sticky="nsew")

        self.views: dict[str, tk.Frame] = {}
        self.view_meta: dict[str, tuple[str, str]] = {}
        self.current_key: Optional[str] = None
        self._toasts: list[Toast] = []
        self._toast_counter = 0
        self._ui_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.log_entries: list[tuple[str, str, str]] = []
        self.log_text: Optional[tk.Text] = None
        self._view_anim: Optional[str] = None
        self.root.after(20, self._drain_queue)

    def post(self, callback: Callable[[], None]) -> None:
        """Planifie une action sur le fil Tk (sûr depuis un thread de travail)."""
        self._ui_queue.put(callback)

    def _drain_queue(self) -> None:
        while True:
            try:
                callback = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except Exception as exc:  # noqa: BLE001
                print(f"miles_ui: erreur de rappel : {type(exc).__name__}: {exc}", file=sys.stderr)
        try:
            self.root.after(25, self._drain_queue)
        except tk.TclError:
            pass

    def add_view(
        self,
        key: str,
        label: str,
        glyph: str,
        title: str,
        subtitle: str,
        builder: Callable[[tk.Frame], None],
    ) -> tk.Frame:
        frame = tk.Frame(self.content_host, bg=BG)
        builder(frame)
        self.views[key] = frame
        self.view_meta[key] = (title, subtitle)
        self.sidebar.add_nav(key, label, glyph, lambda k=key: self.show_view(k))
        return frame

    def show_view(self, key: str, animate: bool = True) -> None:
        if key not in self.views:
            return
        if self.current_key == key:
            return
        if self._view_anim is not None:
            try:
                self.root.after_cancel(self._view_anim)
            except Exception:  # noqa: BLE001
                pass
            self._view_anim = None
        old = self.views.get(self.current_key) if self.current_key else None
        if old is not None:
            old.place_forget()
        self.current_key = key
        self.sidebar.set_active(key)
        title, subtitle = self.view_meta[key]
        self.header.set_text(title, subtitle)
        frame = self.views[key]
        if not animate:
            frame.place(x=0, y=0, relwidth=1, relheight=1)
            return
        frame.place(x=26, y=0, relwidth=1, relheight=1)
        frame.lift()

        def step(t: float) -> None:
            self._view_anim = None
            try:
                frame.place_configure(x=int(26 * (1.0 - ease_out(t))))
            except tk.TclError:
                return
            if t < 1.0:
                self._view_anim = self.root.after(16, lambda: step(min(1.0, t + 0.11)))

        step(0.12)

    def set_status(self, title: str, subtitle: str, state: str = "ok") -> None:
        self.sidebar.set_status(title, subtitle, state)

    def set_badge(self, key: str, count: int) -> None:
        self.sidebar.set_badge(key, count)

    def toast(self, title: str, message: str, kind: str = "info") -> None:
        while len(self._toasts) >= 3:
            self._dismiss_toast(self._toasts[0], animate=False)
        toast = Toast(self.root, self.theme, title, message, kind, self._dismiss_toast)
        self._toasts.append(toast)
        self._place_toast(toast, animate_in=True)
        toast._dismiss_job = toast.after(4500, lambda t=toast: self._dismiss_toast(t))

    def _toast_y(self, toast: Toast) -> int:
        return 18 + self._toasts.index(toast) * (Toast.HEIGHT + 10)

    def _place_toast(self, toast: Toast, animate_in: bool = False) -> None:
        y = self._toast_y(toast)
        if not animate_in:
            toast.place(relx=1.0, x=-20, y=y, anchor="ne")
            return
        toast.place(relx=1.0, x=Toast.WIDTH + 24, y=y, anchor="ne")
        toast.tk.call("raise", toast._w)

        def step(t: float) -> None:
            try:
                x = int((Toast.WIDTH + 24) + (-20 - (Toast.WIDTH + 24)) * ease_out_quint(t))
                toast.place_configure(x=x)
            except tk.TclError:
                return
            if t < 1.0:
                toast.after(16, lambda: step(min(1.0, t + 0.12)))

        step(0.1)

    def _dismiss_toast(self, toast: Toast, animate: bool = True) -> None:
        if toast not in self._toasts:
            return
        job = getattr(toast, "_dismiss_job", None)
        if job is not None:
            try:
                toast.after_cancel(job)
            except Exception:  # noqa: BLE001
                pass
            toast._dismiss_job = None
        index = self._toasts.index(toast)
        self._toasts.pop(index)
        self._reflow_toasts()
        if not animate:
            toast.destroy()
            return

        def step(t: float) -> None:
            try:
                x = int(-20 + (Toast.WIDTH + 30) * ease_out(t))
                toast.place_configure(x=x)
            except tk.TclError:
                return
            if t < 1.0:
                toast.after(14, lambda: step(min(1.0, t + 0.16)))
            else:
                toast.destroy()

        step(0.12)

    def _reflow_toasts(self) -> None:
        for toast in list(self._toasts):
            try:
                toast.place_configure(y=self._toast_y(toast))
            except tk.TclError:
                pass

    # -- Journal ------------------------------------------------------------

    def log(self, message: str, level: str = "info") -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log_entries.append((stamp, level, message))
        if self.log_text is not None:
            try:
                self.log_text.configure(state="normal")
                self.log_text.insert("end", f"{stamp}  ", ("stamp",))
                self.log_text.insert("end", f"{message}\n", (level,))
                self.log_text.configure(state="disabled")
                self.log_text.see("end")
            except tk.TclError:
                pass

    def build_log_view(self, frame: tk.Frame) -> None:
        outer = tk.Frame(frame, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 22))
        card = RoundedCard(outer, pad=18, radius=18, fill=BG_CARD, outline=BORDER)
        card.pack(fill="both", expand=True)
        text = tk.Text(
            card.body,
            bg=BG_FIELD,
            fg=TEXT_DIM,
            insertbackground=ACCENT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=BORDER,
            font=self.theme.font("mono"),
            wrap="word",
            padx=14,
            pady=12,
            height=20,
            state="disabled",
        )
        text.pack(fill="both", expand=True)
        text.tag_configure("stamp", foreground=TEXT_MUTED)
        text.tag_configure("info", foreground=TEXT_DIM)
        text.tag_configure("success", foreground=SUCCESS)
        text.tag_configure("warn", foreground=WARNING)
        text.tag_configure("error", foreground=DANGER)
        self.log_text = text
        for stamp, level, message in self.log_entries:
            text.configure(state="normal")
            text.insert("end", f"{stamp}  ", ("stamp",))
            text.insert("end", f"{message}\n", (level,))
            text.configure(state="disabled")
