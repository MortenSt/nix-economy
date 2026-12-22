"""What N.I.X. Economy learns while you play: places, ships, contract titles and commodities.

Sources:
  * telemetry (always): where you are ("Stanton System › Stanton › ArcCorp › Baijini Point") and the ship you sit in
  * Game.log (only when that option is on): named contract destinations and pick-up points, their positions,
    contract titles and commodities

A place's position is stored relative to its planet or moon, as the game logs it. The first time a pick-up or
drop-off objective is completed, the place you are at (from telemetry) is tied to that objective's position, so the
next contract with the same position gets a name. Everything is kept in knowledge.json next to the program,
on this PC only.
"""
import json
import math
import os
import re
import threading
import time

SAME_SPOT_M = 5000          # two positions on one body closer than this are the same place
MAX_SPOTS = 8

# Stanton's planets and moons; other bodies are added from Game.log ("Planet 'OOC_Stanton_1a_Ariel'")
STANTON = {
    "Hurston": ["Ariel", "Aberdeen", "Magda", "Ita"],
    "Crusader": ["Cellin", "Daymar", "Yela"],
    "ArcCorp": ["Lyria", "Wala"],
    "microTech": ["Calliope", "Clio", "Euterpe"],
}
LAGRANGE = {"HUR": "Hurston", "CRU": "Crusader", "ARC": "ArcCorp", "MIC": "microTech"}

# Starting points so the planner is useful before anything has been learned. (name, body, system)
STARTER_PLACES = [
    ("Everus Harbor", "Hurston", "Stanton"), ("Seraphim Station", "Crusader", "Stanton"),
    ("Baijini Point", "ArcCorp", "Stanton"), ("Port Tressler", "microTech", "Stanton"),
    ("Lorville", "Hurston", "Stanton"), ("Orison", "Crusader", "Stanton"),
    ("Area18", "ArcCorp", "Stanton"), ("New Babbage", "microTech", "Stanton"),
    ("Pyro Gateway", "Stanton", "Stanton"), ("Nyx Gateway", "Stanton", "Stanton"),
    ("Stanton Gateway", "Pyro", "Pyro"), ("Checkmate Station", "Pyro I", "Pyro"),
    ("Monox Station", "Pyro II", "Pyro"), ("Levski", "Delamar", "Nyx"),
]
# (name, cargo SCU). Values for the current game version; a value you enter yourself wins.
STARTER_SHIPS = [
    ("MISC Hull C", 4608), ("Crusader C2 Hercules Starlifter", 696), ("Crusader M2 Hercules Starlifter", 522),
    ("Drake Caterpillar", 576), ("Argo RAFT", 192), ("MISC Freelancer MAX", 120), ("MISC Freelancer", 66),
    ("MISC Starlancer MAX", 224), ("RSI Constellation Taurus", 174), ("RSI Zeus Mk II CL", 128),
    ("CNOU Mustang Alpha", 4), ("Crusader Mercury Star Runner", 114), ("Crusader C1 Spirit", 64),
    ("MISC Hull A", 64), ("Anvil Valkyrie", 90), ("Drake Cutlass Black", 46), ("Anvil Carrack", 456),
]
COMPANIES = {
    "Covalex_Hauling": "Covalex", "RedWind_Hauling": "Red Wind", "LingFamilyHauling_Hauling": "Ling Family",
    "FTL_Courier": "FTL Courier", "FTL_RecoverItem": "FTL Courier",
}


def company_name(generator):
    return COMPANIES.get(generator, (generator or "").replace("_Hauling", "").replace("_", " "))


def system_name(text):
    """'Stanton System' -> 'Stanton'."""
    return re.sub(r"\s+System$", "", text or "").strip()


class Knowledge:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = {"places": {}, "ships": {}, "titles": {}, "commodities": {}, "bodies": {}, "scanned_logs": []}
        self.here = {"place": None, "body": None, "system": None, "ship": None, "player": None, "ts": 0}
        self._dirty = False
        self._load()
        for planet, moons in STANTON.items():
            self.data["bodies"].setdefault(planet, {"planet": planet, "system": "Stanton"})
            for moon in moons:
                self.data["bodies"].setdefault(moon, {"planet": planet, "system": "Stanton"})
        threading.Thread(target=self._saver, daemon=True).start()

    # ------------------------------------------------------------------ storage
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                stored = json.load(f)
            for key in self.data:
                if isinstance(stored.get(key), type(self.data[key])):
                    self.data[key] = stored[key]
        except (OSError, ValueError):
            pass

    def save(self):
        with self.lock:
            if not self._dirty:
                return
            text = json.dumps(self.data, ensure_ascii=False, indent=1)
            self._dirty = False
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _saver(self):
        while True:
            time.sleep(5)
            self.save()

    # ------------------------------------------------------------------ bodies
    def canonical_body(self, name):
        """The usual spelling of a body ('Microtech' -> 'microTech'), or the name as given."""
        if not name:
            return name
        for known in self.data["bodies"]:
            if known.lower() == name.lower():
                return known
        return name

    def learn_body(self, name, planet=None, system=None):
        with self.lock:
            name = self.canonical_body(name)
            planet = self.canonical_body(planet)
            entry = self.data["bodies"].setdefault(name, {})
            if planet and entry.get("planet") != planet:
                entry["planet"] = planet
                self._dirty = True
            if system and entry.get("system") != system:
                entry["system"] = system
                self._dirty = True

    def planet_of(self, body):
        if not body:
            return None
        m = re.match(r"([A-Z]{3})-L\d", body)
        if m and m.group(1) in LAGRANGE:
            return LAGRANGE[m.group(1)]
        return self.data["bodies"].get(self.canonical_body(body), {}).get("planet") or body

    def system_of_body(self, body):
        return self.data["bodies"].get(self.canonical_body(body), {}).get("system")

    # ------------------------------------------------------------------ places
    def _find_place(self, name):
        """The stored name for a place name or one of its aliases."""
        if name in self.data["places"]:
            return name
        low = name.lower()
        for key, p in self.data["places"].items():
            if key.lower() == low or low in (a.lower() for a in p.get("aliases", [])):
                return key
        return None

    def learn_place(self, name, body=None, system=None, source="log"):
        name = (name or "").strip()
        if not name or name.lower().endswith(" system"):
            return None
        with self.lock:
            key = self._find_place(name)
            if key is None:
                key = name
                self.data["places"][key] = {"body": None, "system": None, "spots": [], "aliases": []}
                self._dirty = True
            p = self.data["places"][key]
            body = self.canonical_body(body)
            if body and not p.get("body"):
                p["body"] = body
                self._dirty = True
            system = system or (self.system_of_body(body) if body else None)
            if system and not p.get("system"):
                p["system"] = system
                self._dirty = True
            if source == "telemetry" and not p.get("visited"):
                p["visited"] = True
                self._dirty = True
            return key

    def add_spot(self, name, body, pos):
        """Ties a position (relative to body, in metres) to a place. If another place already has a spot there,
        the new name becomes that place's alias, so one place never has two names."""
        body = self.canonical_body(body)
        with self.lock:
            here = self.name_at(body, pos)
            if here and here != self._find_place(name):
                p = self.data["places"][here]
                if name.lower() != here.lower() and name not in p["aliases"]:
                    p["aliases"].append(name)
                    self._dirty = True
                return here
            key = self.learn_place(name, body)
            if key is None:
                return None
            spots = self.data["places"][key]["spots"]
            if not any(s["body"] == body and math.dist(s["pos"], pos) < SAME_SPOT_M for s in spots):
                spots.append({"body": body, "pos": [round(v, 1) for v in pos]})
                del spots[:-MAX_SPOTS]
                self._dirty = True
            return key

    def name_at(self, body, pos):
        """The place at this position, if one has been learned."""
        body = self.canonical_body(body)
        best = None
        with self.lock:
            for key, p in self.data["places"].items():
                for s in p["spots"]:
                    if s["body"] == body:
                        d = math.dist(s["pos"], pos)
                        if d < SAME_SPOT_M and (best is None or d < best[0]):
                            best = (d, key)
        return best[1] if best else None

    # ------------------------------------------------------------------ telemetry
    def learn_location(self, hierarchy, ts=None):
        """hierarchy: ['Stanton System', 'Stanton', 'ArcCorp', 'Baijini Point', ...] from telemetry."""
        parts = [p for p in hierarchy if p]
        with self.lock:
            self.here.update({"place": None, "body": None, "system": None, "ts": ts or time.time()})
            if not parts:
                return
            system = system_name(parts[0])
            self.here["system"] = system
            # the deepest part that is a known body (planet, moon or Lagrange point); the next part is the place
            body_index = None
            for i, part in enumerate(parts):
                if i >= 2 and (self.canonical_body(part) in self.data["bodies"] or re.match(r"[A-Z]{3}-L\d", part)):
                    body_index = i
            ship = self.here.get("ship")
            guessed = False
            if body_index is None and len(parts) >= 4 and parts[2] != ship:
                body_index, guessed = 2, True   # a body not seen in Game.log yet (e.g. in Pyro)
            if body_index is None:
                return
            body = self.canonical_body(parts[body_index])
            self.here["body"] = body
            if not guessed and not re.match(r"[A-Z]{3}-L\d", body):
                self.learn_body(body, self.planet_of(body), system)
            if body_index + 1 < len(parts) and parts[body_index + 1] != ship:
                self.here["place"] = self.learn_place(parts[body_index + 1], body, system, source="telemetry")

    def learn_ship(self, name):
        if not name:
            return
        with self.lock:
            self.here["ship"] = name
            if name not in self.data["ships"]:
                self.data["ships"][name] = {"first_seen": int(time.time())}
                self._dirty = True

    def set_player(self, name):
        self.here["player"] = name or None

    def current_place(self, max_age=15):
        """(place, body) where the player is now, if telemetry said so recently."""
        with self.lock:
            if self.here["place"] and time.time() - self.here["ts"] <= max_age:
                return self.here["place"], self.here["body"]
        return None, None

    # ------------------------------------------------------------------ contracts
    def learn_title(self, title, generator=None):
        title = (title or "").strip()
        if not title:
            return
        with self.lock:
            t = self.data["titles"].setdefault(title, {"company": None, "count": 0})
            if generator and not t["company"]:
                t["company"] = company_name(generator)
            t["count"] += 1
            self._dirty = True

    def learn_commodity(self, name):
        name = (name or "").strip()
        if name:
            with self.lock:
                self.data["commodities"][name] = self.data["commodities"].get(name, 0) + 1
                self._dirty = True

    def mark_scanned(self, file_name):
        with self.lock:
            if file_name not in self.data["scanned_logs"]:
                self.data["scanned_logs"].append(file_name)
                self._dirty = True

    def was_scanned(self, file_name):
        with self.lock:
            return file_name in self.data["scanned_logs"]

    # ------------------------------------------------------------------ for the planner
    def label(self, place):
        """'Baijini Point (ArcCorp)': the planner's way of writing a place."""
        p = self.data["places"].get(place) or {}
        body = p.get("body")
        return f"{place} ({body})" if body and body != place else place

    def export(self):
        with self.lock:
            places = []
            for name, p in self.data["places"].items():
                body = p.get("body")
                places.append({"name": self.label(name), "place": name, "body": body,
                               "planet": self.planet_of(body), "system": p.get("system") or self.system_of_body(body),
                               "visited": bool(p.get("visited")), "aliases": p.get("aliases", [])})
            known = {p["place"].lower() for p in places} | {a.lower() for p in places for a in p["aliases"]}
            for name, body, system in STARTER_PLACES:
                if name.lower() not in known:
                    places.append({"name": f"{name} ({body})", "place": name, "body": body,
                                   "planet": self.planet_of(body), "system": system, "visited": False, "aliases": []})
            ships = {name: None for name in self.data["ships"]}
            starter = dict(STARTER_SHIPS)
            for name in ships:
                ships[name] = starter.get(name) or next((scu for s, scu in STARTER_SHIPS
                                                         if s.split(" ", 1)[-1].lower() in name.lower()), None)
            for name, scu in STARTER_SHIPS:
                ships.setdefault(name, scu)
            here = dict(self.here)
            here["label"] = self.label(here["place"]) if here["place"] else None
            return {
                "places": sorted(places, key=lambda p: (p["system"] or "~", p["planet"] or "~", p["name"])),
                "ships": [{"name": n, "scu": s, "flown": n in self.data["ships"]} for n, s in ships.items()],
                "titles": [{"title": k, "company": v.get("company"), "count": v.get("count", 0)}
                           for k, v in sorted(self.data["titles"].items(), key=lambda kv: -kv[1].get("count", 0))],
                "commodities": sorted(self.data["commodities"]),
                "here": here,
            }
