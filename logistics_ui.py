"""N.I.X. Logistics window: a route, cargo and fuel planner in N.I.X. Economy's style.

It is a second window of N.I.X. Economy: dark, any size, always on top if you like, without the Windows title bar if
you like, with sections that fold away. Show or hide it with the Logistics button or a keyboard shortcut that works
while the game has focus, and fold it to one line that shows the next stop.
"""
import ctypes
import json
import os
import re
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes
from tkinter import filedialog, messagebox, simpledialog, ttk

import contract_reader
import glyph_reader
from economy_core import APP_DIR, save_config
from i18n import fmt_number, fmt_scu, parse_scu, t
from gamedata import DRIVES
from knowledge import ship_data
from logistics_core import HULLC_SAFE, MAX_ACTIVE_CONTRACTS, Logistics, base_ship

BG, PANEL, BORDER, TEXT, MUTED, GOLD, GREEN, RED = (
    "#0b0f14", "#121922", "#1f2a36", "#d6dde6", "#7d8a99", "#f2b544", "#3ddc97", "#ff6b6b")
BLUE, FUEL = "#4cc9f0", "#ff9f1c"
BASE_WIDTH, BASE_HEIGHT = 440, 760
SCALE_MIN, SCALE_MAX, SCALE_STEP = 0.5, 3.0, 0.05
OPACITY_MIN = 0.2          # the window never becomes fully invisible
SECTIONS = ["overview", "route", "game", "add", "contracts", "ship", "controls", "log"]
DEFAULT_HOTKEY = "Ctrl+Shift+L"
REWARD_STEP = 250                 # every contract reward seen so far is a multiple of 250 aUEC
READ_HOTKEY = "Ctrl+Shift+R"      # read the contract under the frame
FRAME_KEY = "#010203"             # the see-through inside of the reading frame (Windows)
END_COLOURS = {"completed": "#3ddc97", "abandoned": "#7d8a99", "failed": "#ff6b6b"}


# ---------------------------------------------------------------------- keyboard shortcut (works while the game has focus)
class GlobalHotkey(threading.Thread):
    """A system-wide keyboard shortcut (Windows RegisterHotKey). It only notices the key combination; it never
    sends anything to the game."""
    MODS = {"ctrl": 0x2, "control": 0x2, "shift": 0x4, "alt": 0x1, "win": 0x8}

    def __init__(self, combo, callback):
        super().__init__(daemon=True)
        self.combo, self.callback = combo, callback
        self.thread_id = None
        self.ok = threading.Event()
        self.failed = threading.Event()

    @classmethod
    def parse(cls, combo):
        """'Ctrl+Shift+L' -> (modifiers, virtual key), or None."""
        parts = [p.strip().lower() for p in (combo or "").split("+") if p.strip()]
        if not parts:
            return None
        mods = 0
        for p in parts[:-1]:
            if p not in cls.MODS:
                return None
            mods |= cls.MODS[p]
        key = parts[-1]
        if len(key) == 1 and key.isascii() and key.isalnum():
            vk = ord(key.upper())
        elif re.fullmatch(r"f([1-9]|1\d|2[0-4])", key):
            vk = 0x70 + int(key[1:]) - 1
        else:
            return None
        return mods, vk

    def run(self):
        parsed = self.parse(self.combo)
        if sys.platform != "win32" or not parsed:
            self.failed.set()
            return
        user32 = ctypes.windll.user32
        self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, parsed[0] | 0x4000, parsed[1]):   # 0x4000: no auto-repeat
            self.failed.set()
            return
        self.ok.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:   # WM_HOTKEY
                self.callback()
        user32.UnregisterHotKey(None, 1)

    def stop(self):
        if self.thread_id and sys.platform == "win32":
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)   # WM_QUIT


class LogisticsWindow:
    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.cfg = app.cfg.setdefault("logistics", {})
        self.core = Logistics(os.path.join(APP_DIR, "logistics.json"))
        self.scale = float(self.cfg.get("ui_scale", app.scale))
        self.collapsed = set(self.cfg.get("collapsed", ["log", "controls"]))
        self.win = None
        self.hotkey = None
        self.read_hotkey = None
        self.read_frame = None
        self.read_job = None
        self.glyphs = glyph_reader.GlyphReader(os.path.join(APP_DIR, "glyphs.json")) if glyph_reader.available() else None
        self.form_glyphs = None          # the reward's cut-out digits from the last screen reading
        self.last_ship = self.last_place = None
        self.game_contracts = []
        self.titles, self.commodities, self.flown = [], [], []
        self.here, self.game_on = {}, False
        self.body = None
        self._signature = {}
        self._pending_scale = None
        self.start_hotkey()
        if self.cfg.get("screen_read"):
            self.start_read_hotkey()
        if self.cfg.get("visible"):
            self.show()
        self.root.after(1500, self._tick)

    # ------------------------------------------------------------------ helpers
    def fs(self, size):
        return max(6, round(size * self.scale))

    def px(self, n):
        return round(n * self.scale * self.app.dpi)

    def _save_cfg(self):
        save_config(self.app.cfg)

    def label(self, parent, text="", **kw):
        kw.setdefault("bg", parent["bg"])
        kw.setdefault("fg", TEXT)
        kw.setdefault("font", ("Segoe UI", self.fs(9)))
        return tk.Label(parent, text=text, **kw)

    def _style(self):
        s = ttk.Style()
        f = ("Segoe UI", self.fs(9))
        s.configure("L.TButton", background=PANEL, foreground=GOLD, bordercolor=BORDER, font=("Segoe UI", self.fs(8), "bold"),
                    padding=(self.px(6), self.px(2)))
        s.map("L.TButton", background=[("active", BORDER)])
        s.configure("L.TCheckbutton", background=BG, foreground=MUTED, font=("Segoe UI", self.fs(8)))
        s.configure("L.TCombobox", fieldbackground=PANEL, background=PANEL, foreground=TEXT, arrowcolor=MUTED,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
        s.map("L.TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)])
        s.configure("L.Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, bordercolor=BORDER,
                    borderwidth=0, rowheight=self.px(20), font=("Segoe UI", self.fs(8)))
        s.configure("L.Treeview.Heading", background=BG, foreground=MUTED, relief="flat", font=("Segoe UI", self.fs(8)))
        s.configure("L.Vertical.TScrollbar", background=PANEL, troughcolor=BG, bordercolor=BG, arrowcolor=MUTED)
        self._entry_font = f

    def entry(self, parent, var, width=8, **kw):
        return tk.Entry(parent, textvariable=var, width=width, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                        relief="flat", highlightthickness=1, highlightbackground=BORDER, highlightcolor=GOLD,
                        font=("Segoe UI", self.fs(9)), **kw)

    def combo(self, parent, var, values, width=20, readonly=False):
        c = ttk.Combobox(parent, textvariable=var, values=values, width=width, style="L.TCombobox",
                         state="readonly" if readonly else "normal", font=("Segoe UI", self.fs(9)))
        return c

    def button(self, parent, text, command):
        return ttk.Button(parent, text=text, command=command, style="L.TButton")

    # ------------------------------------------------------------------ show / hide
    def show(self):
        if self.win is None or not self.win.winfo_exists():
            self._create()
        else:
            self.win.deiconify()
            self.win.lift()
        self.cfg["visible"] = True
        self._save_cfg()

    def hide(self):
        if self.win is not None and self.win.winfo_exists():
            self._save_geometry()
            self.win.withdraw()
        self.cfg["visible"] = False
        self._save_cfg()

    def toggle(self):
        if self.win is not None and self.win.winfo_exists() and self.win.state() != "withdrawn":
            self.hide()
        else:
            self.show()

    def _create(self):
        self.win = tk.Toplevel(self.root)
        self.win.configure(bg=BG)
        self.win.title(t("lg_title_window"))
        self.win.geometry(self.cfg.get("geometry") or f"{self.px(BASE_WIDTH)}x{self.px(BASE_HEIGHT)}")
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.win.attributes("-topmost", bool(self.cfg.get("always_on_top", True)))
        self.win.attributes("-alpha", self.opacity)
        self.win.bind("<Enter>", lambda _e: self._bind_wheel(True))
        self.win.bind("<Leave>", lambda _e: self._bind_wheel(False))
        self._sync()
        self._style()
        self._build()
        if self.cfg.get("hide_titlebar"):
            self.win.after(50, self._apply_titlebar)

    def _save_geometry(self):
        if self.win is not None and self.win.winfo_exists() and self.win.state() != "withdrawn":
            self.win.update_idletasks()
            if not self.cfg.get("folded"):
                self.cfg["geometry"] = self.win.geometry()
            else:
                x, y = self.win.winfo_x(), self.win.winfo_y()
                g = self.cfg.get("geometry") or f"{self.px(BASE_WIDTH)}x{self.px(BASE_HEIGHT)}"
                self.cfg["geometry"] = re.sub(r"[+-]\d+[+-]\d+$", "", g) + f"+{x}+{y}"
            self._save_cfg()

    def close(self):
        self._save_geometry()
        if self.hotkey:
            self.hotkey.stop()
        if self.read_hotkey:
            self.read_hotkey.stop()
        self.close_read_frame()
        self.core.save()

    def rebuild(self):
        if self.win is None or not self.win.winfo_exists():
            return
        for child in self.win.winfo_children():
            child.destroy()
        self._signature = {}
        self._style()
        self._build()

    # ------------------------------------------------------------------ reading a contract from the screen
    def set_screen_read(self, on, ask=True):
        """Opt-in: reading contracts from a picture of the screen is the player's own choice, like Game.log."""
        if on and ask and not self.cfg.get("screen_read"):
            parent = self.win if self.win is not None and self.win.winfo_exists() else self.root
            if not messagebox.askyesno(t("lg_read_optin_title"), t("lg_read_optin"), parent=parent):
                if getattr(self, "screen_read_var", None) is not None:
                    self.screen_read_var.set(False)
                return False
        self.cfg["screen_read"] = bool(on)
        self._save_cfg()
        if getattr(self, "screen_read_var", None) is not None:
            self.screen_read_var.set(bool(on))
        if on:
            self.start_read_hotkey()
        else:
            if self.read_hotkey:
                self.read_hotkey.stop()
                self.read_hotkey = None
            self.close_read_frame()
        return bool(on)

    def start_read_hotkey(self):
        if self.read_hotkey:
            self.read_hotkey.stop()
            self.read_hotkey = None
        combo = self.cfg.get("read_hotkey", READ_HOTKEY)
        if combo:
            self.read_hotkey = GlobalHotkey(combo, lambda: self.app.messages.put(("logistics_read", None)))
            self.read_hotkey.start()

    def read_key_pressed(self):
        """The reading key: the first press shows the frame, the next ones read what is under it."""
        if not self.cfg.get("screen_read"):
            return
        if self.read_frame is None:
            self.open_read_frame()
        else:
            self.read_now()

    def open_read_frame(self):
        if not self.cfg.get("screen_read") and not self.set_screen_read(True):
            return
        if self.read_frame is not None:
            self.read_frame.lift()
            return
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=GOLD)
        try:
            w.attributes("-transparentcolor", FRAME_KEY)   # Windows: the inside shows the game, clicks go through
        except tk.TclError:
            w.attributes("-alpha", 0.45)
        w.geometry(self.cfg.get("read_frame") or "900x560+480+180")
        bar = tk.Frame(w, bg=PANEL, highlightthickness=0)
        bar.pack(fill="x")
        self.read_label = tk.Label(bar, text=t("lg_read_frame", combo=self.cfg.get("read_hotkey", READ_HOTKEY)),
                                   bg=PANEL, fg=GOLD, font=("Segoe UI", 9), anchor="w", cursor="fleur")
        self.read_label.pack(side="left", fill="x", expand=True, padx=6, pady=3)
        close = tk.Label(bar, text="✕", bg=PANEL, fg=MUTED, font=("Segoe UI", 10), cursor="hand2")
        close.pack(side="right", padx=6)
        close.bind("<Button-1>", lambda _e: self.close_read_frame())
        read = tk.Label(bar, text=t("lg_read_button"), bg=GOLD, fg=BG, font=("Segoe UI", 9, "bold"), cursor="hand2",
                        padx=10)
        read.pack(side="right", padx=4, pady=2)
        read.bind("<Button-1>", lambda _e: self.read_now())
        hole = tk.Frame(w, bg=FRAME_KEY, highlightthickness=0)
        hole.pack(fill="both", expand=True, padx=3, pady=(0, 3))
        grip = tk.Label(w, text="◢", bg=GOLD, fg=BG, font=("Segoe UI", 9), cursor="bottom_right_corner")
        grip.place(relx=1.0, rely=1.0, anchor="se")
        drag = {}

        def start(e):
            drag.update(x=e.x_root, y=e.y_root, gx=w.winfo_x(), gy=w.winfo_y(), w=w.winfo_width(), h=w.winfo_height())

        def move(e):
            w.geometry(f"+{drag['gx'] + e.x_root - drag['x']}+{drag['gy'] + e.y_root - drag['y']}")

        def size(e):
            nw = max(240, drag["w"] + e.x_root - drag["x"])
            nh = max(120, drag["h"] + e.y_root - drag["y"])
            w.geometry(f"{nw}x{nh}")

        for widget in (bar, self.read_label):
            widget.bind("<Button-1>", start)
            widget.bind("<B1-Motion>", move)
        grip.bind("<Button-1>", start)
        grip.bind("<B1-Motion>", size)
        w.bind("<ButtonRelease-1>", lambda _e: self._save_read_frame())
        self.read_frame, self.read_hole = w, hole

    def _save_read_frame(self):
        if self.read_frame is not None and self.read_frame.winfo_exists():
            self.cfg["read_frame"] = self.read_frame.geometry()
            self._save_cfg()

    def close_read_frame(self):
        if self.read_frame is not None:
            self._save_read_frame()
            try:
                self.read_frame.destroy()
            except tk.TclError:
                pass
        self.read_frame = None

    def read_now(self):
        """Picture the area inside the frame, recognise the text and fill the form. Runs in the background."""
        if self.read_frame is None or self.read_job is not None:
            return
        self.read_frame.update_idletasks()
        h = self.read_hole
        region = (h.winfo_rootx(), h.winfo_rooty(), h.winfo_width(), h.winfo_height())
        lists = {"places": sorted(self.core.places),
                 "bodies": sorted(self.core.bodies), "commodities": list(self.commodities), "titles": list(self.titles)}
        self.read_label.configure(text=t("lg_read_busy"), fg=TEXT)
        result = {}

        def work():
            try:
                shot = os.path.join(APP_DIR, "contract_read.png")
                lines, words, _scale = contract_reader.recognise(region=region, save=shot, with_words=True)
                with open(os.path.join(APP_DIR, "contract_read.txt"), "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
                result["contract"] = contract_reader.parse(lines, **lists)
                if self.glyphs is not None:
                    try:
                        with glyph_reader.Image.open(shot) as img:
                            box = glyph_reader.GlyphReader.reward_box(words, img.size)
                            result["glyphs"] = glyph_reader.GlyphReader.cut(img, box) if box else []
                    except (OSError, ValueError):
                        result["glyphs"] = []
            except Exception as e:  # noqa: BLE001 - shown to the player
                result["error"] = str(e)

        self.read_job = threading.Thread(target=work, daemon=True)
        self.read_job.start()
        self._wait_read(result)

    def _wait_read(self, result):
        if self.read_job is not None and self.read_job.is_alive():
            self.root.after(150, lambda: self._wait_read(result))
            return
        self.read_job = None
        if self.read_frame is not None:
            self.read_label.configure(text=t("lg_read_frame", combo=self.cfg.get("read_hotkey", READ_HOTKEY)), fg=GOLD)
        parent = self.win if self.win is not None and self.win.winfo_exists() else self.root
        if "error" in result:
            messagebox.showwarning(t("lg_title"), t("lg_read_failed", error=result["error"]), parent=parent)
            return
        c = result.get("contract") or {}
        if not c.get("drops") and not c.get("pickups"):
            messagebox.showwarning(t("lg_title"), t("lg_read_none"), parent=parent)
            return
        if self.win is None or not self.win.winfo_exists() or not self.win.winfo_viewable():
            self.show()
        self.fill_from_game(c)
        note = t("lg_read_done")
        self.form_glyphs = result.get("glyphs") or None
        own, sure = None, False
        if self.form_glyphs and self.glyphs is not None:
            _text, own, sure = self.glyphs.read(self.form_glyphs, step=REWARD_STEP)
        learned_all = self.glyphs is not None and glyph_reader.DIGITS <= set(self.glyphs.known())
        guess = own if (own is not None and (learned_all or not c.get("reward"))) else c.get("reward")
        if guess:
            self.price_var.set(fmt_number(guess))
        if not sure:
            note += " " + t("lg_read_check_reward")
        if c.get("unsure"):
            note += " " + t("lg_read_unknown", names=", ".join(c["unsure"]))
        self.form_note.configure(text=note)

    # ------------------------------------------------------------------ learning the reward digits
    def _learn_reward(self, contract, glyphs):
        """The player added or corrected a contract whose reward was read from the screen: the reward in the form is
        taken as the truth for those digits. What an earlier value taught is taken back first."""
        if self.glyphs is None or not contract or not glyphs:
            return
        tag = str(contract["id"])
        self.glyphs.forget(tag)
        price = contract.get("price") or 0
        if price and price % REWARD_STEP == 0:
            self.glyphs.learn(glyphs, price, tag=tag)
        contract["rewardGlyphs"] = glyphs
        self.core.save()
        try:
            self.glyphs.save()
        except OSError:
            pass

    def _learn_from_payouts(self):
        """A contract the game paid: if the payout differs from the reward the player kept, but is exactly what the
        digits read as, the kept reward was wrong; learn the payout instead. Then the digits are let go."""
        if self.glyphs is None:
            return
        changed = False
        for c in self.core.state["contracts"]:
            glyphs = c.get("rewardGlyphs")
            if not glyphs or self.core.is_open(c):
                continue
            paid = c.get("awarded")
            if paid and paid != c.get("price"):
                tag = str(c["id"])
                saved = self.glyphs.forget(tag)
                _text, value, _sure = self.glyphs.read(glyphs)
                if value == paid:
                    self.glyphs.learn(glyphs, paid, tag=tag)
                elif saved:
                    self.glyphs.learn(glyphs, c["price"], tag=tag)     # nothing new: keep what it had
            del c["rewardGlyphs"]
            changed = True
        if changed:
            self.core.save()
            try:
                self.glyphs.save()
            except OSError:
                pass

    # ------------------------------------------------------------------ keyboard shortcut
    def start_hotkey(self):
        if self.hotkey:
            self.hotkey.stop()
            self.hotkey = None
        combo = self.cfg.get("hotkey", DEFAULT_HOTKEY)
        if not combo:
            return True
        self.hotkey = GlobalHotkey(combo, lambda: self.app.messages.put(("logistics_toggle", None)))
        self.hotkey.start()
        self.hotkey.failed.wait(0.3)
        return not self.hotkey.failed.is_set()

    # ------------------------------------------------------------------ window frame
    def _drag_start(self, e):
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _drag_move(self, e):
        dx, dy = getattr(self, "_drag", (0, 0))
        self.win.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def _menu(self, e):
        m = tk.Menu(self.win, tearoff=0, bg=PANEL, fg=TEXT, activebackground=BORDER, activeforeground=GOLD)
        on_top = tk.BooleanVar(value=bool(self.cfg.get("always_on_top", True)))
        no_bar = tk.BooleanVar(value=bool(self.cfg.get("hide_titlebar")))
        m.add_checkbutton(label=t("chk_on_top"), variable=on_top, command=lambda: self._set_on_top(on_top.get()))
        m.add_checkbutton(label=t("chk_hide_titlebar"), variable=no_bar, command=lambda: self._set_titlebar(no_bar.get()))
        m.add_separator()
        m.add_command(label=t("lg_hide_window"), command=self.hide)
        m.tk_popup(e.x_root, e.y_root)

    def _set_on_top(self, on):
        self.cfg["always_on_top"] = bool(on)
        self._save_cfg()
        self.win.attributes("-topmost", bool(on))

    def _set_titlebar(self, hide):
        self.cfg["hide_titlebar"] = bool(hide)
        self._save_cfg()
        self._apply_titlebar()
        self.rebuild()

    def _apply_titlebar(self):
        self.win.update_idletasks()
        x, y = self.win.winfo_x(), self.win.winfo_y()
        hide = bool(self.cfg.get("hide_titlebar"))
        self.win.withdraw()
        self.win.overrideredirect(hide)
        if hide and sys.platform == "win32":
            try:   # keep the window in the taskbar without its frame
                hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id())
                style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
                ctypes.windll.user32.SetWindowLongW(hwnd, -20, (style & ~0x80) | 0x40000)
            except Exception:  # noqa: BLE001
                pass
        self.win.deiconify()
        self.win.geometry(f"+{x}+{y}")
        self.win.attributes("-topmost", bool(self.cfg.get("always_on_top", True)))
        self.win.attributes("-alpha", self.opacity)

    # ------------------------------------------------------------------ opacity
    @property
    def opacity(self):
        try:
            v = float(self.cfg.get("opacity", 1.0))
        except (TypeError, ValueError):
            v = 1.0
        return min(1.0, max(OPACITY_MIN, v))

    def set_opacity(self, value):
        """How solid the window is (0.2-1): the game shows through. Ctrl+Shift+wheel over it changes it too."""
        self.cfg["opacity"] = min(1.0, max(OPACITY_MIN, round(value, 2)))
        self._save_cfg()
        if self.win is not None:
            self.win.attributes("-alpha", self.opacity)
        if getattr(self, "opacity_var", None) is not None:
            self.opacity_var.set(f"{round(self.opacity * 100)} %")

    def _change_opacity(self, _e=None):
        text = self.opacity_var.get().replace("%", "").replace(",", ".").strip()
        try:
            v = float(text)
        except ValueError:
            v = self.opacity * 100
        self.set_opacity(v / 100 if v > 1 else v)

    # ------------------------------------------------------------------ size
    def zoom(self, steps):
        base = self._pending_scale if self._pending_scale is not None else self.scale
        self._pending_scale = min(SCALE_MAX, max(SCALE_MIN, round((base + steps * SCALE_STEP) * 100) / 100))
        if getattr(self, "_zoom_job", None):
            self.win.after_cancel(self._zoom_job)
        self._zoom_job = self.win.after(250, self._apply_pending_zoom)

    def _apply_pending_zoom(self):
        self._zoom_job = None
        new, self._pending_scale = self._pending_scale, None
        if new is not None:
            self.apply_scale(new)

    def apply_scale(self, new):
        new = min(SCALE_MAX, max(SCALE_MIN, round(new, 2)))
        if abs(new - self.scale) < 0.001:
            return
        self.win.update_idletasks()
        w, h, x, y = self.win.winfo_width(), self.win.winfo_height(), self.win.winfo_x(), self.win.winfo_y()
        factor = new / self.scale
        self.scale = new
        self.cfg["ui_scale"] = new
        if not self.cfg.get("folded"):
            self.win.geometry(f"{round(w * factor)}x{round(h * factor)}+{x}+{y}")
        self._save_geometry()
        self.rebuild()

    def _change_scale(self, _=None):
        m = re.search(r"\d+(?:[.,]\d+)?", self.scale_var.get())
        if m:
            self.apply_scale(float(m.group().replace(",", ".")) / 100)
        self.scale_var.set(f"{round(self.scale * 100)} %")

    # ------------------------------------------------------------------ layout
    def _build(self):
        top = tk.Frame(self.win, bg=BG)
        top.pack(fill="x", padx=self.px(12), pady=(self.px(10), self.px(4)))
        title = self.label(top, t("lg_title").upper(), fg=GOLD, font=("Segoe UI", self.fs(11), "bold"))
        title.pack(side="left")
        for w in (top, title):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<Button-3>", self._menu)
        close = self.label(top, "✕", fg=MUTED, font=("Segoe UI", self.fs(11)), cursor="hand2")
        close.pack(side="right", padx=(self.px(8), 0))
        close.bind("<Button-1>", lambda _e: self.hide())
        folded = bool(self.cfg.get("folded"))
        fold = self.label(top, "▾" if folded else "▴", fg=MUTED, font=("Segoe UI", self.fs(11)), cursor="hand2")
        fold.pack(side="right", padx=(self.px(8), 0))
        fold.bind("<Button-1>", lambda _e: self.set_folded(not folded))
        self.scale_var = tk.StringVar(value=f"{round(self.scale * 100)} %")
        sizes = ttk.Combobox(top, textvariable=self.scale_var, width=6, style="L.TCombobox", font=("Segoe UI", self.fs(8)),
                             values=["60 %", "75 %", "80 %", "90 %", "100 %", "125 %", "150 %"])
        sizes.pack(side="right")
        sizes.bind("<<ComboboxSelected>>", self._change_scale)
        sizes.bind("<Return>", self._change_scale)

        self.next_label = self.label(self.win, "", fg=TEXT, font=("Segoe UI", self.fs(10), "bold"), justify="left",
                                     anchor="w", wraplength=self.px(410))
        self.next_label.pack(fill="x", padx=self.px(12), pady=(0, self.px(6)))
        for w in (self.next_label,):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<Button-3>", self._menu)
        if folded:
            self.body = None
            self.win.after(10, self._fit_folded)
            self.refresh(force=True)
            return

        # everything else scrolls
        holder = tk.Frame(self.win, bg=BG)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, bg=BG, highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview, style="L.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG)
        item = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(item, width=e.width))

        self.frames = {}
        for key in SECTIONS:
            self.frames[key] = self._section(key)
        self._build_overview(self.frames["overview"])
        self._build_add(self.frames["add"])
        self._build_ship(self.frames["ship"])
        self._build_controls(self.frames["controls"])
        self._build_log(self.frames["log"])
        if self.cfg.get("hide_titlebar"):
            ttk.Sizegrip(self.win).place(relx=1.0, rely=1.0, anchor="se")
        self.refresh(force=True)

    def _section(self, key):
        is_open = key not in self.collapsed
        header = self.label(self.body, f"{'▾' if is_open else '▸'}  {t('lg_sec_' + key).upper()}",
                            fg=GOLD if is_open else MUTED, font=("Segoe UI", self.fs(8), "bold"), cursor="hand2")
        header.pack(anchor="w", padx=self.px(12), pady=(self.px(8), 0))
        header.bind("<Button-1>", lambda _e: self._toggle_section(key))
        frame = tk.Frame(self.body, bg=BG)
        if is_open:
            frame.pack(fill="x", padx=self.px(12), pady=(self.px(2), 0))
        return frame

    def _toggle_section(self, key):
        if key in self.collapsed:
            self.collapsed.discard(key)
        else:
            self.collapsed.add(key)
        self.cfg["collapsed"] = sorted(self.collapsed)
        self._save_cfg()
        y = self.canvas.yview()[0] if self.body else 0
        self.rebuild()
        if self.body:
            self.win.after(20, lambda: self.canvas.yview_moveto(y))

    def set_folded(self, folded):
        self._save_geometry()
        self.cfg["folded"] = bool(folded)
        self._save_cfg()
        if not folded:
            g = self.cfg.get("geometry")
            if g:
                x, y = self.win.winfo_x(), self.win.winfo_y()
                self.win.geometry(re.sub(r"[+-]\d+[+-]\d+$", "", g) + f"+{x}+{y}")
        self.rebuild()

    def _fit_folded(self):
        self.win.update_idletasks()
        w, x, y = self.win.winfo_width(), self.win.winfo_x(), self.win.winfo_y()
        self.win.geometry(f"{w}x{self.win.winfo_reqheight()}+{x}+{y}")

    def _bind_wheel(self, on):
        if on and self.body is not None:
            self.win.bind_all("<MouseWheel>", self._wheel)
        else:
            self.win.unbind_all("<MouseWheel>")

    def _wheel(self, e):
        if self.body is None or e.state & 0x4:   # Ctrl+wheel changes the size instead
            return
        try:
            if e.widget.winfo_toplevel() is not self.win or isinstance(e.widget, ttk.Combobox):
                return
        except (AttributeError, KeyError, tk.TclError):
            return
        self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

    # ------------------------------------------------------------------ sections: overview
    def _build_overview(self, f):
        cards = tk.Frame(f, bg=BG)
        cards.pack(fill="x")
        self.cards = {}
        for i, (key, colour) in enumerate([("earned", GREEN), ("potential", TEXT), ("time", BLUE), ("per_hour", GOLD)]):
            card = tk.Frame(cards, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=self.px(3), pady=self.px(3))
            cards.columnconfigure(i % 2, weight=1)
            self.label(card, t("lg_" + key).upper(), fg=MUTED, font=("Segoe UI", self.fs(7))).pack(anchor="w", padx=self.px(8), pady=(self.px(4), 0))
            value = self.label(card, "0", fg=colour, font=("Segoe UI", self.fs(13), "bold"))
            value.pack(anchor="w", padx=self.px(8), pady=(0, self.px(4)))
            self.cards[key] = value
        self.cargo_text = self.label(f, "", fg=MUTED, font=("Segoe UI", self.fs(8)))
        self.cargo_text.pack(anchor="w", pady=(self.px(4), 0))
        self.cargo_bar = tk.Canvas(f, height=self.px(8), bg=PANEL, highlightthickness=0)
        self.cargo_bar.pack(fill="x")
        self.fuel_text = self.label(f, "", fg=MUTED, font=("Segoe UI", self.fs(8)))
        self.fuel_text.pack(anchor="w", pady=(self.px(4), 0))
        self.fuel_bar = tk.Canvas(f, height=self.px(8), bg=PANEL, highlightthickness=0)
        self.fuel_bar.pack(fill="x")

    @staticmethod
    def _draw_bar(canvas, fraction, colour):
        canvas.update_idletasks()
        w, h = canvas.winfo_width(), canvas.winfo_height()
        canvas.delete("all")
        canvas.create_rectangle(0, 0, max(0, min(1, fraction)) * w, h, fill=colour, width=0)

    # ------------------------------------------------------------------ sections: add contract
    def _build_add(self, f):
        self.form_mission = None
        self.editing = None   # id of the contract being changed, or None when adding
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", pady=(0, self.px(4)))
        self.button(row, t("lg_read_screen"), self.open_read_frame).pack(side="left")
        self.label(row, t("lg_read_hint", combo=self.cfg.get("read_hotkey", READ_HOTKEY)), fg=MUTED,
                   font=("Segoe UI", self.fs(8))).pack(side="left", padx=(self.px(6), 0))
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        self.label(row, t("lg_contract_name"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(anchor="w")
        self.name_var = tk.StringVar()
        self.name_box = self.combo(row, self.name_var, [], width=40)
        self.name_box.pack(fill="x")
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", pady=(self.px(4), 0))
        self.label(row, t("lg_reward"), fg=GREEN, font=("Segoe UI", self.fs(8))).pack(side="left")
        self.price_var = tk.StringVar()
        self.price_entry = self.entry(row, self.price_var, width=14)
        self.price_entry.pack(side="left", padx=(self.px(6), 0))

        self.rows = {"pickup": [], "drop": []}
        self.row_frames = {}
        for kind in ("pickup", "drop"):
            head = tk.Frame(f, bg=BG)
            head.pack(fill="x", pady=(self.px(6), 0))
            self.label(head, t("lg_" + kind + "s").upper(), fg=MUTED, font=("Segoe UI", self.fs(7), "bold")).pack(side="left")
            self.button(head, "+", lambda k=kind: self.add_row(k)).pack(side="right")
            self.row_frames[kind] = tk.Frame(f, bg=BG)
            self.row_frames[kind].pack(fill="x")
            self.add_row(kind)
        # only while changing a contract: how much has been picked up and delivered so far
        self.progress_row = tk.Frame(f, bg=BG)
        self.up_var, self.down_var = tk.StringVar(), tk.StringVar()
        for key, var in (("lg_picked_up", self.up_var), ("lg_delivered", self.down_var)):
            self.label(self.progress_row, t(key), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(side="left")
            self.entry(self.progress_row, var, width=7).pack(side="left", padx=(self.px(4), self.px(10)))
        self.form_note = self.label(f, "", fg=GOLD, font=("Segoe UI", self.fs(8)), wraplength=self.px(400), justify="left")
        self.form_note.pack(anchor="w")
        buttons = tk.Frame(f, bg=BG)
        buttons.pack(fill="x", pady=(self.px(4), self.px(2)))
        self.submit_button = self.button(buttons, t("lg_add_contract"), self.submit)
        self.submit_button.pack(side="left")
        self.clear_button = self.button(buttons, t("lg_clear"), self.clear_form)
        self.clear_button.pack(side="left", padx=self.px(6))

    def add_row(self, kind, place="", commodity="", scu=""):
        frame = tk.Frame(self.row_frames[kind], bg=BG)
        frame.pack(fill="x", pady=(self.px(2), 0))
        vars_ = {"place": tk.StringVar(value=place), "commodity": tk.StringVar(value=commodity),
                 "scu": tk.StringVar(value=(fmt_scu(scu) if isinstance(scu, (int, float)) else str(scu)) if scu else "")}
        p = self.combo(frame, vars_["place"], self.core and sorted(self.core.places), width=22)
        p.pack(side="left", fill="x", expand=True)
        c = self.combo(frame, vars_["commodity"], self.commodities, width=12)
        c.pack(side="left", padx=(self.px(3), 0))
        e = self.entry(frame, vars_["scu"], width=6)
        e.pack(side="left", padx=(self.px(3), 0))
        x = self.label(frame, "✕", fg=MUTED, cursor="hand2")
        x.pack(side="left", padx=(self.px(3), 0))
        row = {"frame": frame, "vars": vars_, "place_box": p, "comm_box": c, "scu_entry": e, "typed": False}
        x.bind("<Button-1>", lambda _e: self._remove_row(kind, row))
        self.rows[kind].append(row)
        return row

    def _remove_row(self, kind, row):
        row["frame"].destroy()
        self.rows[kind].remove(row)

    def _mark(self, entry, warn):
        entry.configure(highlightbackground=GOLD if warn else BORDER)

    def clear_form(self):
        for kind in ("pickup", "drop"):
            for row in list(self.rows[kind]):
                self._remove_row(kind, row)
            self.add_row(kind)
        self.name_var.set("")
        self.price_var.set("")
        self.form_mission = None
        self.form_glyphs = None
        self.form_note.configure(text="")
        self._set_editing(None)

    def _set_editing(self, contract_id):
        self.editing = contract_id
        if contract_id is None:
            self.progress_row.pack_forget()
            self.submit_button.configure(text=t("lg_add_contract"))
            self.clear_button.configure(text=t("lg_clear"))
        else:
            self.progress_row.pack(anchor="w", pady=(self.px(4), 0), before=self.form_note)
            self.submit_button.configure(text=t("lg_save_changes"))
            self.clear_button.configure(text=t("lg_cancel"))

    def edit_contract(self, c):
        """Puts a contract in the form so its details can be corrected."""
        if "add" in self.collapsed:
            self._toggle_section("add")
        self.clear_form()
        for kind in ("pickup", "drop"):
            for row in list(self.rows[kind]):
                self._remove_row(kind, row)
        self.name_var.set(c["name"])
        self.price_var.set(str(c["price"]))
        for p in c["pickups"]:
            self.add_row("pickup", p["location"], p["commodity"], p["amount"])
        for d in c["drops"]:
            self.add_row("drop", d["location"], d["commodity"], d["amount"])
        self.up_var.set(fmt_scu(c["pickedUp"]))
        self.down_var.set(fmt_scu(c["droppedOff"]))
        self._set_editing(c["id"])
        self.form_note.configure(text=t("lg_editing", name=c["name"]))
        self.win.after(50, lambda: self._scroll_to(self.frames["add"]))

    def submit(self):
        lines = {}
        for kind in ("pickup", "drop"):
            lines[kind] = []
            for row in self.rows[kind]:
                v = [row["vars"][k].get().strip() for k in ("place", "commodity", "scu")]
                if not any(v):
                    continue
                amount = parse_scu(v[2])
                if not all(v) or not amount:
                    messagebox.showwarning(t("lg_title"), t("lg_line_incomplete"), parent=self.win)
                    return
                lines[kind].append({"location": v[0], "commodity": v[1], "amount": amount})
        if not lines["pickup"] or not lines["drop"]:
            messagebox.showwarning(t("lg_title"), t("lg_need_lines"), parent=self.win)
            return
        tp, td = sum(x["amount"] for x in lines["pickup"]), sum(x["amount"] for x in lines["drop"])
        if tp != td and not messagebox.askyesno(t("lg_title"), t("lg_totals_differ", pickup=tp, drop=td), parent=self.win):
            return
        if self.editing is not None:
            try:
                up = parse_scu(self.up_var.get()) or 0
                down = parse_scu(self.down_var.get()) or 0
            except ValueError:
                return
            price = re.sub(r"[^\d]", "", self.price_var.get())
            for x in lines["pickup"] + lines["drop"]:
                self._remember_place(x["location"])
            before = next((x for x in self.core.state["contracts"] if x["id"] == self.editing), None)
            old_price = before["price"] if before else None
            changed = self.core.update_contract(self.editing, self.name_var.get().strip(), int(price or 0),
                                                lines["pickup"], lines["drop"], up, down)
            if changed and changed.get("rewardGlyphs") and changed["price"] != old_price:
                self._learn_reward(changed, changed["rewardGlyphs"])
            self.clear_form()
            self.refresh(force=True)
            return
        if len(self.core.active_contracts()) >= MAX_ACTIVE_CONTRACTS and not messagebox.askyesno(
                t("lg_title"), t("lg_too_many", n=len(self.core.active_contracts()), max=MAX_ACTIVE_CONTRACTS), parent=self.win):
            return
        price = re.sub(r"[^\d]", "", self.price_var.get())
        for x in lines["pickup"] + lines["drop"]:
            self._remember_place(x["location"])
        added = self.core.add_contract(self.name_var.get().strip(), int(price or 0), lines["pickup"], lines["drop"],
                                       self.form_mission)
        self._learn_reward(added, self.form_glyphs)
        self.clear_form()
        self.refresh(force=True)

    def _remember_place(self, name):
        if name and name not in self.core.places:
            self.core.places[name] = {"system": None, "planet": None}

    # ------------------------------------------------------------------ sections: ship
    def _build_ship(self, f):
        self.label(f, t("lg_location"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(anchor="w")
        self.loc_var = tk.StringVar(value=self.core.state["currentLocation"])
        self.loc_box = self.combo(f, self.loc_var, sorted(self.core.places), width=40)
        self.loc_box.pack(fill="x")
        self.loc_box.bind("<<ComboboxSelected>>", self._set_location)
        self.loc_box.bind("<Return>", self._set_location)
        self.label(f, t("lg_ship"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(anchor="w", pady=(self.px(4), 0))
        self.ship_var = tk.StringVar(value=self.core.state["shipName"])
        self.ship_box = self.combo(f, self.ship_var, [], width=40, readonly=True)
        self.ship_box.pack(fill="x")
        self.ship_box.bind("<<ComboboxSelected>>", lambda _e: self._set_ship(self._ship_from_label(self.ship_var.get())))
        grid = tk.Frame(f, bg=BG)
        grid.pack(fill="x", pady=(self.px(4), 0))
        self.scu_var = tk.StringVar()
        self.fuel_tank_var = tk.StringVar(value=f"{self.core.state['shipMaxFuelSCU']:.2f}")
        self.fuel_now_var = tk.StringVar(value=f"{self.core.state['currentFuelSCU']:.2f}")
        for col, (key, var, cb, colour) in enumerate([("lg_cargo_scu", self.scu_var, self._set_scu, GOLD),
                                                       ("lg_fuel_tank", self.fuel_tank_var, self._set_tank, FUEL),
                                                       ("lg_fuel_now", self.fuel_now_var, self._set_fuel_now, FUEL)]):
            cell = tk.Frame(grid, bg=BG)
            cell.grid(row=0, column=col, sticky="w", padx=(0, self.px(8)))
            self.label(cell, t(key), fg=MUTED, font=("Segoe UI", self.fs(7))).pack(anchor="w")
            e = self.entry(cell, var, width=8)
            e.pack(anchor="w")
            e.configure(fg=colour)
            e.bind("<Return>", lambda _e, c=cb: c())
            e.bind("<FocusOut>", lambda _e, c=cb: c())
            if key == "lg_cargo_scu":
                self.scu_entry = e
        self.drive_label = self.label(f, t("lg_drive"), fg=MUTED, font=("Segoe UI", self.fs(8)))
        self.drive_label.pack(anchor="w", pady=(self.px(4), 0))
        self.drive_var = tk.StringVar()
        self.drive_box = self.combo(f, self.drive_var, [], width=40, readonly=True)
        self.drive_box.pack(anchor="w")
        self.drive_box.bind("<<ComboboxSelected>>", lambda _e: self._set_drive())
        self.reset_values_row = tk.Frame(f, bg=BG)
        self.reset_values_row.pack(fill="x", pady=(self.px(4), 0))
        self.game_values_label = self.label(self.reset_values_row, "", fg=MUTED, font=("Segoe UI", self.fs(8)))
        self.game_values_label.pack(side="left")
        self.reset_values_button = self.button(self.reset_values_row, "↺ " + t("lg_use_game_values"), self._reset_values)
        self.ship_note = self.label(f, "", fg=MUTED, font=("Segoe UI", self.fs(8)), wraplength=self.px(400), justify="left")
        self.ship_note.pack(anchor="w")

    def _ship_label(self, name):
        scu = self.core.ship_scu(name)
        return f"{name}  ({fmt_number(scu)} SCU)" if scu is not None else f"{name}  (SCU ?)"

    def _ship_from_label(self, label):
        return re.sub(r"\s+\((?:[\d\s.,\u00a0]+ SCU|SCU \?)\)$", "", label)

    def _set_ship(self, name):
        self.core.set_ship(name)
        self.fuel_tank_var.set(f"{self.core.state['shipMaxFuelSCU']:.2f}")
        self.refresh(force=True)

    def _set_scu(self):
        v = re.sub(r"[^\d]", "", self.scu_var.get())
        if v and int(v) > 0 and int(v) != self.core.state["shipCapacity"]:
            self.core.set_ship_scu(int(v))
            self.refresh(force=True)

    def _set_tank(self):
        try:
            v = float(self.fuel_tank_var.get().replace(",", "."))
        except ValueError:
            return
        if v > 0 and abs(v - self.core.state["shipMaxFuelSCU"]) > 1e-6:
            self.core.set_fuel_tank(v)
            self.refresh(force=True)

    def _set_fuel_now(self):
        try:
            v = float(self.fuel_now_var.get().replace(",", "."))
        except ValueError:
            return
        if v >= 0 and abs(v - self.core.state["currentFuelSCU"]) > 1e-6:
            self.core.state["currentFuelSCU"] = v
            self.core.save()
            self.refresh(force=True)

    def _reset_values(self):
        self.core.reset_ship_values()
        s = self.core.state
        self.scu_var.set(str(s["shipCapacity"]))
        self.fuel_tank_var.set(f"{s['shipMaxFuelSCU']:.2f}")
        self.fuel_now_var.set(f"{s['currentFuelSCU']:.2f}")
        self.refresh(force=True)

    def _set_drive(self):
        i = self.drive_box.current()
        if i >= 0:
            self.core.set_drive(self.core.drives_for(self.core.state["shipName"])[i])
        self.refresh(force=True)

    def _drive_text(self, name):
        """'Kama (Industrial C), standard'; with the size when the ship's drive size isn't known."""
        size, kind, grade = DRIVES[name][:3]
        text = f"{name} ({' '.join(x for x in (kind, grade) if x)})"
        ship = self.core.state["shipName"]
        if self.core.drive_size(ship) is None:
            return f"S{size} {text}"
        return f"{text}, {t('lg_drive_standard')}" if name == ship_data(base_ship(ship))[3] else text

    def _set_location(self, _=None):
        name = self.loc_var.get().strip()
        if name and name != self.core.state["currentLocation"]:
            self._remember_place(name)
            self.core.state["currentLocation"] = name
            self.core.state["manualRoute"] = None
            self.core.save()
            self.refresh(force=True)

    # ------------------------------------------------------------------ sections: controls
    def _build_controls(self, f):
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        self.button(row, t("lg_backup"), self.backup).pack(side="left")
        self.button(row, t("lg_restore"), self.restore).pack(side="left", padx=self.px(4))
        self.button(row, t("lg_export"), self.export).pack(side="left")
        self.button(row, t("lg_reset"), self.reset).pack(side="left", padx=self.px(4))
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", pady=(self.px(4), 0))
        self.on_top_var = tk.BooleanVar(value=bool(self.cfg.get("always_on_top", True)))
        ttk.Checkbutton(row, text=t("chk_on_top"), variable=self.on_top_var, style="L.TCheckbutton",
                        command=lambda: self._set_on_top(self.on_top_var.get())).pack(side="left")
        self.screen_read_var = tk.BooleanVar(value=bool(self.cfg.get("screen_read")))
        self.no_bar_var = tk.BooleanVar(value=bool(self.cfg.get("hide_titlebar")))
        ttk.Checkbutton(row, text=t("chk_hide_titlebar"), variable=self.no_bar_var, style="L.TCheckbutton",
                        command=lambda: self._set_titlebar(self.no_bar_var.get())).pack(side="left", padx=(self.px(8), 0))
        self.opacity_var = tk.StringVar(value=f"{round(self.opacity * 100)} %")
        alpha = ttk.Combobox(row, textvariable=self.opacity_var, width=6, style="L.TCombobox", font=("Segoe UI", self.fs(8)),
                             values=["100 %", "90 %", "80 %", "70 %", "60 %", "50 %", "40 %", "30 %"])
        alpha.pack(side="right")
        self.label(row, t("lbl_opacity"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(side="right", padx=(0, self.px(4)))
        for ev in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
            alpha.bind(ev, self._change_opacity)
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", pady=(self.px(4), 0))
        ttk.Checkbutton(row, text=t("chk_screen_read"), variable=self.screen_read_var, style="L.TCheckbutton",
                        command=lambda: self.set_screen_read(self.screen_read_var.get())).pack(side="left")
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", pady=(self.px(4), self.px(2)))
        self.label(row, t("lg_hotkey"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(side="left")
        self.hotkey_var = tk.StringVar(value=self.cfg.get("hotkey", DEFAULT_HOTKEY))
        e = self.entry(row, self.hotkey_var, width=14)
        e.pack(side="left", padx=(self.px(6), 0))
        e.bind("<Return>", lambda _e: self._set_hotkey())
        self.button(row, t("lg_apply"), self._set_hotkey).pack(side="left", padx=(self.px(4), 0))
        self.hotkey_note = self.label(f, "", fg=MUTED, font=("Segoe UI", self.fs(8)), wraplength=self.px(400), justify="left")
        self.hotkey_note.pack(anchor="w")
        self._show_hotkey_state()

    def _show_hotkey_state(self):
        combo = self.cfg.get("hotkey", DEFAULT_HOTKEY)
        if not combo:
            text, colour = t("lg_hotkey_off"), MUTED
        elif self.hotkey and self.hotkey.ok.is_set():
            text, colour = t("lg_hotkey_on", combo=combo), MUTED
        else:
            text, colour = t("lg_hotkey_failed", combo=combo), RED
        self.hotkey_note.configure(text=text, fg=colour)

    def _set_hotkey(self):
        combo = self.hotkey_var.get().strip()
        if combo and not GlobalHotkey.parse(combo):
            messagebox.showwarning(t("lg_title"), t("lg_hotkey_invalid"), parent=self.win)
            return
        self.cfg["hotkey"] = combo
        self._save_cfg()
        self.start_hotkey()
        self._show_hotkey_state()

    def backup(self):
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension=".json", filetypes=[("JSON", "*.json")],
                                            initialfile=f"NIX_Logistics_Backup_{time.strftime('%Y-%m-%d')}.json")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.core.backup_text())

    def restore(self):
        path = filedialog.askopenfilename(parent=self.win, filetypes=[("JSON", "*.json"), ("*", "*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            json.loads(text)
        except (OSError, ValueError):
            messagebox.showerror(t("lg_title"), t("lg_not_backup"), parent=self.win)
            return
        if not messagebox.askyesno(t("lg_title"), t("lg_restore_confirm"), parent=self.win):
            return
        try:
            self.core.restore(text)
        except ValueError:
            messagebox.showerror(t("lg_title"), t("lg_not_backup"), parent=self.win)
            return
        self.rebuild()

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension=".json", filetypes=[("JSON", "*.json")],
                                            initialfile=f"NIX_Logistics_Report_{time.strftime('%Y-%m-%d')}.json")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.core.report())

    def reset(self):
        if messagebox.askyesno(t("lg_title"), t("lg_reset_confirm"), parent=self.win):
            self.core.reset()
            self.rebuild()

    def start_session(self):
        """N.I.X. Economy's session ended or a new one began: the overview starts from zero."""
        self.core.start_session()
        self.refresh()

    # ------------------------------------------------------------------ sections: log
    def _build_log(self, f):
        self.log_table = ttk.Treeview(f, columns=("time", "action", "where", "what"), show="headings", height=6, style="L.Treeview")
        for col, key, width in [("time", "col_time", 60), ("action", "lg_col_action", 70), ("where", "col_where", 120),
                                ("what", "lg_col_what", 160)]:
            self.log_table.heading(col, text=t(key), anchor="w")
            self.log_table.column(col, width=self.px(width), anchor="w", stretch=(col == "what"))
        self.log_table.pack(fill="x")

    # ------------------------------------------------------------------ live data from N.I.X. Economy
    def _tick(self):
        try:
            self._sync()
            if self.win is not None and self.win.winfo_exists() and self.win.state() != "withdrawn":
                self.refresh()
        finally:
            self.root.after(2000, self._tick)

    def _sync(self):
        """Places, ships, titles and commodities learned while playing; follow the ship and location in the game."""
        k = self.app.knowledge.export()
        self.core.places = {p["name"]: {"system": p["system"], "planet": p["planet"]} for p in k["places"]}
        self.core.bodies = k.get("bodies", {})
        s = self.core.state
        used = {s["currentLocation"]} | {x["location"] for c in s["contracts"] for x in c["pickups"] + c["drops"]}
        for name in used:
            self._remember_place(name)
        self.core.ships = {x["name"]: x["scu"] for x in k["ships"]}
        self.core.ship_tanks = {x["name"]: x.get("qt_fuel") for x in k["ships"]}
        self.flown = [x["name"] for x in k["ships"] if x["flown"]]
        self.titles = [x["title"] for x in k["titles"]]
        commodities = set(k["commodities"]) | {"Hydrogen", "Iron", "Waste", "Scrap", "Processed Food", "Medical Supplies",
                                               "Quartz", "Tungsten", "Titanium", "Gold", "Agricultural Supplies", "Stims"}
        self.commodities = sorted(commodities)
        here = k["here"]
        if here.get("ship") and here["ship"] != self.last_ship:
            self.last_ship = here["ship"]
            if s["shipName"] != here["ship"] and not (here["ship"] == "MISC Hull C" and s["shipName"] == HULLC_SAFE):
                self.core.set_ship(here["ship"])
                self._signature.pop("ship", None)
        if self.core.sync_ship_values():
            self._signature.pop("ship", None)
        if here.get("label") and here["label"] != self.last_place:
            self.last_place = here["label"]
            if s["currentLocation"] != here["label"]:
                planned = (s.get("manualRoute") or [{}])[0].get("loc")
                s["currentLocation"] = here["label"]
                if planned and planned != here["label"]:
                    # you went somewhere else than the next stop: plan again from here
                    s["manualRoute"] = None
                    self.core.log("ROUTE", here["label"], t("lg_off_plan", planned=planned))
                self.core.save()
        # quantum fuel from the ship (only while you sit in the pilot seat)
        same_ship = here.get("ship") and (here["ship"] == s["shipName"] or
                                         (here["ship"] == "MISC Hull C" and s["shipName"] == HULLC_SAFE))
        if same_ship and here.get("qt_fuel") is not None:
            fuel = round(here["qt_fuel"] * s["shipMaxFuelSCU"], 2)
            if abs(fuel - s["currentFuelSCU"]) >= 0.01:
                s["currentFuelSCU"] = fuel
                if self.win is not None and self.win.winfo_exists() and self.body is not None:
                    self.fuel_now_var.set(f"{fuel:.2f}")
        for jump in self.app.knowledge.take_jumps():
            if jump.get("ship") and (jump["ship"] == s["shipName"] or (jump["ship"] == "MISC Hull C" and s["shipName"] == HULLC_SAFE)):
                k_ = self.app.knowledge
                src = k_.label(jump["from"]) if jump.get("from") else None
                dst_key = k_._find_place(jump["to"]) if jump.get("to") else None
                self.core.learn_jump(jump, s["shipMaxFuelSCU"], src, k_.label(dst_key) if dst_key else None)
        self.here = here
        watcher = self.app.game_log
        self.game_on = watcher is not None
        self.game_contracts = watcher.contracts() if watcher else []
        if watcher and self.core.sync_cargo(watcher.cargo_progress()):
            self._signature.pop("contracts", None)
        if watcher and self.core.sync_game(watcher.ended_missions(), watcher.session_started()):
            self._signature.pop("contracts", None)
            self._learn_from_payouts()

    def refresh(self, force=False):
        """Redraws the parts that changed. The contract form is never redrawn, so typing is not disturbed."""
        if self.win is None or not self.win.winfo_exists():
            return
        if force:
            self._signature = {}
        route = self.core.route()
        self._render_next(route)
        if self.body is None:
            return
        self._render_overview()
        self._render_route(route)
        self._render_game()
        self._render_contracts()
        self._render_ship()
        self._render_log()
        self._update_lists()

    def _changed(self, key, value):
        sig = json.dumps(value, sort_keys=True, default=str)
        if self._signature.get(key) == sig:
            return False
        self._signature[key] = sig
        return True

    def _render_next(self, route):
        if not route:
            text = t("lg_no_route")
        else:
            step = route[0]
            acts = ", ".join(f"{t('lg_load') if a['type'] == 'LOAD' else t('lg_unload')} {fmt_scu(a['amt'])} {a['comm']}"
                             for a in step["actions"])
            text = f"▸ {step['loc']}: {acts}"
        self.next_label.configure(text=text)

    def _render_overview(self):
        if "overview" in self.collapsed:
            return
        st, s = self.core.stats(), self.core.state
        secs = int(st["seconds"])
        self.cards["earned"].configure(text=fmt_number(st["earned"]))
        self.cards["potential"].configure(text=fmt_number(st["potential"]))
        self.cards["time"].configure(text=f"{secs // 3600:02d}:{secs % 3600 // 60:02d}")
        self.cards["per_hour"].configure(text=fmt_number(st["per_hour"]))
        cap = s["shipCapacity"] or 1
        self.cargo_text.configure(text=t("lg_cargo_load", load=fmt_scu(s["currentLoad"]), cap=fmt_number(s["shipCapacity"]),
                                         n=len(self.core.active_contracts()), max=MAX_ACTIVE_CONTRACTS))
        self._draw_bar(self.cargo_bar, s["currentLoad"] / cap, GREEN)
        self.fuel_text.configure(text=t("lg_fuel", now=f"{s['currentFuelSCU']:.2f}", max=f"{s['shipMaxFuelSCU']:.2f}"))
        self._draw_bar(self.fuel_bar, s["currentFuelSCU"] / (s["shipMaxFuelSCU"] or 1), FUEL)

    def _render_route(self, route):
        f = self.frames["route"]
        if "route" in self.collapsed or not self._changed("route", route):
            return
        for child in f.winfo_children():
            child.destroy()
        if not route:
            self.label(f, t("lg_no_route"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(anchor="w")
            return
        bar = tk.Frame(f, bg=BG)
        bar.pack(fill="x", pady=(0, self.px(4)))
        self.label(bar, t("lg_route_hint"), fg=MUTED, font=("Segoe UI", self.fs(7))).pack(side="left")
        self.button(bar, "↻ " + t("lg_reset_route"), self._reset_route).pack(side="right")
        names = {c["id"]: c["name"] for c in self.core.state["contracts"]}
        for i, step in enumerate(route):
            card = tk.Frame(f, bg=PANEL, highlightbackground=RED if not step["valid"] else (GOLD if i == 0 else BORDER),
                            highlightthickness=1)
            card.pack(fill="x", pady=(0, self.px(4)))
            head = tk.Frame(card, bg=PANEL)
            head.pack(fill="x", padx=self.px(8), pady=(self.px(4), 0))
            self.label(head, f"{i + 1}  {step['loc']}", fg=GOLD if i == 0 else TEXT,
                       font=("Segoe UI", self.fs(9), "bold"), wraplength=self.px(300), justify="left").pack(side="left")
            arrows = tk.Frame(head, bg=PANEL)
            arrows.pack(side="right")
            for sym, d in (("▲", -1), ("▼", 1)):
                a = self.label(arrows, sym, fg=MUTED, cursor="hand2", font=("Segoe UI", self.fs(8)))
                a.pack(side="left", padx=(self.px(3), 0))
                a.bind("<Button-1>", lambda _e, i=i, d=d: self._move(i, d))
            if step["isTravel"]:
                trip = t("lg_travel", gm=f"{step['dist']:.1f}", mark="✓" if step["measured"] else "~")
                if step["jumps"]:
                    trip += " · " + t("lg_jumps", n=step["jumps"])
            else:
                trip = t("lg_here")
            if step["refueled"]:
                trip = "⛽ " + t("lg_refuel") + " · " + trip
            self.label(card, trip, bg=PANEL, fg=MUTED, font=("Segoe UI", self.fs(8))).pack(anchor="w", padx=self.px(8))
            for a in step["actions"]:
                colour = GREEN if a["type"] == "LOAD" else GOLD
                txt = f"{t('lg_load') if a['type'] == 'LOAD' else t('lg_unload')}  {fmt_scu(a['amt'])} SCU {a['comm']}"
                line = self.label(card, txt, bg=PANEL, fg=colour, font=("Segoe UI", self.fs(9)))
                line.pack(anchor="w", padx=self.px(8))
                if len(names) > 1:
                    self.label(card, "   " + names.get(a["cId"], ""), bg=PANEL, fg=MUTED,
                               font=("Segoe UI", self.fs(7))).pack(anchor="w", padx=self.px(8))
            foot = tk.Frame(card, bg=PANEL)
            foot.pack(fill="x", padx=self.px(8), pady=(0, self.px(4)))
            info = t("lg_after", load=fmt_scu(step["load"]), fuel=f"{step['endFuel']:.2f}")
            if not step["valid"]:
                info = "⚠ " + t("lg_missing" if step.get("problem") == "missing" else "lg_invalid") + " · " + info
            self.label(foot, info, bg=PANEL, fg=RED if not step["valid"] else MUTED,
                       font=("Segoe UI", self.fs(7))).pack(side="left")
            if i == 0:
                self.button(foot, t("lg_complete"), lambda s=step: self._complete(s)).pack(side="right")

    def _reset_route(self):
        self.core.reset_route()
        self.refresh(force=True)

    def _move(self, i, d):
        self.core.move_step(i, d)
        self.refresh(force=True)

    def _complete(self, step):
        """Asks what was actually moved at this stop and the fuel shown in NAV mode, then moves on."""
        d = tk.Toplevel(self.win, bg=BG)
        d.title(t("lg_complete"))
        d.transient(self.win)
        d.attributes("-topmost", True)
        self.label(d, step["loc"], fg=GOLD, font=("Segoe UI", self.fs(10), "bold")).pack(anchor="w", padx=self.px(12), pady=(self.px(10), self.px(4)))
        amounts = []
        for a in step["actions"]:
            row = tk.Frame(d, bg=BG)
            row.pack(fill="x", padx=self.px(12), pady=self.px(1))
            self.label(row, f"{t('lg_load') if a['type'] == 'LOAD' else t('lg_unload')} {a['comm']}",
                       fg=GREEN if a["type"] == "LOAD" else GOLD).pack(side="left")
            # start from what the game logged: nothing loaded/unloaded yet means 0, half-way means check it
            game = self.core.game_cargo(a["cId"], "pickup" if a["type"] == "LOAD" else "dropoff")
            var = tk.StringVar(value="0" if game == "none" else fmt_scu(a["amt"]))
            e = self.entry(row, var, width=8)
            e.pack(side="right")
            amounts.append(var)
            if game in ("none", "partial"):
                self._mark(e, True)
                note = t("lg_game_none_load" if a["type"] == "LOAD" else "lg_game_none_unload") if game == "none" \
                    else t("lg_game_partial")
                self.label(d, "   " + note, fg=GOLD, font=("Segoe UI", self.fs(7)), wraplength=self.px(320),
                           justify="left").pack(anchor="w", padx=self.px(12))
        row = tk.Frame(d, bg=BG)
        row.pack(fill="x", padx=self.px(12), pady=(self.px(6), 0))
        self.label(row, t("lg_fuel_reading"), fg=FUEL).pack(side="left")
        fuel = tk.StringVar(value=f"{step['endFuel']:.2f}")
        self.entry(row, fuel, width=8).pack(side="right")
        self.label(d, t("lg_fuel_reading_help"), fg=MUTED, font=("Segoe UI", self.fs(7)), wraplength=self.px(300),
                   justify="left").pack(anchor="w", padx=self.px(12))
        buttons = tk.Frame(d, bg=BG)
        buttons.pack(fill="x", padx=self.px(12), pady=self.px(10))

        def ok():
            try:
                amts = [parse_scu(v.get()) or 0 for v in amounts]
                fuel_value = float(fuel.get().replace(",", ".")) if fuel.get().strip() else None
            except ValueError:
                return
            d.destroy()
            self.core.complete_step(step, amts, fuel_value)
            self.fuel_now_var.set(f"{self.core.state['currentFuelSCU']:.2f}")
            self.refresh(force=True)

        self.button(buttons, t("lg_confirm"), ok).pack(side="right")
        self.button(buttons, t("lg_cancel"), d.destroy).pack(side="right", padx=self.px(6))
        d.grab_set()

    def _render_game(self):
        f = self.frames["game"]
        added = {c.get("missionId") for c in self.core.state["contracts"]}
        shown = [c for c in self.game_contracts if c.get("cargo", True) and c["id"] not in added
                 and c["id"] not in self.core.state["dismissedMissions"]]
        if "game" in self.collapsed or not self._changed("game", [self.game_on, len(self.game_contracts), shown]):
            return
        for child in f.winfo_children():
            child.destroy()
        if not self.game_on:
            self.label(f, t("lg_game_off"), fg=MUTED, font=("Segoe UI", self.fs(8)), wraplength=self.px(400), justify="left").pack(anchor="w")
            return
        self.label(f, t("lg_open_in_game", n=len(self.game_contracts), max=MAX_ACTIVE_CONTRACTS), fg=MUTED,
                   font=("Segoe UI", self.fs(8))).pack(anchor="w")
        if not shown:
            self.label(f, t("lg_no_new"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(anchor="w")
            return
        for c in shown:
            card = tk.Frame(f, bg=PANEL, highlightbackground=GREEN, highlightthickness=1)
            card.pack(fill="x", pady=(self.px(2), self.px(2)))
            title = c["title"] + (f"  · {c['company']}" if c.get("company") else "")
            self.label(card, title, bg=PANEL, font=("Segoe UI", self.fs(9), "bold"), wraplength=self.px(390),
                       justify="left").pack(anchor="w", padx=self.px(8), pady=(self.px(4), 0))
            for line, known in self._legs(c):
                self.label(card, line, bg=PANEL, fg=TEXT if known else GOLD, font=("Segoe UI", self.fs(8)),
                           wraplength=self.px(390), justify="left").pack(anchor="w", padx=self.px(8))
            row = tk.Frame(card, bg=PANEL)
            row.pack(fill="x", padx=self.px(8), pady=self.px(4))
            self.button(row, t("lg_fill_form"), lambda c=c: self.fill_from_game(c)).pack(side="left")
            self.button(row, t("lg_hide"), lambda c=c: self._dismiss(c)).pack(side="left", padx=self.px(6))

    @staticmethod
    def _multi_pick(c):
        return len(c["pickups"]) > 1 and len(c["drops"]) < len(c["pickups"])

    def _legs(self, c):
        if self._multi_pick(c):
            comm = c.get("commodity") or (c["drops"][0]["commodity"] if c["drops"] else None) or t("lg_cargo")
            known = all(p["known"] for p in c["pickups"]) and all(d["known"] for d in c["drops"])
            return [(f"{comm}: {', '.join(p['place'] for p in c['pickups'])} → {', '.join(d['place'] for d in c['drops'])}", known)]
        out = []
        for d in c["drops"]:
            amount = f"{fmt_scu(d['scu'])} SCU " if d.get("scu") else ""
            out.append((f"{amount}{d.get('commodity') or t('lg_cargo')}: {d.get('from') or '?'} → {d['place']}",
                        d["known"] and bool(d.get("from"))))
        if not c["drops"]:
            out = [(t("lg_pickup_at", place=p["place"]), p["known"]) for p in c["pickups"]]
        return out or [(t("lg_places_later"), False)]

    def _dismiss(self, c):
        self.core.dismiss_mission(c["id"])
        self.refresh(force=True)

    def fill_from_game(self, c):
        if not c.get("cargo", True):
            return   # bounties, patrols and other missions are not cargo for the planner
        if "add" in self.collapsed:
            self._toggle_section("add")
        self.clear_form()
        for kind in ("pickup", "drop"):
            for row in list(self.rows[kind]):
                self._remove_row(kind, row)
        self.name_var.set(c["title"])
        self.form_mission = c["id"]
        comm = lambda d: d.get("commodity") or c.get("commodity") or ""
        if self._multi_pick(c):
            picks = [self.add_row("pickup", p["place"], c.get("commodity") or (c["drops"][0]["commodity"] if c["drops"] else "") or "")
                     for p in c["pickups"]]
            drops = [self.add_row("drop", d["place"], comm(d), d.get("scu") or "") for d in c["drops"]]
            if len(drops) == 1:
                self._share_total(drops[0], picks)
            note = t("lg_multi_note_known") if c["drops"] and c["drops"][0].get("scu") else t("lg_multi_note")
        else:
            pick_rows = {}
            for d in c["drops"]:
                src = d.get("from") or (c["pickups"][0]["place"] if c["pickups"] else "")
                key = (src, comm(d))
                if key in pick_rows:
                    v = pick_rows[key]["vars"]["scu"]
                    v.set(fmt_scu(parse_scu(v.get()) + d["scu"]) if d.get("scu") and parse_scu(v.get()) else "")
                else:
                    pick_rows[key] = self.add_row("pickup", src, comm(d), d.get("scu") or "")
                self.add_row("drop", d["place"], comm(d), d.get("scu") or "")
            if not c["drops"]:
                for p in c["pickups"]:
                    self.add_row("pickup", p["place"], c.get("commodity") or "")
                self.add_row("drop")
            if not self.rows["pickup"]:   # a retrieval before you reach the site: nothing known yet
                self.add_row("pickup")
            note = ""
        blanks = [r for k in ("pickup", "drop") for r in self.rows[k] if not r["vars"]["scu"].get()]
        for r in blanks:
            self._mark(r["scu_entry"], True)
            r["vars"]["scu"].trace_add("write", lambda *_a, r=r: self._mark(r["scu_entry"], not r["vars"]["scu"].get()))
        if not note and blanks:
            note = t("lg_amounts_missing")
        self.form_note.configure(text=note)
        target = next((r["scu_entry"] for r in self.rows["drop"] if not r["vars"]["scu"].get()), None) or \
            (blanks[0]["scu_entry"] if blanks else self.price_entry)
        target.focus_set()
        self.win.after(50, lambda: self._scroll_to(self.frames["add"]))

    def _share_total(self, drop, picks):
        """The game gives only the total to deliver: share it evenly over the pick-ups you haven't typed yourself."""
        busy = {"on": False}

        def share(*_a):
            total = parse_scu(drop["vars"]["scu"].get())
            if not total:
                return
            open_rows = [p for p in picks if not p["typed"]]
            rest = max(0, total - sum(parse_scu(p["vars"]["scu"].get()) or 0 for p in picks if p["typed"]))
            whole = isinstance(total, int)
            busy["on"] = True
            for n, p in enumerate(open_rows):
                left = len(open_rows) - n
                part = rest if left == 1 else (rest // left if whole else round(rest / left, 3))
                p["vars"]["scu"].set(fmt_scu(part))
                rest -= part
                self._mark(p["scu_entry"], True)
            busy["on"] = False

        def typed(p):
            if not busy["on"]:
                p["typed"] = True
                self._mark(p["scu_entry"], False)
                share()

        for p in picks:
            p["vars"]["scu"].trace_add("write", lambda *_a, p=p: typed(p))
        drop["vars"]["scu"].trace_add("write", share)
        share()

    def _scroll_to(self, widget):
        if self.body is None:
            return
        self.body.update_idletasks()
        total = max(1, self.body.winfo_height())
        self.canvas.yview_moveto(max(0, (widget.winfo_y() - self.px(30)) / total))

    def _render_contracts(self):
        f = self.frames["contracts"]
        data = [(c["id"], c["name"], c["totalSCU"], c["price"], c["pickedUp"], c["droppedOff"], c["feedback"]["status"])
                for c in self.core.state["contracts"]] + [bool(self.cfg.get("show_ended"))]
        if "contracts" in self.collapsed or not self._changed("contracts", data):
            return
        for child in f.winfo_children():
            child.destroy()
        active, ended = self.core.active_contracts(), self.core.ended_contracts()
        n = len(active)
        self.label(f, t("lg_active_count", n=n, max=MAX_ACTIVE_CONTRACTS),
                   fg=RED if n > MAX_ACTIVE_CONTRACTS else GOLD if n == MAX_ACTIVE_CONTRACTS else MUTED,
                   font=("Segoe UI", self.fs(8))).pack(anchor="w")
        for c in active:
            card = self._contract_card(f, c, BORDER)
            row = tk.Frame(card, bg=PANEL)
            row.pack(fill="x", padx=self.px(8), pady=self.px(4))
            price = self.label(row, f"{fmt_number(c['price'])} aUEC ✎", bg=PANEL, fg=GREEN, cursor="hand2")
            price.pack(side="left")
            price.bind("<Button-1>", lambda _e, c=c: self._edit_price(c))
            abandon = self.button(row, t("lg_abandon") + " ▾", None)
            abandon.configure(command=lambda c=c, b=abandon: self._abandon_menu(c, b))
            abandon.pack(side="right")
            self.button(row, t("lg_edit"), lambda c=c: self.edit_contract(c)).pack(side="right", padx=(0, self.px(4)))
        if not active:
            self.label(f, t("lg_no_contracts"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(anchor="w")
        if not ended:
            return
        show = bool(self.cfg.get("show_ended"))
        head = self.label(f, f"{'▾' if show else '▸'}  {t('lg_ended', n=len(ended))}", fg=MUTED,
                          font=("Segoe UI", self.fs(8), "bold"), cursor="hand2")
        head.pack(anchor="w", pady=(self.px(6), 0))
        head.bind("<Button-1>", lambda _e: self._toggle_ended())
        if not show:
            return
        for c in sorted(ended, key=lambda x: -x.get("endedAt", x["id"])):
            why = self.core.end_status(c) or "abandoned"
            card = self._contract_card(f, c, END_COLOURS[why])
            row = tk.Frame(card, bg=PANEL)
            row.pack(fill="x", padx=self.px(8), pady=self.px(4))
            self.label(row, t("lg_status_" + why), bg=PANEL, fg=END_COLOURS[why], font=("Segoe UI", self.fs(8), "bold")).pack(side="left")
            paid = t("lg_paid", n=fmt_number(c["awarded"])) if c.get("awarded") is not None else f"{fmt_number(c['price'])} aUEC"
            self.label(row, "  " + paid, bg=PANEL, fg=MUTED, font=("Segoe UI", self.fs(8))).pack(side="left")
            self.button(row, t("lg_forget"), lambda c=c: self._forget(c)).pack(side="right")
            if c["totalSCU"] - c["droppedOff"] > 0:
                self.button(row, t("lg_restore_contract"), lambda c=c: self._restore_contract(c)).pack(side="right", padx=(0, self.px(4)))

    def _contract_card(self, parent, c, border):
        card = tk.Frame(parent, bg=PANEL, highlightbackground=border, highlightthickness=1)
        card.pack(fill="x", pady=(self.px(2), self.px(2)))
        self.label(card, c["name"], bg=PANEL, font=("Segoe UI", self.fs(9), "bold"), wraplength=self.px(390),
                   justify="left").pack(anchor="w", padx=self.px(8), pady=(self.px(4), 0))
        goods = ", ".join(f"{fmt_scu(x['scu'])} {x['name']}" for x in c["commodities"])
        progress = t("lg_progress", up=fmt_scu(c["pickedUp"]), down=fmt_scu(c["droppedOff"]), total=fmt_scu(c["totalSCU"]))
        self.label(card, f"{goods} · {progress}", bg=PANEL, fg=MUTED, font=("Segoe UI", self.fs(8)),
                   wraplength=self.px(390), justify="left").pack(anchor="w", padx=self.px(8))
        return card

    def _toggle_ended(self):
        self.cfg["show_ended"] = not self.cfg.get("show_ended")
        self._save_cfg()
        self.refresh(force=True)

    def _abandon_menu(self, c, button):
        m = tk.Menu(self.win, tearoff=0, bg=PANEL, fg=TEXT, activebackground=BORDER, activeforeground=GOLD)
        m.add_command(label=t("lg_abandon_it"), command=lambda: self._end(c, "abandoned"))
        m.add_command(label=t("lg_mark_failed"), command=lambda: self._end(c, "failed"))
        m.add_command(label=t("lg_mark_completed"), command=lambda: self._end(c, "completed"))
        m.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _end(self, c, status):
        if c["pickedUp"] - c["droppedOff"] > 0 and status != "completed":
            if not messagebox.askyesno(t("lg_title"), t("lg_abandon_cargo", n=fmt_scu(c["pickedUp"] - c["droppedOff"]),
                                                         name=c["name"]), parent=self.win):
                return
        self.core.end_contract(c["id"], status)
        self.refresh(force=True)

    def _restore_contract(self, c):
        self.core.restore_contract(c["id"])
        self.refresh(force=True)

    def _forget(self, c):
        if messagebox.askyesno(t("lg_title"), t("lg_forget_confirm", name=c["name"]), parent=self.win):
            self.core.remove_contract(c["id"])
            self.refresh(force=True)

    def _edit_price(self, c):
        v = simpledialog.askstring(t("lg_reward"), c["name"], initialvalue=str(c["price"]), parent=self.win)
        if v is not None:
            digits = re.sub(r"[^\d]", "", v)
            self.core.set_price(c["id"], int(digits or 0))
            if c.get("rewardGlyphs"):
                self._learn_reward(c, c["rewardGlyphs"])
            self.refresh(force=True)

    def _render_ship(self):
        if "ship" in self.collapsed:
            return
        s = self.core.state
        names = list(dict.fromkeys(self.flown + [n for n in self.core.ships if n not in self.flown]))
        if s["shipName"] not in names and s["shipName"] != HULLC_SAFE:
            names.append(s["shipName"])
        labels = [self._ship_label(n) for n in names] + [f"{HULLC_SAFE}  ({fmt_number(2880)} SCU)"]
        if self._changed("ship", [labels, s["shipName"], s["shipCapacity"], s["currentLocation"]]):
            self.ship_box.configure(values=labels)
            self.ship_var.set(self._ship_label(s["shipName"]) if s["shipName"] != HULLC_SAFE else labels[-1])
            if self.win.focus_get() is not self.scu_entry:
                scu = self.core.ship_scu(s["shipName"])
                self.scu_var.set("" if scu is None else str(scu))
            self._mark(self.scu_entry, self.core.ship_scu(s["shipName"]) is None)
            self.loc_var.set(s["currentLocation"])
            self.fuel_tank_var.set(f"{s['shipMaxFuelSCU']:.2f}")
        if self._changed("drive", [s["shipName"], s["currentDriveKey"]]):
            drives = self.core.drives_for(s["shipName"])
            if s["currentDriveKey"] not in drives:
                drives = drives + [s["currentDriveKey"]]
            size = self.core.drive_size(s["shipName"])
            self.drive_label.configure(text=t("lg_drive_size", n=size) if size else t("lg_drive"))
            self.drive_box.configure(values=[self._drive_text(d) for d in drives])
            self.drive_var.set(self._drive_text(s["currentDriveKey"]))
        cargo, game_tank = self.core.game_values(s["shipName"])
        parts = ([f"{fmt_number(cargo)} SCU"] if cargo is not None else []) + ([t("lg_tank_value", n=f"{game_tank:.1f}")] if game_tank else [])
        self.game_values_label.configure(text=t("lg_game_values", values=" · ".join(parts)) if parts else t("lg_no_game_values"))
        if self.core.has_own_values(s["shipName"]) and parts:
            self.reset_values_button.pack(side="right")
        else:
            self.reset_values_button.pack_forget()
        note = []
        if getattr(self, "here", {}).get("ship"):
            note.append(t("lg_in_game_ship", ship=self.here["ship"]))
        if getattr(self, "here", {}).get("label"):
            note.append(t("lg_in_game_place", place=self.here["label"]))
        if self.core.ship_scu(s["shipName"]) is None:
            note.append(t("lg_type_scu"))
        measured = s["fuelRates"].get(self.core._rate_key())
        note.append(t("lg_rate_measured", rate=f"{measured:.1f}") if measured else t("lg_rate_book", rate=f"{s['calibratedRate']:.1f}"))
        self.ship_note.configure(text="\n".join(note))

    def _render_log(self):
        if "log" in self.collapsed:
            return
        legs = self.core.state["completedLegs"][-60:]
        if not self._changed("log", legs):
            return
        self.log_table.delete(*self.log_table.get_children())
        for leg in reversed(legs):
            self.log_table.insert("", "end", values=(leg.get("time", ""), leg.get("action", ""), leg.get("location", ""), leg.get("desc", "")))

    def _update_lists(self):
        places = sorted(self.core.places)
        if not self._changed("lists", [places, self.titles, self.commodities]):
            return
        self.loc_box.configure(values=places)
        standard = [f"{r} Rank - {d}{s} Cargo Haul" for r in ("Trainee", "Rookie", "Junior", "Member", "Experienced", "Senior", "Master")
                    for s in ("Extra Small", "Small", "Medium", "Large", "Bulk") for d in ("Direct ", "")]
        self.name_box.configure(values=list(dict.fromkeys(self.titles + standard)))
        for kind in ("pickup", "drop"):
            for row in self.rows[kind]:
                row["place_box"].configure(values=places)
                row["comm_box"].configure(values=self.commodities)
