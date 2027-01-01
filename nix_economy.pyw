"""N.I.X. Economy – live window for your aUEC balance in Star Citizen.

Unofficial and independent: neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games.
All visible text comes from lang/<code>.json (see i18n.py). Switch language with the menu at the top right.
"""
import ctypes
import datetime as dt
import os
import queue
import re
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import gamelog
import history
import i18n
from knowledge import Knowledge
from logistics_ui import LogisticsWindow
from economy_core import APP_DIR, Database, Reader, Tracker, load_config, save_config
from i18n import fmt_number, t

UI_SCALES = [0.75, 0.8, 0.9, 1.0, 1.25, 1.5, 2.0]   # quick choices in the size menu
SCALE_MIN, SCALE_MAX, SCALE_STEP = 0.5, 3.0, 0.05      # any custom size in between; Ctrl+wheel moves in steps
OPACITIES = (1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3)    # how solid the window is; Ctrl+Shift+wheel moves in steps
OPACITY_MIN, OPACITY_STEP = 0.2, 0.05


def parse_opacity(text, fallback=1.0):
    """'80 %', '80' or '0.8' -> 0.8, kept between OPACITY_MIN and 1."""
    try:
        v = float(str(text).replace("%", "").replace(",", ".").strip())
    except ValueError:
        return fallback
    v = v / 100 if v > 1 else v
    return min(1.0, max(OPACITY_MIN, round(v, 2)))
BASE_WIDTH, BASE_HEIGHT = 460, 700

BG, PANEL, BORDER, TEXT, MUTED, GOLD, GREEN, RED = (
    "#0b0f14", "#121922", "#1f2a36", "#d6dde6", "#7d8a99", "#f2b544", "#3ddc97", "#ff6b6b")


class App:
    def __init__(self, root):
        self.root = root
        self.db = Database()
        self.cfg = load_config()
        save_config(self.cfg)                      # rewrites settings from the old version with the new key names
        i18n.set_language(self.cfg.get("language", "en"))
        self.scale = float(self.cfg.get("ui_scale", 1.0))   # UI size chosen by the player, e.g. 0.75 for an overlay
        # Windows display scaling: 1.0 at 100 %, 1.5 at 150 % ... (1.0 when the process isn't DPI-aware)
        self.dpi = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self._pending_scale = None
        self.collapsed = set(self.cfg.get("collapsed", []))   # folded away: session, contract, transactions, controls
        self.messages = queue.Queue()
        self.needs_passphrase = not self.cfg.get("passphrase")
        self.session_id = None
        self.session_start = None
        self.income = self.expenses = 0
        # last values received, so the window can be redrawn after a language change
        self.last = {"connection": None, "status": None, "contract": "none"}

        root.configure(bg=BG)
        root.geometry(self._saved_geometry())
        root.attributes("-topmost", bool(self.cfg.get("always_on_top", False)))
        self.opacity = parse_opacity(self.cfg.get("opacity", 1.0))
        root.attributes("-alpha", self.opacity)
        self.hide_titlebar = bool(self.cfg.get("hide_titlebar", False))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._style()
        self._build()
        self._on_contract(None)          # "No tracked contract" until the game says otherwise
        self._bind_zoom_keys()
        if self.hide_titlebar:
            self.root.after(50, self._apply_titlebar)
        self.root.after(150, self._fit_height)

        # places, ships and contract titles learned while you play; read by N.I.X. Logistics
        self.knowledge = Knowledge(os.path.join(APP_DIR, "knowledge.json"))
        self.tracker = Tracker(self.db, notify=lambda kind, data: self.messages.put((kind, data)))
        self.reader = Reader(self.tracker, self._get_passphrase, notify=lambda kind, data: self.messages.put((kind, data)))
        self.reader.start()
        self.game_log = None
        if self.cfg.get("read_game_log"):
            self._start_game_log()
        self.logistics = LogisticsWindow(self)   # second window; shown with the Logistics button or its key
        self.logistics.start_session()           # closing the app ended the last session, also if the game isn't running
        self.root.after(200, self._pump)
        self.root.after(1000, self._tick)

    # ---------------------------------------------------------------- look
    def fs(self, size):
        """Font size (points) scaled to the chosen UI size. Tk already converts points for the screen's DPI."""
        return max(6, round(size * self.scale))

    def px(self, n):
        """Distance in pixels scaled to the chosen UI size and to Windows display scaling."""
        return round(n * self.scale * self.dpi)

    def _saved_geometry(self):
        """The saved window size, converted if Windows display scaling changed since it was saved."""
        geometry = self.cfg.get("geometry")
        if not geometry:
            return f"{self.px(BASE_WIDTH)}x{self.px(BASE_HEIGHT)}"
        m = re.match(r"(\d+)x(\d+)(.*)", geometry)
        saved_dpi = float(self.cfg.get("dpi", 1.0))   # older versions were not DPI-aware: 1.0
        if not m or abs(saved_dpi - self.dpi) < 0.01:
            return geometry
        f = self.dpi / saved_dpi
        return f"{round(int(m.group(1)) * f)}x{round(int(m.group(2)) * f)}{m.group(3)}"

    def _style(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER, borderwidth=0, rowheight=self.px(22), font=("Segoe UI", self.fs(9)))
        s.configure("Treeview.Heading", background=BG, foreground=MUTED, bordercolor=BORDER, lightcolor=BG, darkcolor=BG,
                    relief="flat", font=("Segoe UI", self.fs(8)))
        s.map("Treeview", background=[("selected", BORDER)])
        s.configure("TButton", background=PANEL, foreground=GOLD, bordercolor=BORDER, font=("Segoe UI", self.fs(9), "bold"))
        s.map("TButton", background=[("active", BORDER)])
        s.configure("TCheckbutton", background=BG, foreground=MUTED, font=("Segoe UI", self.fs(8)))
        s.configure("TSizegrip", background=BG)
        s.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=TEXT, arrowcolor=MUTED,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)

    def _label(self, parent, text, **kw):
        kw.setdefault("bg", parent["bg"])
        kw.setdefault("fg", TEXT)
        return tk.Label(parent, text=text, **kw)

    def _build(self):
        self.root.title(t("app_name"))
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=self.px(14), pady=(self.px(12), self.px(0)))
        title = self._label(top, t("app_title"), fg=GOLD, font=("Segoe UI", self.fs(11), "bold"))
        title.pack(side="left")
        if self.hide_titlebar:   # without the Windows title bar: our own close button
            close = self._label(top, "✕", fg=MUTED, font=("Segoe UI", self.fs(11)), cursor="hand2")
            close.pack(side="right", padx=(self.px(8), 0))
            close.bind("<Button-1>", lambda _e: self.close())
        # drag the top row to move the window; right-click it for the title bar option
        for widget in (top, title):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<Button-3>", self._header_menu)

        # language menu: one entry per file in lang/
        self.languages = i18n.available()
        self.language_choice = tk.StringVar(value=self.languages.get(i18n.language(), i18n.language()))
        menu = ttk.Combobox(top, textvariable=self.language_choice, values=list(self.languages.values()),
                            state="readonly", width=8, font=("Segoe UI", self.fs(8)))
        menu.pack(side="right", padx=(self.px(8), 0))
        menu.bind("<<ComboboxSelected>>", self._change_language)

        # UI size menu: makes the window smaller or larger, e.g. for use as an overlay on the game
        self.scale_choice = tk.StringVar(value=f"{round(self.scale * 100)} %")
        sizes = ttk.Combobox(top, textvariable=self.scale_choice, values=[f"{round(v * 100)} %" for v in UI_SCALES],
                             width=6, font=("Segoe UI", self.fs(8)))   # editable: type any size, e.g. 85
        sizes.pack(side="right", padx=(self.px(8), 0))
        sizes.bind("<<ComboboxSelected>>", self._change_scale)
        sizes.bind("<Return>", self._change_scale)
        sizes.bind("<FocusOut>", self._change_scale)
        self.status = self._label(top, t("starting"), fg=MUTED, font=("Segoe UI", self.fs(9)))
        self.status.pack(side="right")

        self.balance = self._label(self.root, "— aUEC", bg=BG, font=("Segoe UI", self.fs(26), "bold"))
        self.balance.pack(anchor="w", padx=self.px(14), pady=(self.px(6), self.px(0)))
        self.where = self._label(self.root, "", bg=BG, fg=MUTED, font=("Segoe UI", self.fs(9)), wraplength=self.px(430), justify="left")
        self.where.pack(anchor="w", padx=self.px(14))

        # --- collapsible sections: the widgets always exist, a collapsed section is just not shown
        body = self._section("session", "sec_session")
        cards = tk.Frame(body, bg=BG)
        cards.pack(fill="x", padx=self.px(10), pady=(self.px(2), self.px(4)))
        self.values = {}
        for i, (key, name) in enumerate([("card_session_net", "net"), ("card_per_hour", "per_hour"),
                                         ("card_income", "income"), ("card_expenses", "expenses")]):
            card = tk.Frame(cards, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=self.px(4), pady=self.px(4))
            cards.columnconfigure(i % 2, weight=1)
            self._label(card, t(key).upper(), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(
                anchor="w", padx=self.px(10), pady=(self.px(6), 0))
            value = self._label(card, "0", font=("Segoe UI", self.fs(15), "bold"))
            value.pack(anchor="w", padx=self.px(10), pady=(0, self.px(6)))
            self.values[name] = value
        self.session_info = self._label(body, "", fg=MUTED, font=("Segoe UI", self.fs(8)))
        self.session_info.pack(anchor="w", padx=self.px(14))

        body = self._section("contract", "sec_contract")
        self.contract = self._label(body, "", bg=PANEL, fg=TEXT, font=("Segoe UI", self.fs(9)), wraplength=self.px(420),
                                    justify="left", anchor="w", padx=self.px(10), pady=self.px(6))
        self.contract.pack(fill="x", padx=self.px(14), pady=(self.px(2), self.px(4)))

        # the buttons are packed before the list so they always stay at the bottom
        body = self._section("controls", "sec_controls", bottom=True)
        buttons = tk.Frame(body, bg=BG)
        buttons.pack(fill="x", padx=self.px(14), pady=(self.px(4), self.px(6)))
        ttk.Button(buttons, text=t("btn_history"), command=self.show_history).pack(side="left")
        ttk.Button(buttons, text=t("btn_end_session"), command=self.end_session).pack(side="left", padx=self.px(6))
        ttk.Button(buttons, text=t("btn_passphrase"), command=self.ask_passphrase).pack(side="left")
        ttk.Button(buttons, text=t("btn_logistics"), command=self.open_logistics).pack(side="left", padx=(self.px(6), 0))
        self.on_top = tk.BooleanVar(value=bool(self.cfg.get("always_on_top", False)))
        options = tk.Frame(body, bg=BG)
        options.pack(fill="x", padx=self.px(14), pady=(0, self.px(4)))
        ttk.Checkbutton(options, text=t("chk_on_top"), variable=self.on_top, command=self._set_on_top).pack(side="left")
        self.titlebar_var = tk.BooleanVar(value=self.hide_titlebar)
        ttk.Checkbutton(options, text=t("chk_hide_titlebar"), variable=self.titlebar_var,
                        command=lambda: self._set_titlebar(self.titlebar_var.get())).pack(side="left", padx=(self.px(12), 0))
        # opacity: see the game through the window; also Ctrl+Shift+mouse wheel over it
        self.opacity_choice = tk.StringVar(value=f"{round(self.opacity * 100)} %")
        alpha = ttk.Combobox(options, textvariable=self.opacity_choice, values=[f"{round(v * 100)} %" for v in OPACITIES],
                             width=6, font=("Segoe UI", self.fs(8)))   # editable: type any value, e.g. 65
        alpha.pack(side="right")
        self._label(options, t("lbl_opacity"), fg=MUTED, font=("Segoe UI", self.fs(8))).pack(side="right", padx=(0, self.px(4)))
        for ev in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
            alpha.bind(ev, lambda _e: self._set_opacity(parse_opacity(self.opacity_choice.get(), self.opacity)))
        self.game_log_var = tk.BooleanVar(value=bool(self.cfg.get("read_game_log", False)))
        ttk.Checkbutton(body, text=t("chk_game_log"), variable=self.game_log_var, command=self._toggle_game_log).pack(
            anchor="w", padx=self.px(14), pady=(0, self.px(10)))

        body = self._section("transactions", "sec_transactions", expand=True)
        self.table = ttk.Treeview(body, columns=("time", "amount", "category", "where"), show="headings", height=6)
        for col, key, width, anchor in [("time", "col_time", 52, "w"), ("amount", "col_amount", 95, "e"),
                                        ("category", "col_category", 90, "w"), ("where", "col_where", 200, "w")]:
            self.table.heading(col, text=t(key), anchor=anchor)
            self.table.column(col, width=self.px(width), anchor=anchor, stretch=(col == "where"))
        self.table.tag_configure("pos", foreground=GREEN)
        self.table.tag_configure("neg", foreground=RED)
        self.table.pack(fill="both", expand=True, padx=self.px(14), pady=(self.px(2), 0))

        if self.hide_titlebar:   # without the Windows frame: a grip in the corner to resize the window
            ttk.Sizegrip(self.root).place(relx=1.0, rely=1.0, anchor="se")

    # ---------------------------------------------------------------- collapsible sections
    def _section(self, key, title_key, expand=False, bottom=False):
        """A clickable header (▾ open / ▸ closed) and a body frame. The body is only shown while the section is open.
        bottom=True stacks the section from the bottom of the window (used for the button bar)."""
        is_open = key not in self.collapsed
        header = self._label(self.root, f"{'▾' if is_open else '▸'}  {t(title_key).upper()}",
                             bg=BG, fg=GOLD if is_open else MUTED, font=("Segoe UI", self.fs(8), "bold"), cursor="hand2")
        header.bind("<Button-1>", lambda _e: self._toggle_section(key))
        body = tk.Frame(self.root, bg=BG)
        if bottom:   # widgets packed at the bottom stack upwards: body first, then its header above it
            if is_open:
                body.pack(side="bottom", fill="x")
            header.pack(side="bottom", anchor="w", padx=self.px(14), pady=(self.px(8), 0 if is_open else self.px(8)))
        else:
            header.pack(anchor="w", padx=self.px(14), pady=(self.px(8), 0))
            if is_open:
                body.pack(fill="both" if expand else "x", expand=expand)
        return body

    def _toggle_section(self, key):
        self.root.update_idletasks()
        if key in self.collapsed:
            self.collapsed.discard(key)
            if key == "transactions":   # the list comes back: return to the height the window had before
                w, x, y = self.root.winfo_width(), self.root.winfo_x(), self.root.winfo_y()
                h = int(self.cfg.get("expanded_height", self.px(BASE_HEIGHT)))
                self.root.geometry(f"{w}x{h}+{x}+{y}")
        else:
            if key == "transactions":
                self.cfg["expanded_height"] = self.root.winfo_height()
            self.collapsed.add(key)
        self.cfg["collapsed"] = sorted(self.collapsed)
        save_config(self.cfg)
        self._rebuild()

    def _fit_height(self):
        """Without the list nothing fills the window, so shrink it to fit what is shown."""
        if "transactions" not in self.collapsed:
            return
        self.root.update_idletasks()
        w, x, y = self.root.winfo_width(), self.root.winfo_x(), self.root.winfo_y()
        self.root.geometry(f"{w}x{self.root.winfo_reqheight()}+{x}+{y}")

    def _change_language(self, _=None):
        name = self.language_choice.get()
        code = next((k for k, v in self.languages.items() if v == name), "en")
        if code == i18n.language():
            return
        i18n.set_language(code)
        self.cfg["language"] = code
        save_config(self.cfg)
        self._rebuild()
        self.logistics.rebuild()

    def _change_scale(self, _=None):
        """A size picked from the list or typed in the box ("85", "85 %" or "85%")."""
        m = re.search(r"\d+(?:[.,]\d+)?", self.scale_choice.get())
        if not m:
            self.scale_choice.set(f"{round(self.scale * 100)} %")
            return
        self._apply_scale(float(m.group().replace(",", ".")) / 100)

    def _zoom(self, steps):
        """Ctrl + mouse wheel or Ctrl + plus/minus: change the size in small steps. Applied after a short pause,
        so a quick turn of the wheel redraws the window once."""
        base = self._pending_scale if self._pending_scale is not None else self.scale
        self._pending_scale = min(SCALE_MAX, max(SCALE_MIN, round((base + steps * SCALE_STEP) * 100) / 100))
        self.scale_choice.set(f"{round(self._pending_scale * 100)} %")
        if getattr(self, "_zoom_job", None):
            self.root.after_cancel(self._zoom_job)
        self._zoom_job = self.root.after(250, self._apply_pending_zoom)

    def _apply_pending_zoom(self):
        self._zoom_job = None
        new, self._pending_scale = self._pending_scale, None
        if new is not None:
            self._apply_scale(new)

    def _bind_zoom_keys(self):
        self.root.bind_all("<Control-MouseWheel>", lambda e: self._zoom_in(e, 1 if e.delta > 0 else -1))
        self.root.bind_all("<Control-Shift-MouseWheel>", lambda e: self._opacity_in(e, 1 if e.delta > 0 else -1))
        for key in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            self.root.bind_all(key, lambda e: self._zoom_in(e, 1))
        for key in ("<Control-minus>", "<Control-KP_Subtract>"):
            self.root.bind_all(key, lambda e: self._zoom_in(e, -1))
        self.root.bind_all("<Control-Key-0>", lambda e: self._zoom_in(e, 0))

    def _zoom_in(self, event, steps):
        """Ctrl+wheel and Ctrl +/-/0 resize the window they happen in: this one or N.I.X. Logistics."""
        logistics = getattr(self, "logistics", None)
        try:
            in_logistics = logistics is not None and logistics.win is not None and \
                event.widget.winfo_toplevel() is logistics.win
        except (AttributeError, KeyError, tk.TclError):
            in_logistics = False
        if in_logistics:
            logistics.zoom(steps) if steps else logistics.apply_scale(1.0)
        elif steps:
            self._zoom(steps)
        else:
            self._apply_scale(1.0)

    def _apply_scale(self, new):
        new = min(SCALE_MAX, max(SCALE_MIN, round(new, 2)))
        if abs(new - self.scale) < 0.001:
            self.scale_choice.set(f"{round(self.scale * 100)} %")
            return
        # keep the window where it is, but resize it in step with the new UI size
        self.root.update_idletasks()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        x, y = self.root.winfo_x(), self.root.winfo_y()
        factor = new / self.scale
        self.scale = new
        self.cfg["ui_scale"] = new
        if "expanded_height" in self.cfg:
            self.cfg["expanded_height"] = round(int(self.cfg["expanded_height"]) * factor)
        self.root.geometry(f"{round(w * factor)}x{round(h * factor)}+{x}+{y}")
        self._save_geometry()
        self._rebuild()

    def _save_geometry(self):
        self.root.update_idletasks()
        self.cfg["geometry"] = self.root.geometry()
        self.cfg["dpi"] = round(self.dpi, 3)
        save_config(self.cfg)

    def _rebuild(self):
        """Draw the whole window again (after a language or size change) and restore the last known state."""
        logistics_win = getattr(getattr(self, "logistics", None), "win", None)
        for child in self.root.winfo_children():
            if child is not logistics_win:
                child.destroy()
        self._style()
        self._build()
        # show the last known state again
        if self.last["connection"]:
            self._on_connection(self.last["connection"])
        if self.last["status"]:
            self._on_status(self.last["status"])
        self._on_contract(None if self.last["contract"] == "none" else self.last["contract"])
        self._on_refresh(None)
        self._update_totals()
        self._show_session_info()
        self._fit_height()

    # ---------------------------------------------------------------- passphrase
    def _get_passphrase(self):
        """Called from the reader thread. Asks the main thread for the passphrase when it is missing."""
        if self.needs_passphrase:
            self.messages.put(("ask_passphrase", None))
            return None
        return self.cfg.get("passphrase")

    def ask_passphrase(self, message=None):
        if getattr(self, "_asking", False):
            return
        self._asking = True
        try:
            passphrase = simpledialog.askstring(t("pp_title"), (message + "\n\n" if message else "") + t("pp_prompt"),
                                                show="•", parent=self.root)
        finally:
            self._asking = False
        if passphrase:
            self.cfg["passphrase"] = passphrase.strip()
            save_config(self.cfg)
            self.needs_passphrase = False
            if self.reader.call is not None:
                try:
                    self.reader.call.cancel()   # reconnect with the new passphrase
                except Exception:  # noqa: BLE001
                    pass

    # ---------------------------------------------------------------- messages from the tracker
    def _pump(self):
        try:
            while True:
                kind, data = self.messages.get_nowait()
                getattr(self, "_on_" + kind, lambda d: None)(data)
        except queue.Empty:
            pass
        self.root.after(200, self._pump)

    def _on_connection(self, value):
        self.last["connection"] = value
        code, detail = value
        text = t("conn_" + code, detail=detail) if code == "error" else t("conn_" + code)
        colour = GREEN if code == "connected" else MUTED if code in ("connecting", "waiting") else RED
        self.status.config(text="● " + text, fg=colour)

    def _on_ask_passphrase(self, _):
        if self.needs_passphrase:
            self.ask_passphrase()

    def _on_bad_passphrase(self, _):
        self.needs_passphrase = True
        self._on_connection(("bad_passphrase", ""))
        self.ask_passphrase(t("pp_rejected"))

    def _on_session(self, session_id):
        self.session_id = session_id
        session = self.db.query("SELECT * FROM sessions WHERE id=?", (session_id,))[0]
        self.session_start = session["start_ts"]
        self.income = self.expenses = 0
        for item in self.table.get_children():
            self.table.delete(item)
        self._update_totals()
        self._show_session_info()
        self.logistics.start_session()   # also after a restart, when no session_end was seen

    def _on_session_end(self, session_id):
        self.logistics.start_session()
        self.show_summary(session_id)
        self.session_id = None

    def _on_status(self, d):
        self.last["status"] = d
        self.knowledge.set_player(d.get("player"))
        self.knowledge.learn_ship(d.get("vehicle"))
        self.knowledge.learn_location((d.get("location") or "").split(" › "))
        self.knowledge.set_flight(d.get("vehicle"), d.get("qt_fuel"), d.get("qt_state", 0),
                                  d.get("qt_remaining_m"), d.get("qt_destination"))
        self.balance.config(text=f"{fmt_number(d['balance'])} aUEC")
        parts = [d.get("player", ""), d.get("location", "")]
        if d.get("vehicle"):
            parts.append(d["vehicle"])
        self.where.config(text="  ·  ".join(p for p in parts if p))

    def _on_contract(self, c):
        self.last["contract"] = c if c else "none"
        if c and self.game_log:
            self.game_log.note_tracked(c.get("id"), c.get("objective"))
        if not c:
            self.contract.config(text=t("no_contract"), fg=MUTED)
            return
        lines = [c["title"] or t("untitled")]
        if c["giver"]:
            lines[0] += f"  —  {c['giver']}"
        if c["objective"]:
            lines.append(f"▸ {c['objective']}")
        pickup = self._pickup_text(c)
        if pickup:
            lines.append(pickup)
        if c["total"]:
            lines.append(t("objectives", done=c["done"], total=c["total"]))
        self.contract.config(text="\n".join(lines), fg=TEXT)

    def _on_transaction(self, tx):
        if tx["amount"] > 0:
            self.income += tx["amount"]
        else:
            self.expenses += tx["amount"]
        self._add_row(tx, first=True)
        self._update_totals()

    def _on_refresh(self, _):
        """Categories can change afterwards (contract payout): reload the list."""
        for item in self.table.get_children():
            self.table.delete(item)
        if self.session_id is None:
            return
        for tx in self.db.query("SELECT * FROM transactions WHERE session_id=? ORDER BY ts DESC LIMIT 200",
                                (self.session_id,)):
            self._add_row(tx)

    def _add_row(self, tx, first=False):
        if tx["category"] == "contract":
            where = tx.get("contract_title")
        else:
            where = (tx.get("location") or "").split(" › ")[-1]
        self.table.insert("", 0 if first else "end", tags=("pos" if tx["amount"] > 0 else "neg",), values=(
            dt.datetime.fromtimestamp(tx["ts"]).strftime("%H:%M"), fmt_number(tx["amount"], True),
            i18n.category_name(tx["category"]), where or ""))

    def _update_totals(self):
        net = self.income + self.expenses
        hours = max((time.time() - self.session_start) / 3600, 1e-9) if self.session_start else 0
        for name, value in [("net", net), ("income", self.income), ("expenses", self.expenses),
                            ("per_hour", net / hours if hours > 1 / 60 else 0)]:
            self.values[name].config(text=fmt_number(round(value), True),
                                     fg=GREEN if value > 0 else RED if value < 0 else TEXT)

    def _show_session_info(self):
        if self.session_start and self.session_id:
            self.session_info.config(text=t("session_started",
                                            time=dt.datetime.fromtimestamp(self.session_start).strftime("%H:%M"),
                                            duration=i18n.fmt_duration(time.time() - self.session_start)))

    def _tick(self):
        self._show_session_info()
        if self.session_start and self.session_id:
            self._update_totals()
        self.root.after(15000, self._tick)

    # ---------------------------------------------------------------- buttons
    def show_history(self):
        try:
            history.build_all(self.db, current_player=self.tracker.player)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(t("history_title"), t("history_error", error=e), parent=self.root)

    def open_logistics(self):
        self.logistics.toggle()

    def _on_logistics_toggle(self, _):
        """The show/hide key was pressed (it may come while the game has focus)."""
        self.logistics.toggle()

    def _on_logistics_read(self, _):
        """The reading key was pressed: show the frame, or read the contract under it."""
        self.logistics.read_key_pressed()

    def end_session(self):
        if self.tracker.session_id is None:
            messagebox.showinfo(t("session_title"), t("no_session"), parent=self.root)
            return
        self.tracker.end_session()   # the next balance from the game starts a new session

    def show_summary(self, session_id):
        s = self.db.session_summary(session_id)
        if not s or s["count"] == 0:
            return
        session = s["session"]
        end = session["end_ts"] or time.time()
        lines = [
            t("summary_header", start=i18n.fmt_time(session["start_ts"], short=True),
              end=dt.datetime.fromtimestamp(end).strftime("%H:%M"), duration=i18n.fmt_duration(s["duration_s"])),
            "",
            t("summary_income", value=fmt_number(s["income"], True)),
            t("summary_expenses", value=fmt_number(s["expenses"], True)),
            t("summary_net", value=fmt_number(s["net"], True)),
            t("summary_per_hour", value=fmt_number(round(s["per_hour"]), True)),
            t("summary_balance", start=fmt_number(session["start_balance"] or 0),
              end=fmt_number(session["end_balance"] or 0)),
        ]
        if s["by_category"]:
            lines += ["", t("summary_by_category")] + [f"  {i18n.category_name(k)}: {fmt_number(v, True)}"
                                                       for k, v in s["by_category"]]
        if s["top_sources"]:
            lines += ["", t("summary_top_income")] + [f"  {k or t('unknown_location')}: {fmt_number(v, True)}"
                                                      for k, v in s["top_sources"]]
        done = [c for c in s["contracts"] if c["objectives_total"] and c["objectives_done"] >= c["objectives_total"]]
        if s["contracts"]:
            lines += ["", t("summary_contracts", count=len(s["contracts"]), done=len(done))]
        title = t("summary_title") + (f" – {session['player']}" if session.get("player") else "")
        messagebox.showinfo(title, "\n".join(lines), parent=self.root)

    # ---------------------------------------------------------------- optional: pick-up points from Game.log
    def _start_game_log(self):
        path = self.cfg.get("game_log_path") or gamelog.find_game_log()
        if not path or not os.path.isfile(path):
            messagebox.showinfo(t("game_log_title"), t("game_log_choose"), parent=self.root)
            path = filedialog.askopenfilename(parent=self.root, title=t("game_log_title"),
                                              filetypes=[("Game.log", "Game.log"), ("*.log", "*.log")])
            if not path:
                return False
            self.cfg["game_log_path"] = path
            save_config(self.cfg)
        self.game_log = gamelog.GameLogWatcher(path, self.knowledge)
        self.game_log.start()
        self.root.after(3000, self._refresh_pickup)
        return True

    def _toggle_game_log(self):
        on = self.game_log_var.get()
        if on and not self.game_log:
            on = self._start_game_log()
            self.game_log_var.set(on)
        elif not on and self.game_log:
            self.game_log.stop()
            self.game_log = None
        self.cfg["read_game_log"] = bool(on)
        save_config(self.cfg)
        self._on_contract(None if self.last["contract"] == "none" else self.last["contract"])

    def _pickup_text(self, c):
        if not self.game_log or not c:
            return ""
        places = self.game_log.pickups_for(c.get("title"), c.get("objective"), c.get("id"))
        texts = []
        for kind, station, body in places:
            if kind == "station":
                texts.append(t("pickup_station", station=station, body=body))
            elif kind == "surface":
                texts.append(t("pickup_surface", body=body))
            else:
                texts.append(t("pickup_near", body=body))
        return t("pickup_label", places=", ".join(texts)) if texts else ""

    def _refresh_pickup(self):
        """The log is read in the background: show a pick-up point as soon as it has been found."""
        if not self.game_log:
            return
        if self.last["contract"] != "none":
            self._on_contract(self.last["contract"])
        self.root.after(3000, self._refresh_pickup)

    # ---------------------------------------------------------------- title bar and moving the window
    def _drag_start(self, event):
        self._drag_offset = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        dx, dy = getattr(self, "_drag_offset", (0, 0))
        self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _header_menu(self, event):
        menu = tk.Menu(self.root, tearoff=0, bg=PANEL, fg=TEXT, activebackground=BORDER, activeforeground=GOLD)
        hidden = tk.BooleanVar(value=self.hide_titlebar)
        menu.add_checkbutton(label=t("chk_hide_titlebar"), variable=hidden,
                             command=lambda: self._set_titlebar(hidden.get()))
        menu.add_separator()
        menu.add_command(label=t("menu_close"), command=self.close)
        menu.tk_popup(event.x_root, event.y_root)

    def _set_titlebar(self, hide):
        self.hide_titlebar = bool(hide)
        self.cfg["hide_titlebar"] = self.hide_titlebar
        save_config(self.cfg)
        self._apply_titlebar()
        self._rebuild()   # adds or removes the ✕ and the resize grip

    def _apply_titlebar(self):
        """Hide or show the Windows title bar, keeping the window in the taskbar either way."""
        self.root.update_idletasks()
        x, y = self.root.winfo_x(), self.root.winfo_y()
        self.root.withdraw()
        self.root.overrideredirect(self.hide_titlebar)
        if self.hide_titlebar and sys.platform == "win32":
            try:   # a window without a frame normally drops out of the taskbar: put it back
                GWL_EXSTYLE, WS_EX_APPWINDOW, WS_EX_TOOLWINDOW = -20, 0x00040000, 0x00000080
                hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
                style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, (style & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW)
            except Exception:  # noqa: BLE001
                pass
        self.root.deiconify()
        self.root.geometry(f"+{x}+{y}")
        self.root.attributes("-topmost", bool(self.cfg.get("always_on_top", False)))
        self.root.attributes("-alpha", self.opacity)

    def _set_opacity(self, value):
        self.opacity = min(1.0, max(OPACITY_MIN, round(value, 2)))
        self.root.attributes("-alpha", self.opacity)
        if hasattr(self, "opacity_choice"):
            self.opacity_choice.set(f"{round(self.opacity * 100)} %")
        self.cfg["opacity"] = self.opacity
        save_config(self.cfg)

    def _opacity_in(self, event, steps):
        """Ctrl+Shift+wheel: more or less see-through, for the window the mouse is over."""
        logistics = getattr(self, "logistics", None)
        try:
            in_logistics = logistics is not None and logistics.win is not None and \
                event.widget.winfo_toplevel() is logistics.win
        except (AttributeError, KeyError, tk.TclError):
            in_logistics = False
        if in_logistics:
            logistics.set_opacity(logistics.opacity + steps * OPACITY_STEP)
        else:
            self._set_opacity(self.opacity + steps * OPACITY_STEP)

    def _set_on_top(self):
        self.root.attributes("-topmost", self.on_top.get())
        self.cfg["always_on_top"] = self.on_top.get()
        save_config(self.cfg)

    def close(self):
        self._save_geometry()
        self.reader.stop()
        self.reader.join(timeout=2)
        if self.game_log:
            self.game_log.stop()
        self.knowledge.save()
        self.logistics.close()
        save_config(self.cfg)
        session = self.tracker.end_session(closing=True)
        if session:
            self.show_summary(session)
        self.root.destroy()


def enable_dpi_awareness():
    """Tell Windows the app scales itself, so text stays sharp on screens with display scaling above 100 %."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)    # system DPI aware (Windows 8.1 and later)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()     # older Windows
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    enable_dpi_awareness()
    root = tk.Tk()
    App(root)
    root.mainloop()
