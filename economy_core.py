"""Core of N.I.X. Economy: reads Star Citizen telemetry and logs changes to the player's aUEC balance.

The program only READS data (the TelemetryStream call). It never triggers game actions.
Everything is stored locally in economy.db next to this file; nothing is sent anywhere.

Categories, movement states and events are stored as language-neutral codes
("contract", "on_foot", "dead", ...); i18n.py turns them into text.
"""
import json
import os
import queue
import shutil
import sqlite3
import sys
import threading
import time

from paths import DATA_DIR, RESOURCE_DIR

APP_DIR = DATA_DIR   # where the player's own files are kept
sys.path.insert(0, os.path.join(RESOURCE_DIR, "gen"))

import grpc  # noqa: E402
from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc, types_pb2  # noqa: E402

ADDRESS = "127.0.0.1:2942"
DB_PATH = os.path.join(APP_DIR, "economy.db")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")

GROUP_WINDOW_S = 2.0          # balance changes closer together than this become one transaction
CONTRACT_WINDOW_S = 45.0      # income this close to a tracked contract ending counts as its payout
NEW_SESSION_GAP_S = 10 * 60   # this long without data starts a new session

LOCOMOTION = {
    types_pb2.ACTOR_LOCOMOTION_STATE_ON_FOOT: "on_foot",
    types_pb2.ACTOR_LOCOMOTION_STATE_EVA: "eva",
    types_pb2.ACTOR_LOCOMOTION_STATE_SEATED: "seated",
}
EV = types_pb2.GameEvent
EVENTS = {
    EV.GAME_EVENT_TYPE_ACTOR_DEAD: "dead",
    EV.GAME_EVENT_TYPE_ACTOR_RESPAWN: "respawn",
    EV.GAME_EVENT_TYPE_ACTOR_DOWNED: "downed",
}


# ---------------------------------------------------------------- config

LEGACY_CONFIG_KEYS = {"passfrase": "passphrase", "geometri": "geometry", "overst": "always_on_top"}


def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return {}
    for old, new in LEGACY_CONFIG_KEYS.items():   # settings saved by the first (Norwegian) version
        if old in cfg:
            cfg.setdefault(new, cfg.pop(old))
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


# ---------------------------------------------------------------- database

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    start_ts REAL NOT NULL,
    end_ts REAL,
    start_balance INTEGER,
    end_balance INTEGER,
    player TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    session_id INTEGER REFERENCES sessions(id),
    ts REAL NOT NULL,
    balance_before INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    category TEXT NOT NULL,
    detail TEXT,
    location TEXT,
    jurisdiction TEXT,
    locomotion TEXT,
    vehicle TEXT,
    seat TEXT,
    contract_id TEXT,
    contract_title TEXT,
    contract_giver TEXT,
    crime_stat INTEGER
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    session_id INTEGER,
    ts REAL NOT NULL,
    type TEXT NOT NULL,
    location TEXT
);
CREATE TABLE IF NOT EXISTS contracts (
    id INTEGER PRIMARY KEY,
    session_id INTEGER,
    contract_id TEXT,
    title TEXT,
    giver TEXT,
    start_ts REAL,
    end_ts REAL,
    objectives_done INTEGER,
    objectives_total INTEGER,
    expired INTEGER DEFAULT 0
);
"""

# Data logged by the first (Norwegian) version: old table -> (new table, column mapping)
LEGACY_TABLES = {
    "okter": ("sessions", {"id": "id", "start_ts": "start_ts", "slutt_ts": "end_ts", "start_saldo": "start_balance",
                           "slutt_saldo": "end_balance", "spiller": "player"}),
    "transaksjoner": ("transactions", {
        "id": "id", "okt_id": "session_id", "ts": "ts", "for_saldo": "balance_before", "etter_saldo": "balance_after",
        "belop": "amount", "kategori": "category", "detalj": "detail", "sted": "location",
        "jurisdiksjon": "jurisdiction", "bevegelse": "locomotion", "fartoy": "vehicle", "sete": "seat",
        "kontrakt_id": "contract_id", "kontrakt_tittel": "contract_title", "kontrakt_giver": "contract_giver",
        "crimestat": "crime_stat"}),
    "hendelser": ("events", {"id": "id", "okt_id": "session_id", "ts": "ts", "type": "type", "sted": "location"}),
    "kontrakter": ("contracts", {
        "id": "id", "okt_id": "session_id", "kontrakt_id": "contract_id", "tittel": "title", "giver": "giver",
        "start_ts": "start_ts", "slutt_ts": "end_ts", "mal_fullfort": "objectives_done",
        "mal_totalt": "objectives_total", "utlopt": "expired"}),
}
LEGACY_CODES = {
    ("transactions", "category"): {"Kontrakt": "contract", "Inntekt": "income", "Utgift": "expense", "Bot": "fine"},
    ("transactions", "locomotion"): {"Til fots": "on_foot", "EVA": "eva", "Sittende": "seated"},
    ("events", "type"): {"død": "dead", "nede": "downed"},
}
LEGACY_DB_NAME = "okonomi.db"


class Database:
    def __init__(self, path=DB_PATH):
        legacy = os.path.join(os.path.dirname(path), LEGACY_DB_NAME)
        if not os.path.exists(path) and os.path.exists(legacy):
            shutil.copy2(legacy, path)   # the old file is kept as it was
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.con.executescript(SCHEMA)
            self._migrate_legacy()
            self.con.commit()

    def _migrate_legacy(self):
        tables = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for old, (new, columns) in LEGACY_TABLES.items():
            if old not in tables:
                continue
            if self.con.execute(f"SELECT COUNT(*) FROM {new}").fetchone()[0] == 0:
                old_cols = {r[1] for r in self.con.execute(f"PRAGMA table_info({old})")}
                pairs = [(o, n) for o, n in columns.items() if o in old_cols]
                self.con.execute(f"INSERT INTO {new} ({', '.join(n for _, n in pairs)}) "
                                 f"SELECT {', '.join(o for o, _ in pairs)} FROM {old}")
            self.con.execute(f"ALTER TABLE {old} RENAME TO legacy_{old}")
        for (table, column), mapping in LEGACY_CODES.items():
            for old, new in mapping.items():
                self.con.execute(f"UPDATE {table} SET {column}=? WHERE {column}=?", (new, old))

    def execute(self, sql, args=()):
        with self.lock:
            cur = self.con.execute(sql, args)
            self.con.commit()
            return cur.lastrowid

    def query(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    # --- sessions
    def new_session(self, ts, balance, player):
        return self.execute("INSERT INTO sessions(start_ts, start_balance, end_balance, player) VALUES (?,?,?,?)",
                            (ts, balance, balance, player))

    def update_session(self, session_id, ts, balance):
        self.execute("UPDATE sessions SET end_ts=?, end_balance=? WHERE id=?", (ts, balance, session_id))

    def session_summary(self, session_id):
        rows = self.query("SELECT * FROM sessions WHERE id=?", (session_id,))
        if not rows:
            return None
        session = rows[0]
        txs = self.query("SELECT * FROM transactions WHERE session_id=? ORDER BY ts", (session_id,))
        income = sum(tx["amount"] for tx in txs if tx["amount"] > 0)
        expenses = sum(tx["amount"] for tx in txs if tx["amount"] < 0)
        duration = max((session["end_ts"] or time.time()) - session["start_ts"], 1)
        by_category = {}
        for tx in txs:
            by_category[tx["category"]] = by_category.get(tx["category"], 0) + tx["amount"]
        sources = {}
        for tx in txs:
            if tx["amount"] > 0:
                if tx["category"] == "contract" and tx["contract_title"]:
                    name = tx["contract_title"]
                else:
                    name = (tx["location"] or "").split(" › ")[-1]   # "" = unknown location
                sources[name] = sources.get(name, 0) + tx["amount"]
        return {
            "session": session, "count": len(txs), "income": income, "expenses": expenses,
            "net": income + expenses, "duration_s": duration, "per_hour": (income + expenses) / (duration / 3600),
            "by_category": sorted(by_category.items(), key=lambda kv: kv[1], reverse=True),
            "top_sources": sorted(sources.items(), key=lambda kv: kv[1], reverse=True)[:5],
            "contracts": self.query("SELECT * FROM contracts WHERE session_id=? ORDER BY start_ts", (session_id,)),
        }


# ---------------------------------------------------------------- tracking

class Tracker:
    """Watches the balance frame by frame, groups changes into transactions and stores them."""

    def __init__(self, db, notify=None):
        self.db = db
        self.notify = notify or (lambda *a: None)   # callback to the user interface: notify(kind, data)
        self.balance = None
        self.player = ""
        self.session_id = None
        self.last_data = 0.0
        self.pending = None                 # transaction still being grouped
        self.context = {}
        self.contract = None                # details of the tracked contract (cached per revision)
        self.contract_row = None
        self.ended_contracts = []           # (end_ts, contract) for recently ended contracts
        self.crime_stat = 0
        self.crime_stat_drop_ts = 0.0
        self.lock = threading.RLock()       # the UI thread may end a session while the reader thread writes
        self.closed = False                 # set when the program shuts down: later frames are ignored

    # --- helpers
    @staticmethod
    def _location(state):
        if not state.HasField("location"):
            return "", ""
        loc = state.location
        place = " › ".join(h.display_name or h.id for h in loc.hierarchy)
        jurisdiction = loc.jurisdiction.display_name if loc.HasField("jurisdiction") else ""
        return place, jurisdiction

    @staticmethod
    def _quantum(f):
        """Quantum fuel (0-1) and quantum travel, sent only while you sit in the pilot seat. For N.I.X. Logistics."""
        out = {"qt_fuel": None, "qt_state": 0, "qt_remaining_m": None, "qt_destination": None}
        if not f.HasField("vehicle"):
            return out
        vs = f.vehicle.state
        if vs.HasField("flight") and vs.flight.instruments.HasField("quantum_fuel"):
            out["qt_fuel"] = vs.flight.instruments.quantum_fuel
        if vs.HasField("quantum_travel"):
            qt = vs.quantum_travel
            out["qt_state"] = int(qt.state)
            if qt.HasField("remaining_distance_m"):
                out["qt_remaining_m"] = qt.remaining_distance_m
            if qt.HasField("destination"):
                out["qt_destination"] = qt.destination.display_name or qt.destination.id
        return out

    def _ensure_session(self, now, new_balance):
        if self.session_id is not None and now - self.last_data > NEW_SESSION_GAP_S:
            self._end_session(self.last_data)
        if self.balance is None:
            self.balance = new_balance          # first balance of a session is the starting point
        if self.session_id is None:
            self.session_id = self.db.new_session(now, self.balance, self.player)
            self.notify("session", self.session_id)

    def end_session(self, ts=None, closing=False):
        with self.lock:
            if closing:
                self.closed = True
            return self._end_session(ts)

    def _end_session(self, ts=None):
        if self.session_id is None:
            return None
        self._flush(force=True)
        session = self.session_id
        self.db.update_session(session, ts or time.time(), self.balance)
        self.session_id = None
        self.balance = None                     # the next balance becomes the new starting point
        self.contract = self.contract_row = None
        self.ended_contracts = []
        self.notify("session_end", session)
        return session

    # --- contracts
    def _update_contract(self, state, now):
        if state.HasField("tracked_contract"):
            tracked = state.tracked_contract
            if tracked.HasField("details"):      # sent once per revision: keep the last details otherwise
                d = tracked.details
                new = {
                    "id": d.contract_id, "title": d.title, "giver": d.giver_name,
                    "objective": d.current_objective.text if d.HasField("current_objective") else "",
                    "done": d.objectives_completed, "total": d.objectives_total,
                    "ends_at": d.ends_at_unix_ms / 1000 if d.HasField("ends_at_unix_ms") else None,
                }
                changed = self.contract is None or (new["id"], new["title"]) != (self.contract["id"], self.contract["title"])
                if changed:
                    self._contract_ended(now)
                    self.contract_row = self.db.execute(
                        "INSERT INTO contracts(session_id, contract_id, title, giver, start_ts, objectives_done, "
                        "objectives_total) VALUES (?,?,?,?,?,?,?)",
                        (self.session_id, new["id"], new["title"], new["giver"], now, new["done"], new["total"]))
                elif self.contract_row:
                    self.db.execute("UPDATE contracts SET objectives_done=?, objectives_total=? WHERE id=?",
                                    (new["done"], new["total"], self.contract_row))
                self.contract = new
                self.notify("contract", new)
        elif self.contract is not None:
            self._contract_ended(now)
            self.notify("contract", None)

    def _contract_ended(self, now):
        c = self.contract
        if c is None:
            return
        expired = 1 if (c["ends_at"] and now >= c["ends_at"] - 1) else 0
        if self.contract_row:
            self.db.execute("UPDATE contracts SET end_ts=?, expired=? WHERE id=?", (now, expired, self.contract_row))
        self.ended_contracts.append((now, dict(c)))
        self.ended_contracts = [e for e in self.ended_contracts if now - e[0] < 600]
        # The payout may have arrived just before the contract disappeared: relabel recent income.
        self._flush(force=True)
        self.db.execute(
            "UPDATE transactions SET category='contract', contract_id=?, contract_title=?, contract_giver=?, detail=? "
            "WHERE session_id=? AND amount>0 AND category='income' AND ts>=?",
            (c["id"], c["title"], c["giver"], c["title"], self.session_id, now - CONTRACT_WINDOW_S))
        self.contract = None
        self.contract_row = None
        self.notify("refresh", None)

    # --- transactions
    def _categorise(self, tx):
        if tx["amount"] > 0:
            c = tx.get("contract")
            if c and c["total"] and c["done"] >= c["total"]:
                return "contract", c
            for end_ts, ended in reversed(self.ended_contracts):
                if abs(tx["ts"] - end_ts) <= CONTRACT_WINDOW_S:
                    return "contract", ended
            return "income", None
        if self.crime_stat_drop_ts and abs(tx["ts"] - self.crime_stat_drop_ts) <= 15:
            return "fine", None
        return "expense", None

    def _flush(self, force=False, now=None):
        tx = self.pending
        if tx is None:
            return
        now = now or time.time()
        if not force and now - tx["last"] < GROUP_WINDOW_S:
            return
        self.pending = None
        if tx["amount"] == 0:
            return
        category, c = self._categorise(tx)
        c = c or tx.get("contract") or {}
        ctx = tx["ctx"]
        row = dict(session_id=self.session_id, ts=tx["ts"], balance_before=tx["before"], balance_after=tx["after"],
                   amount=tx["amount"], category=category, detail=c.get("title", "") if category == "contract" else "",
                   location=ctx.get("location", ""), jurisdiction=ctx.get("jurisdiction", ""),
                   locomotion=ctx.get("locomotion", ""), vehicle=ctx.get("vehicle", ""), seat=ctx.get("seat", ""),
                   contract_id=c.get("id", ""), contract_title=c.get("title", ""), contract_giver=c.get("giver", ""),
                   crime_stat=ctx.get("crime_stat", 0))
        cols = ",".join(row)
        row["id"] = self.db.execute(f"INSERT INTO transactions({cols}) VALUES ({','.join('?' * len(row))})",
                                    tuple(row.values()))
        self.db.update_session(self.session_id, now, self.balance)
        self.notify("transaction", row)

    # --- main entry point: one telemetry frame
    def frame(self, f, now=None):
        with self.lock:
            if not self.closed:
                self._frame(f, now)

    def _frame(self, f, now=None):
        now = now or time.time()
        for e in (f.events.events if f.HasField("events") else []):
            name = EVENTS.get(e.type)
            if name and self.session_id:
                self.db.execute("INSERT INTO events(session_id, ts, type, location) VALUES (?,?,?,?)",
                                (self.session_id, now, name, self.context.get("location", "")))
        if f.game.state != types_pb2.GAME_STATE_IN_GAME or not f.HasField("actor"):
            self._flush(now=now)
            return
        state = f.actor.state
        if not state.player_name:     # the server has not sent player data yet: a balance of 0 means "unknown"
            return
        if self.session_id is not None and self.player and state.player_name != self.player:
            # Switched to another character: close that character's session so the two balances
            # are never mixed up into one big "transaction".
            self._end_session(now)
        self.player = state.player_name
        place, jurisdiction = self._location(state)
        self.context = {
            "location": place, "jurisdiction": jurisdiction, "locomotion": LOCOMOTION.get(state.locomotion, ""),
            "seat": state.seat_name, "vehicle": f.vehicle.state.name if f.HasField("vehicle") else "",
            "crime_stat": state.crime_stat,
        }
        self.context.update(self._quantum(f))
        if state.crime_stat < self.crime_stat:
            self.crime_stat_drop_ts = now
        self.crime_stat = state.crime_stat

        new_balance = state.uec_balance
        self._ensure_session(now, new_balance)
        self.last_data = now
        self._update_contract(state, now)

        if new_balance != self.balance:
            if self.pending is None:
                self.pending = {"ts": now, "before": self.balance, "after": new_balance, "amount": 0, "last": now,
                                "ctx": dict(self.context),
                                "contract": dict(self.contract) if self.contract else None}
            tx = self.pending
            tx["after"] = new_balance
            tx["amount"] = new_balance - tx["before"]
            tx["last"] = now
            self.balance = new_balance
        self._flush(now=now)
        self.notify("status", {"balance": self.balance, "player": self.player, **self.context})

    def disconnected(self):
        with self.lock:
            self._flush(force=True)


# ---------------------------------------------------------------- reader thread

class Reader(threading.Thread):
    """Connects to the game, streams frames to the Tracker and reconnects when the stream drops."""

    def __init__(self, tracker, get_passphrase, notify, address=ADDRESS):
        super().__init__(daemon=True)
        self.tracker = tracker
        self.get_passphrase = get_passphrase   # returns the passphrase (the UI asks the player if it is missing)
        self.notify = notify
        self.address = address
        self.stop_event = threading.Event()
        self.call = None
        self.queue = queue.Queue()

    def run(self):
        delay = 1.0
        rejected = None   # passphrase the game just rejected: don't retry it (the game blocks after repeated failures)
        while not self.stop_event.is_set():
            passphrase = self.get_passphrase()
            if not passphrase or passphrase == rejected:
                if not passphrase:
                    self.notify("connection", ("no_passphrase", ""))
                self.stop_event.wait(2)
                continue
            try:
                with grpc.insecure_channel(self.address) as channel:
                    stub = api_pb2_grpc.GameTelemetryServiceStub(channel)
                    self.call = stub.TelemetryStream(api_pb2.TelemetryStreamRequest(),
                                                     metadata=[("authorization", f"Bearer {passphrase}")])
                    self.notify("connection", ("connecting", ""))
                    first = True
                    for f in self.call:
                        if first:
                            self.notify("connection", ("connected", ""))
                            first = False
                            delay = 1.0
                        self.tracker.frame(f)
                        if self.stop_event.is_set():
                            break
            except grpc.RpcError as e:
                code = e.code() if hasattr(e, "code") else None
                if code == grpc.StatusCode.UNAUTHENTICATED:
                    rejected = passphrase
                    self.notify("bad_passphrase", None)
                elif code == grpc.StatusCode.CANCELLED and self.stop_event.is_set():
                    break
                elif code == grpc.StatusCode.UNAVAILABLE:
                    self.notify("connection", ("waiting", ""))
                elif code != grpc.StatusCode.CANCELLED:
                    self.notify("connection", ("error", code.name if code else str(e)))
            except Exception as e:  # noqa: BLE001
                self.notify("connection", ("error", str(e)))
            self.tracker.disconnected()
            self.stop_event.wait(delay)
            delay = min(delay * 2, 10.0)

    def stop(self):
        self.stop_event.set()
        if self.call is not None:
            try:
                self.call.cancel()
            except Exception:  # noqa: BLE001
                pass
