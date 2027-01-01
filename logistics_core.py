"""N.I.X. Logistics: contracts, route, cargo load, fuel and earnings. No user interface here (see logistics_ui.py).

Based on the Logistics Companion V54 web page. The state uses the same field names as that page, so a BACKUP file
from it can be restored here.
"""
import copy
import json
import os
import re
import threading
import time

from gamedata import DRIVES
from i18n import scu_value
from knowledge import ship_data

MAX_ACTIVE_CONTRACTS = 10            # the game lets you hold at most 10 active contracts
HULLC_SAFE = "MISC Hull C (safe config)"
HULLC_SAFE_SCU = 2880
# a contract is "active" until it is delivered, abandoned or failed, as in the game
ENDED_STATUSES = ("completed", "abandoned", "failed")

# the three drives of earlier versions and of the web page
OLD_DRIVES = {"kama": "Kama", "pontes": "Pontes", "ts2": "TS-2"}
# distances between Stanton's planets (Gm), used until a route has been measured with real fuel readings
STANTON_GM = {("Hurston", "Crusader"): 32, ("Hurston", "ArcCorp"): 22, ("Hurston", "microTech"): 59,
              ("Crusader", "ArcCorp"): 42, ("Crusader", "microTech"): 58, ("ArcCorp", "microTech"): 59}
SYSTEM_GRAPH = {"Stanton": ["Terra", "Pyro", "Nyx"], "Pyro": ["Stanton", "Nyx", "Castra"], "Nyx": ["Pyro", "Stanton"],
                "Castra": ["Pyro", "Terra"], "Terra": ["Stanton", "Castra"]}


def default_state():
    return {
        "shipCapacity": 4608, "shipMaxFuelSCU": 21.9, "currentDriveKey": "Kama", "calibratedRate": DRIVES["Kama"][3],
        "currentLocation": "Everus Harbor (Hurston)", "currentFuelSCU": 21.9, "currentLoad": 0,
        "contracts": [], "completedLegs": [], "earnings": 0, "routeMemory": {}, "sessionStartTS": None,
        "manualRoute": None, "shipName": "MISC Hull C", "shipSpecs": {}, "shipFuel": {}, "dismissedMissions": [],
        "fuelRates": {},   # "ship|drive" -> measured quantum fuel use (mSCU per Gm)
        "shipDrives": {},  # ship -> the drive you chose for it; a ship that isn't here has its standard drive
    }


def base_ship(name):
    """The Hull C's safe configuration is the same ship with less cargo."""
    return "MISC Hull C" if name == HULLC_SAFE else name


def route_key(a, b):
    return f"{a}_{b}" if a < b else f"{b}_{a}"


class Logistics:
    """The planner's state and rules. Call save() after changes (done by the methods that change things)."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.state = default_state()
        self.places = {}          # label -> {"system", "planet"}; filled from what N.I.X. Economy knows
        self.bodies = {}          # planet or moon -> {"system", "planet"}, for places it hasn't learned
        self.ships = {}           # ship name -> SCU (None = unknown)
        self.ship_tanks = {}      # ship name -> quantum fuel tank SCU (None = unknown)
        self.load()

    # ------------------------------------------------------------------ storage
    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                self.state = self._clean(json.load(f))
        except (OSError, ValueError):
            pass

    @staticmethod
    def _clean(stored):
        """Fills in fields that older or web-made states lack. Raises ValueError for something that isn't a state."""
        if not isinstance(stored, dict) or not isinstance(stored.get("contracts"), list):
            raise ValueError("not a Logistics state")
        state = default_state()
        state.update({k: v for k, v in stored.items() if v is not None or k in ("sessionStartTS", "manualRoute")})
        if not state.get("shipName"):
            state["shipName"] = HULLC_SAFE if state.get("shipCapacity") == HULLC_SAFE_SCU else "MISC Hull C"
        for c in state["contracts"]:
            c.setdefault("feedback", {"status": "pending", "issues": [], "notes": ""})
            # the web version's report statuses: success/partial meant the contract was handed in
            if c["feedback"].get("status") in ("success", "partial"):
                c["feedback"]["status"] = "completed"
            c.setdefault("pickedUp", 0)
            c.setdefault("droppedOff", 0)
            c.setdefault("price", 0)
            c.setdefault("missionId", None)
        # 8.6 SCU was the Hull C's quantum tank before 4.10 and the old default; it is 21.9 SCU now
        hull_c = ("MISC Hull C", HULLC_SAFE)
        if state["shipName"] in hull_c and abs(state.get("shipMaxFuelSCU", 0) - 8.6) < 0.01:
            state["shipMaxFuelSCU"] = 21.9
        for name in hull_c:
            if abs(state.get("shipFuel", {}).get(name, 0) - 8.6) < 0.01:
                state["shipFuel"].pop(name)
        Logistics._recompute_load(state)
        Logistics._clean_drives(state)
        return state

    @staticmethod
    def _clean_drives(state):
        """Earlier versions had three size 3 drives and one choice for all ships. That choice is kept for the ships it
        fits. Fuel use measured with a drive that doesn't fit the ship is dropped: the tank size was wrong too."""
        old = OLD_DRIVES.get(state.get("currentDriveKey"))
        rates = {}
        for key, rate in state["fuelRates"].items():
            ship, _, drive = key.rpartition("|")
            drive = OLD_DRIVES.get(drive, drive)
            if drive in Logistics.drives_for(ship):
                rates[f"{ship}|{drive}"] = rate
        state["fuelRates"] = rates
        if old:
            for ship in {"MISC Hull C", base_ship(state["shipName"])}:
                if old in Logistics.drives_for(ship):
                    state["shipDrives"].setdefault(ship, old)
        state["shipDrives"] = {s: d for s, d in state["shipDrives"].items() if d in DRIVES}
        ship = base_ship(state["shipName"])
        state["currentDriveKey"] = state["shipDrives"].get(ship) or Logistics.standard_drive(ship)
        state["calibratedRate"] = state["fuelRates"].get(f"{ship}|{state['currentDriveKey']}") \
            or DRIVES[state["currentDriveKey"]][3]

    def save(self):
        with self.lock:
            text = json.dumps(self.state, ensure_ascii=False, indent=1)
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def backup_text(self):
        with self.lock:
            return json.dumps(self.state, ensure_ascii=False, indent=2)

    def restore(self, text):
        """Loads a BACKUP file (from this window or from the web version). Raises ValueError if it isn't one."""
        state = self._clean(json.loads(text))
        with self.lock:
            self.state = state
        self.save()

    def reset(self):
        with self.lock:
            keep = {k: self.state.get(k) for k in ("shipName", "shipSpecs", "shipFuel", "shipCapacity",
                                                   "shipMaxFuelSCU", "currentDriveKey", "routeMemory", "shipDrives",
                                                   "fuelRates", "calibratedRate")}
            self.state = default_state()
            self.state.update(keep)
        self.save()

    def report(self):
        s = self.state
        return json.dumps({
            "sessionTime": time.strftime("%Y-%m-%d %H:%M:%S"),
            "shipConfig": {"ship": s["shipName"], "capacity": s["shipCapacity"], "fuelMax": s["shipMaxFuelSCU"],
                           "drive": s["currentDriveKey"], "calibratedEfficiency": s["calibratedRate"]},
            "learnedRoutes": s["routeMemory"],
            "contracts": [{"name": c["name"], "totalSCU": c["totalSCU"], "feedbackStatus": c["feedback"]["status"],
                           "reportedIssues": c["feedback"]["issues"], "devNotes": c["feedback"]["notes"]}
                          for c in s["contracts"]],
            "logs": s["completedLegs"],
        }, ensure_ascii=False, indent=2)

    def log(self, action, location, desc):
        self.state["completedLegs"].append({"action": action, "location": location, "desc": desc,
                                            "time": time.strftime("%H:%M:%S"), "ts": int(time.time() * 1000)})
        del self.state["completedLegs"][:-300]

    # ------------------------------------------------------------------ ship
    def ship_scu(self, name):
        if name == HULLC_SAFE:
            return HULLC_SAFE_SCU
        return self.state["shipSpecs"].get(name) or self.ships.get(name)      # 0 = no cargo grid, None = unknown

    def ship_tank(self, name):
        """Quantum fuel tank (SCU): the one you entered, else the game's value for this ship."""
        base = "MISC Hull C" if name == HULLC_SAFE else name   # the safe config is the same ship
        return self.state["shipFuel"].get(name) or self.state["shipFuel"].get(base) or self.ship_tanks.get(base)

    def set_ship(self, name):
        s = self.state
        s["shipName"] = name
        tank = s["shipFuel"].get(name) or self.ship_tank(name)
        if tank:
            s["shipMaxFuelSCU"] = tank
            s["currentFuelSCU"] = min(s["currentFuelSCU"], tank) if s["currentFuelSCU"] else tank
        scu = self.ship_scu(name)
        s["shipCapacity"] = s["shipCapacity"] if scu is None else scu
        s["currentDriveKey"] = s["shipDrives"].get(base_ship(name)) or self.standard_drive(name)
        self._use_rate()
        s["manualRoute"] = None
        self.save()

    def set_ship_scu(self, scu):
        s = self.state
        s["shipSpecs"][s["shipName"]] = scu
        s["shipCapacity"] = scu
        s["manualRoute"] = None
        self.save()

    def game_values(self, name):
        """(cargo SCU, quantum tank SCU) the game has for this ship, without anything you typed. None if unknown."""
        base = "MISC Hull C" if name == HULLC_SAFE else name
        cargo = HULLC_SAFE_SCU if name == HULLC_SAFE else self.ships.get(name)
        return cargo, self.ship_tanks.get(base)

    def has_own_values(self, name):
        base = "MISC Hull C" if name == HULLC_SAFE else name
        return name in self.state["shipSpecs"] or name in self.state["shipFuel"] or base in self.state["shipFuel"]

    def reset_ship_values(self):
        """Forgets the cargo size and tank size you typed for the current ship and uses the game's values."""
        s = self.state
        name = s["shipName"]
        base = "MISC Hull C" if name == HULLC_SAFE else name
        s["shipSpecs"].pop(name, None)
        s["shipFuel"].pop(name, None)
        s["shipFuel"].pop(base, None)
        cargo, tank = self.game_values(name)
        if cargo is not None:
            s["shipCapacity"] = cargo
        if tank:
            s["shipMaxFuelSCU"] = tank
            s["currentFuelSCU"] = min(s["currentFuelSCU"], tank)
        s["manualRoute"] = None
        self.log("SHIP", "-", f"{name}: back to the game's values")
        self.save()

    def set_fuel_tank(self, scu):
        s = self.state
        s["shipMaxFuelSCU"] = scu
        s["shipFuel"][s["shipName"]] = scu
        s["currentFuelSCU"] = min(s["currentFuelSCU"], scu) if s["currentFuelSCU"] else scu
        self.save()

    def sync_ship_values(self):
        """Uses the game's cargo and tank size for the current ship, unless you typed your own. True if one changed."""
        s = self.state
        changed = False
        scu = self.ship_scu(s["shipName"])
        if scu is not None and scu != s["shipCapacity"]:
            s["shipCapacity"] = scu
            s["manualRoute"] = None
            changed = True
        tank = self.ship_tank(s["shipName"])
        if tank and abs(tank - s["shipMaxFuelSCU"]) > 0.01:
            s["shipMaxFuelSCU"] = tank
            s["currentFuelSCU"] = min(s["currentFuelSCU"], tank)
            changed = True
        if changed:
            self.save()
        return changed

    def _rate_key(self):
        return f"{base_ship(self.state['shipName'])}|{self.state['currentDriveKey']}"

    @staticmethod
    def drive_size(ship):
        """Size of the ship's quantum drive, None if unknown."""
        return ship_data(base_ship(ship))[2]

    @staticmethod
    def standard_drive(ship):
        """The drive the ship is sold with. For a ship the game data doesn't have: a common drive of its size."""
        size, standard = ship_data(base_ship(ship))[2:]
        return standard or {1: "Expedition", 2: "Odyssey", 4: "Allegro"}.get(size, "Kama")

    @staticmethod
    def drives_for(ship):
        """Names of the drives that fit the ship, the standard one first. All drives if its size isn't known."""
        size, known = ship_data(base_ship(ship))[2:]
        standard = Logistics.standard_drive(ship)
        names = [n for n, d in DRIVES.items() if size is None or d[0] == size]
        if size is None:
            return names
        # size 4 drives are built for one ship each and can't be swapped
        return [standard] + ([n for n in names if n != standard] if size < 4 or not known else [])

    def _use_rate(self):
        """Fuel use per Gm: measured for this ship and drive if possible, else the drive's book value."""
        self.state["calibratedRate"] = self.state["fuelRates"].get(self._rate_key()) \
            or DRIVES[self.state["currentDriveKey"]][3]

    def set_drive(self, key):
        """Remembers the drive fitted in the current ship."""
        if key in DRIVES:
            self.state["currentDriveKey"] = key
            self.state["shipDrives"][base_ship(self.state["shipName"])] = key
            self._use_rate()
            self.save()

    def learn_jump(self, jump, tank, from_label=None, to_label=None):
        """A quantum jump measured with telemetry: fuel before and after (0-1) and the distance covered.
        Teaches the fuel use per Gm for this ship and drive, and the distance between the two places."""
        gm = jump["traveled"] / 1e9
        used = (jump["fuel0"] - jump["fuel1"]) * tank
        if gm < 0.5 or used <= 0:
            return None
        rate = used * 1000 / gm
        if not self.ship_tank(self.state["shipName"]):
            return None                        # without the tank size a fuel percentage says nothing
        key = self._rate_key()
        old = self.state["fuelRates"].get(key)
        self.state["fuelRates"][key] = round(rate if old is None else old * 0.7 + rate * 0.3, 2)
        self._use_rate()
        if from_label and to_label and from_label != to_label:
            rk = route_key(from_label, to_label)
            m = self.state["routeMemory"].get(rk)
            if m:
                m["dist"], m["count"] = m["dist"] * 0.7 + gm * 0.3, m["count"] + 1
            else:
                self.state["routeMemory"][rk] = {"dist": gm, "count": 1}
        self.log("LEARNING", to_label or "-", f"Jump {gm:.1f} Gm used {used:.2f} SCU → {rate:.1f} mSCU/Gm")
        self.save()
        return rate

    # ------------------------------------------------------------------ contracts
    @staticmethod
    def is_open(c):
        """Active: not all delivered, and not completed, abandoned or failed."""
        return c["totalSCU"] - c["droppedOff"] > 0 and c["feedback"]["status"] not in ENDED_STATUSES

    @staticmethod
    def end_status(c):
        """Why a contract is no longer active: completed, abandoned or failed (None while active)."""
        status = c["feedback"]["status"]
        if status in ENDED_STATUSES:
            return status
        return "completed" if c["totalSCU"] > 0 and c["droppedOff"] >= c["totalSCU"] else None

    def active_contracts(self):
        return [c for c in self.state["contracts"] if self.is_open(c)]

    def ended_contracts(self):
        return [c for c in self.state["contracts"] if not self.is_open(c)]

    @staticmethod
    def _recompute_load(state):
        """Cargo on board is what the active contracts have picked up and not yet delivered. An ended contract's
        cargo no longer counts: handed in, or no longer deliverable."""
        state["currentLoad"] = scu_value(sum(max(0, c["pickedUp"] - c["droppedOff"]) for c in state["contracts"]
                                             if c["totalSCU"] - c["droppedOff"] > 0
                                             and c["feedback"]["status"] not in ENDED_STATUSES))

    def sync_cargo(self, progress):
        """Uses what the game logged about loading and unloading. progress: {mission id: {"pickup", "dropoff"}}.
        A finished pick-up means all of that contract's cargo is on board; a finished drop-off means all is delivered.
        Returns True if something changed."""
        changed = False
        for c in self.state["contracts"]:
            p = progress.get(c.get("missionId"))
            if not p or not self.is_open(c):
                continue
            c["gameCargo"] = p
            if p.get("pickup") == "done" and c["pickedUp"] < c["totalSCU"]:
                self.log("LOADED", "-", f"{c['name']}: all {c['totalSCU']} SCU (game)")
                c["pickedUp"] = c["totalSCU"]
                changed = True
            if p.get("dropoff") == "done" and c["droppedOff"] < c["totalSCU"]:
                c["droppedOff"] = c["totalSCU"]
                changed = True
        if changed:
            self._recompute_load(self.state)
            self.state["manualRoute"] = None
            self.save()
        return changed

    def game_cargo(self, contract_id, kind):
        """'none', 'partial', 'done' or None (unknown) for a contract's pick-up or drop-off, from the game's log."""
        c = next((x for x in self.state["contracts"] if x["id"] == contract_id), None)
        return (c.get("gameCargo") or {}).get(kind) if c else None

    def end_contract(self, contract_id, status, why=None):
        """Abandon (or mark as failed or completed) a contract: it leaves the route, its earnings so far stay.
        A completed contract counts its cargo on board as delivered."""
        for c in self.state["contracts"]:
            if c["id"] == contract_id and status in ENDED_STATUSES:
                if status == "completed" and c["pickedUp"] > c["droppedOff"]:
                    c["droppedOff"] = c["pickedUp"]
                c["feedback"]["status"] = status
                c["endedAt"] = int(time.time() * 1000)
                self.log(status.upper(), "-", f"{c['name']}{' (' + why + ')' if why else ''}")
        self._recompute_load(self.state)
        self.state["manualRoute"] = None
        self.save()

    def restore_contract(self, contract_id):
        """Makes an ended contract active again."""
        for c in self.state["contracts"]:
            if c["id"] == contract_id:
                c["feedback"]["status"] = "pending"
                c.pop("endedAt", None)
                self.log("RESTORED", "-", c["name"])
        self._recompute_load(self.state)
        self.state["manualRoute"] = None
        self.save()

    def sync_game(self, ended, session_started=None):
        """Contracts end here when they end in the game. ended: {mission id: {"how", "awarded"}}.
        A handed-in contract is marked completed and its earnings set to what the game paid.
        The game drops all contracts when you leave the universe (menu, AFK log-out, restart), so contracts
        added before you last joined are ended too. A contract you restore yourself isn't ended again for the same reason.
        Returns True if something changed."""
        s = self.state
        changed = False
        for c in s["contracts"]:
            if not self.is_open(c):
                continue
            end = ended.get(c.get("missionId"))
            if end and c.get("gameEndSeen") != c.get("missionId"):
                c["gameEndSeen"] = c.get("missionId")
                if end["how"] == "completed":
                    if end.get("awarded") is not None:
                        s["earnings"] = max(0, s["earnings"] + end["awarded"] - self._paid(c))
                        c["awarded"] = end["awarded"]
                        self.log("PAID", "-", f"{c['name']}: {end['awarded']} aUEC")
                    self.end_contract(c["id"], "completed", "game")
                else:
                    why = "game"
                    if end["how"] == "lost":
                        why = "left the game" + (f": {end['reason']}" if end.get("reason") else "")
                    self.end_contract(c["id"], "abandoned", why)
                changed = True
            elif session_started and c["id"] / 1000 < session_started - 5 and c.get("restartSeen") != session_started:
                c["restartSeen"] = session_started
                self.end_contract(c["id"], "abandoned", "game restarted")
                changed = True
        return changed

    def add_contract(self, name, price, pickups, drops, mission_id=None):
        """pickups/drops: lists of {"location", "commodity", "amount"}. Returns the new contract."""
        s = self.state
        if not s["sessionStartTS"]:
            s["sessionStartTS"] = int(time.time() * 1000)
        totals = {}
        for x in pickups + drops:
            x["amount"] = scu_value(x["amount"])
        for p in pickups:
            totals[p["commodity"]] = scu_value(totals.get(p["commodity"], 0) + p["amount"])
        contract = {"id": int(time.time() * 1000), "missionId": mission_id, "name": name or "Contract",
                    "commodities": [{"name": k, "scu": v} for k, v in totals.items()], "price": int(price or 0),
                    "pickups": pickups, "drops": drops, "totalSCU": scu_value(sum(p["amount"] for p in pickups)),
                    "pickedUp": 0, "droppedOff": 0, "feedback": {"status": "pending", "issues": [], "notes": ""}}
        while any(c["id"] == contract["id"] for c in s["contracts"]):
            contract["id"] += 1
        s["contracts"].append(contract)
        self.log("CONTRACT", "-", f"Added {contract['name']}")
        s["manualRoute"] = None
        self.save()
        return contract

    @staticmethod
    def _paid(c):
        """What the delivered part of a contract has earned."""
        if c.get("awarded") is not None:
            return c["awarded"]
        return round(c["droppedOff"] / c["totalSCU"] * c["price"]) if c["totalSCU"] > 0 else 0

    def update_contract(self, contract_id, name, price, pickups, drops, picked_up=None, dropped_off=None):
        """Corrects a contract: name, reward, lines, and how much has been picked up and delivered.
        Cargo on board and earnings follow the change."""
        s = self.state
        c = next((x for x in s["contracts"] if x["id"] == contract_id), None)
        if c is None:
            return None
        old_up, old_down, old_paid = c["pickedUp"], c["droppedOff"], self._paid(c)
        totals = {}
        for x in pickups + drops:
            x["amount"] = scu_value(x["amount"])
        for p in pickups:
            totals[p["commodity"]] = scu_value(totals.get(p["commodity"], 0) + p["amount"])
        c.update({"name": name or c["name"], "price": int(price or 0), "pickups": pickups, "drops": drops,
                  "commodities": [{"name": k, "scu": v} for k, v in totals.items()],
                  "totalSCU": scu_value(sum(p["amount"] for p in pickups))})
        up = old_up if picked_up is None else picked_up
        down = old_down if dropped_off is None else dropped_off
        c["pickedUp"] = scu_value(max(0, min(up, c["totalSCU"])))
        c["droppedOff"] = scu_value(max(0, min(down, c["pickedUp"])))
        s["currentLoad"] = scu_value(max(0, s["currentLoad"] + (c["pickedUp"] - old_up) - (c["droppedOff"] - old_down)))
        s["earnings"] = max(0, s["earnings"] + self._paid(c) - old_paid)
        self.log("EDIT", "-", f"Changed {c['name']}")
        s["manualRoute"] = None
        self.save()
        return c

    def remove_contract(self, contract_id):
        s = self.state
        s["contracts"] = [c for c in s["contracts"] if c["id"] != contract_id]
        s["manualRoute"] = None
        self.save()

    def set_price(self, contract_id, price):
        for c in self.state["contracts"]:
            if c["id"] == contract_id:
                c["price"] = int(price)
        self.save()

    def set_status(self, contract_id, status):
        for c in self.state["contracts"]:
            if c["id"] == contract_id:
                c["feedback"]["status"] = status
                if status == "failed":
                    self.log("FAILED", "-", c["name"])
        self.state["manualRoute"] = None
        self.save()

    def dismiss_mission(self, mission_id):
        d = self.state["dismissedMissions"]
        d.append(mission_id)
        del d[:-200]
        self.save()

    # ------------------------------------------------------------------ travel
    def place_info(self, label):
        """{"system", "planet"} for a place. A place it hasn't learned, such as a wreck in a delivery contract, is
        placed by the planet or moon in its name: 'Constellation wreck site (Daymar)', 'near Daymar',
        'Daymar (surface)'."""
        p = self.places.get(label)
        if p and p.get("system"):
            return p
        m = re.match(r"^near (.+)$", label or "") or re.search(r"\(([^()]+?)(?: surface)?\)$", label or "") \
            or re.match(r"^(.+) \(surface\)$", label or "")
        if m:
            name = m.group(1).strip().lower()
            for body, info in self.bodies.items():
                if body.lower() == name and info.get("system"):
                    return info
        return p

    def travel(self, a, b):
        """(jumps, distance in Gm, measured) between two places."""
        if a == b:
            return 0, 0.0, True
        memory = self.state["routeMemory"].get(route_key(a, b))
        if memory:
            return 0, memory["dist"], True
        pa, pb = self.place_info(a), self.place_info(b)
        if not pa or not pb or not pa.get("system") or not pb.get("system"):
            return 0, 45.0, False          # an unknown place: assume a trip within the system
        if pa["system"] == pb["system"]:
            if pa.get("planet") and pa.get("planet") == pb.get("planet"):
                return 0, 2.0, False       # same planet: station, surface and moons
            if pa["system"] == "Stanton":
                d = STANTON_GM.get((pa.get("planet"), pb.get("planet"))) or STANTON_GM.get((pb.get("planet"), pa.get("planet")))
                return 0, float(d or 45), False
            return 0, 80.0 if pa["system"] == "Pyro" else 50.0, False
        jumps = self._jumps(pa["system"], pb["system"])
        return (jumps, jumps * 100.0, False) if jumps is not None else (99, 9999.0, False)

    @staticmethod
    def _jumps(start, end):
        queue, seen = [(start, 0)], {start}
        while queue:
            current, n = queue.pop(0)
            if current == end:
                return n
            for nxt in SYSTEM_GRAPH.get(current, []):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append((nxt, n + 1))
        return None

    # ------------------------------------------------------------------ route
    def route(self, reset=False):
        """The stops in order, each {"loc", "actions": [...], "dist", "jumps", "endFuel", "refueled",
        "isTravel", "load", "valid", "measured"}. A route the player has reordered is kept until reset."""
        s = self.state
        ids = {c["id"] for c in s["contracts"] if self.is_open(c)}
        manual = s.get("manualRoute")
        if manual and not reset and all(a.get("cId") in ids for step in manual for a in step["actions"]):
            sequence = copy.deepcopy(manual)
        else:
            sequence = self._solve()
        s["manualRoute"] = [{"loc": st["loc"], "actions": st["actions"]} for st in sequence]

        fuel, load, here, rate = s["currentFuelSCU"], s["currentLoad"], s["currentLocation"], s["calibratedRate"]
        cap = s["shipCapacity"]
        for step in sequence:
            jumps, dist, measured = self.travel(here, step["loc"])
            need = dist * rate / 1000 + jumps * 2
            travel = here != step["loc"]
            refueled = False
            if travel and fuel < need:
                fuel, refueled = s["shipMaxFuelSCU"], True
            if travel:
                fuel = max(0.0, fuel - need)
            valid, problem = True, None
            for a in step["actions"]:
                load = scu_value(load + (a["amt"] if a["type"] == "LOAD" else -a["amt"]))
                if load > cap:
                    valid, problem = False, "over"       # more cargo than the ship holds
                elif load < 0:
                    valid, problem = False, "missing"    # unloading cargo that isn't on board yet
            step.update({"dist": dist, "jumps": jumps, "measured": measured, "endFuel": fuel, "refueled": refueled,
                         "isTravel": travel, "load": load, "valid": valid, "problem": problem})
            here = step["loc"]
        return sequence

    def _solve(self):
        s = self.state
        # a ship without a cargo grid still gets a route, with its stops marked as more than the ship holds
        cap = s["shipCapacity"] or 10**9
        sim = copy.deepcopy([c for c in s["contracts"] if self.is_open(c)])
        for c in sim:   # spread what is already picked up / dropped off over the lines, in order
            left = c["pickedUp"]
            for p in c["pickups"]:
                p["loaded"] = min(p["amount"], left)
                left = scu_value(left - p["loaded"])
            left = c["droppedOff"]
            for d in c["drops"]:
                d["dropped"] = min(d["amount"], left)
                left = scu_value(left - d["dropped"])
        here, load, sequence = s["currentLocation"], s["currentLoad"], []
        for _ in range(500):
            tasks = []
            for c in sim:
                for p in c["pickups"]:
                    rest = scu_value(p["amount"] - p["loaded"])
                    room = scu_value(cap - load)
                    if rest > 0 and room > 0:   # a pick-up bigger than the free space is loaded in parts
                        tasks.append({"type": "LOAD", "line": p, "c": c, "loc": p["location"],
                                      "comm": p["commodity"], "amt": min(rest, room)})
                on_board = scu_value(sum(p["loaded"] for p in c["pickups"]) - sum(d["dropped"] for d in c["drops"]))
                if on_board > 0:
                    for d in c["drops"]:
                        rest = scu_value(d["amount"] - d["dropped"])
                        if rest > 0:
                            tasks.append({"type": "UNLOAD", "line": d, "c": c, "loc": d["location"],
                                          "comm": d["commodity"], "amt": min(rest, on_board)})
            if not tasks:
                break

            def score(task):
                jumps, dist, _ = self.travel(here, task["loc"])
                value = -dist - jumps * 50 + (1000 if task["loc"] == here else 0)
                if task["type"] == "UNLOAD":
                    value += 20
                    # don't fly off to deliver part of a contract while more of it waits to be picked up and fits
                    if any(p["amount"] > p["loaded"] for p in task["c"]["pickups"]) and load < cap and task["loc"] != here:
                        value -= 60
                return value

            best = max(tasks, key=score)
            if best["type"] == "LOAD":
                load = scu_value(load + best["amt"])
                best["line"]["loaded"] = scu_value(best["line"]["loaded"] + best["amt"])
            else:
                load = scu_value(load - best["amt"])
                best["line"]["dropped"] = scu_value(best["line"]["dropped"] + best["amt"])
            action = {"type": best["type"], "cId": best["c"]["id"], "comm": best["comm"], "amt": best["amt"]}
            if sequence and sequence[-1]["loc"] == best["loc"]:
                same = next((a for a in sequence[-1]["actions"] if a["type"] == action["type"]
                             and a["cId"] == action["cId"] and a["comm"] == action["comm"]), None)
                if same:
                    same["amt"] = scu_value(same["amt"] + action["amt"])
                else:
                    sequence[-1]["actions"].append(action)
            else:
                sequence.append({"loc": best["loc"], "actions": [action]})
            here = best["loc"]
        return sequence

    def reset_route(self):
        """Forgets the order you set with ▲▼ and plans the best order again from where you are."""
        self.state["manualRoute"] = None
        self.log("ROUTE", self.state["currentLocation"], "Route reset")
        self.save()

    def move_step(self, index, direction):
        route = self.state.get("manualRoute") or []
        j = index + direction
        if 0 <= index < len(route) and 0 <= j < len(route):
            route[index], route[j] = route[j], route[index]
            self.save()

    def complete_step(self, step, amounts, fuel_reading):
        """The player has done the first stop: amounts actually moved (one per action) and the fuel shown in NAV."""
        s = self.state
        by_id = {c["id"]: c for c in s["contracts"]}
        for action, amount in zip(step["actions"], amounts):
            c = by_id.get(action["cId"])
            if not c:
                continue
            amount = scu_value(amount)
            if action["type"] == "LOAD":
                c["pickedUp"] = scu_value(c["pickedUp"] + amount)
                s["currentLoad"] = scu_value(s["currentLoad"] + amount)
            else:
                c["droppedOff"] = scu_value(c["droppedOff"] + amount)
                s["currentLoad"] = scu_value(s["currentLoad"] - amount)
                if c["totalSCU"] > 0 and c["price"] > 0:
                    payout = round(amount / c["totalSCU"] * c["price"])
                    s["earnings"] += payout
                    self.log("EARNING", step["loc"], f"Delivered {amount}, earned {payout}")
        s["currentLoad"] = max(0, s["currentLoad"])
        if fuel_reading is not None:
            if step.get("isTravel"):
                start = s["shipMaxFuelSCU"] if step.get("refueled") else s["currentFuelSCU"]
                used = start - fuel_reading
                if used > 0:   # the fuel used tells the real distance: remember it for this route
                    dist = used * 1000 / s["calibratedRate"]
                    key = route_key(s["currentLocation"], step["loc"])
                    m = s["routeMemory"].get(key)
                    if m:
                        m["dist"], m["count"] = m["dist"] * 0.7 + dist * 0.3, m["count"] + 1
                    else:
                        s["routeMemory"][key] = {"dist": dist, "count": 1}
                    self.log("LEARNING", "NavComp", f"Route {key} ~{dist:.1f} Gm")
            s["currentFuelSCU"] = fuel_reading
        s["currentLocation"] = step["loc"]
        self.log("TRAVEL" if step.get("isTravel") else "OPS", step["loc"], f"{len(step['actions'])} actions completed")
        s["manualRoute"] = None
        self.save()

    # ------------------------------------------------------------------ money
    def start_session(self):
        """Earned, time and aUEC per hour start again from zero, as N.I.X. Economy's session does. Contracts, cargo,
        fuel and the route are kept. The clock starts now if there are active contracts, else with the next one."""
        s = self.state
        if s["earnings"]:
            self.log("SESSION", "-", f"Session ended, earned {s['earnings']}")
        s["earnings"] = 0
        s["sessionStartTS"] = int(time.time() * 1000) if self.active_contracts() else None
        self.save()

    def stats(self):
        s = self.state
        potential = sum(c["price"] for c in s["contracts"] if self.is_open(c))
        start = s.get("sessionStartTS")
        seconds = max(0.0, time.time() - start / 1000) if start else 0.0
        per_hour = round(s["earnings"] / (seconds / 3600)) if seconds > 60 else 0
        return {"earned": s["earnings"], "potential": potential, "seconds": seconds, "per_hour": per_hour}
