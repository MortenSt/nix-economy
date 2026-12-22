"""Optional: finds the pick-up point of a contract in Star Citizen's own Game.log.

The telemetry API only gives the contract's top objective (usually the drop-off). When a contract is accepted,
the game writes an objective marker for the pick-up to Game.log: the parent body's entity id and a position
relative to that body. The log also names each body when it loads ("Planet 'OOC_Stanton_3_ArcCorp' (entity N)").
From the body and the height above its surface, the pick-up can be named:
  * in orbit around one of Stanton's planets -> that planet's orbital station (e.g. Baijini Point)
  * on or near the surface                   -> "<body> (surface)"
  * a body without known data                -> "near <body>"

This reads a local log file that the game writes anyway. It only reads it, and only when the player turns the
option on. Game.log is not one of the interfaces RSI designates for third-party tools; see README.
"""
import math
import os
import re
import string
import threading
import time

# Bodies whose radius (km) and orbital station are known. Moons have no orbital station.
BODIES = {
    "Hurston": (1000, "Everus Harbor"),
    "Crusader": (7450, "Seraphim Station"),
    "ArcCorp": (800, "Baijini Point"),
    "microTech": (1000, "Port Tressler"),   # the log writes "Microtech"; names are compared ignoring case
}
ORBIT_MARGIN_KM = 40   # more than this above the surface counts as "in orbit"

RE_PLANET = re.compile(r"Planet '([^']+)' \(entity (\d+)\)")
RE_ACCEPTED = re.compile(r'Added notification "Contract Accepted:\s+(.+?): "\s.*?MissionId: \[([0-9a-f-]{36})\]')
RE_ENDED = re.compile(r"<MissionEnded> Received MissionEnded push message for: mission_id ([0-9a-f-]{36})")
RE_MARKER = re.compile(r"CreateMarker> Creating objective marker: missionId \[([0-9a-f-]{36})\].*?"
                       r"contractDefinitionId\[([^\]]*)\], objectiveId \[(pickup|dropoff)_[^\]]*\].*?"
                       r"zoneHostId \[(\d+)\], position \[x: (-?[\d.]+), y: (-?[\d.]+), z: (-?[\d.]+)\]")
RE_NEW_OBJECTIVE = re.compile(r'Added notification "New Objective: (.+?): "\s.*?MissionId: \[([0-9a-f-]{36})\]')


def normalise_objective(text):
    """'Deliver 0/2637 SCU of X to Y' and 'Deliver 24/2637 SCU of X to Y' are the same objective."""
    return re.sub(r"\d+\s*/\s*(\d+)", r"/\1", text or "").strip().lower()

LOG_TAIL = os.path.join("Roberts Space Industries", "StarCitizen", "LIVE", "Game.log")


def find_game_log():
    """Looks for Game.log in the usual install folders on every drive."""
    candidates = []
    for drive in string.ascii_uppercase:
        root = f"{drive}:\\"
        candidates += [os.path.join(root, "Program Files", LOG_TAIL), os.path.join(root, LOG_TAIL),
                       os.path.join(root, "Games", LOG_TAIL)]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def body_name(internal):
    """'OOC_Stanton_3_ArcCorp' -> 'ArcCorp', 'OOC_Stanton_2b_Daymar' -> 'Daymar'."""
    parts = internal.split("_")
    return parts[-1] if len(parts) >= 4 and parts[0] == "OOC" else internal


def describe(body, distance_km):
    """(kind, station, body): kind is 'station', 'surface' or 'near'."""
    name = next((k for k in BODIES if k.lower() == body.lower()), None)
    if not name:
        return "near", None, body
    radius, station = BODIES[name]
    body = name   # the usual spelling, e.g. "microTech" where the log writes "Microtech"
    if distance_km - radius > ORBIT_MARGIN_KM and station:
        return "station", station, body
    return "surface", None, body


class GameLogWatcher(threading.Thread):
    """Follows Game.log and remembers contract titles, bodies and pick-up markers."""

    def __init__(self, path=None):
        super().__init__(daemon=True)
        self.path = path or find_game_log()
        self.lock = threading.Lock()
        self.bodies = {}            # entity id -> body name
        self.missions = {}          # mission id -> {"title", "ended", "order", "definition", "objectives"}
        self.pickups = {}           # mission id -> list of (host id, distance km)
        self.order = 0
        self.stop_event = threading.Event()

    def run(self):
        position, size_seen = 0, 0
        while not self.stop_event.is_set():
            if not self.path or not os.path.isfile(self.path):
                self.path = self.path if self.path and os.path.isfile(self.path) else find_game_log()
                self.stop_event.wait(10)
                continue
            try:
                size = os.path.getsize(self.path)
                if size < size_seen:          # the game started again and wrote a new log
                    position = 0
                    with self.lock:
                        self.bodies.clear()
                        self.missions.clear()
                        self.pickups.clear()
                size_seen = size
                if size > position:
                    with open(self.path, encoding="utf-8", errors="replace") as f:
                        f.seek(position)
                        for line in f:
                            self._parse(line)
                        position = f.tell()
            except OSError:
                pass
            self.stop_event.wait(2)

    def _mission(self, mission_id):
        """The record for a mission, created on first sight (markers are logged before the 'accepted' notice)."""
        if mission_id not in self.missions:
            self.order += 1
            self.missions[mission_id] = {"title": None, "ended": False, "order": self.order,
                                         "definition": None, "objectives": set()}
        return self.missions[mission_id]

    def _parse(self, line):
        if "Planet '" in line:
            m = RE_PLANET.search(line)
            if m:
                with self.lock:
                    self.bodies[m.group(2)] = body_name(m.group(1))
        elif "Contract Accepted" in line and "Added notification" in line:
            m = RE_ACCEPTED.search(line)
            if m:
                with self.lock:
                    self._mission(m.group(2))["title"] = m.group(1).strip()
        elif "New Objective:" in line and "Added notification" in line:
            m = RE_NEW_OBJECTIVE.search(line)
            if m:
                with self.lock:
                    self._mission(m.group(2))["objectives"].add(normalise_objective(m.group(1)))
        elif "<MissionEnded>" in line:   # completed, failed or abandoned
            m = RE_ENDED.search(line)
            if m:
                with self.lock:
                    self._mission(m.group(1))["ended"] = True
        elif "CreateMarker>" in line and "objectiveId [" in line:
            m = RE_MARKER.search(line)
            if m:
                mission, definition, kind, host = m.group(1), m.group(2), m.group(3), m.group(4)
                with self.lock:
                    self._mission(mission)["definition"] = definition or None
                    if kind == "pickup":
                        distance = math.sqrt(sum(float(v) ** 2 for v in m.group(5, 6, 7))) / 1000
                        places = self.pickups.setdefault(mission, [])
                        if all(abs(d - distance) > 1 or h != host for h, d in places):
                            places.append((host, distance))

    def pickups_for(self, title, objective=None, contract_id=None):
        """Pick-up places for the tracked contract: a list of (kind, station, body).

        Several open contracts can share a title (and bugged ones may never end), so the best match wins:
        the same objective text (ignoring progress) > the same contract definition id > the same title.
        Among equal matches the newest contract wins."""
        wanted = normalise_objective(objective)
        with self.lock:
            best = None
            for mission_id, m in self.missions.items():
                if m["ended"] or mission_id not in self.pickups:
                    continue
                score = 0
                if wanted and wanted in m["objectives"]:
                    score = 3
                elif contract_id and m["definition"] == contract_id:
                    score = 2
                elif title and m["title"] == title.strip():
                    score = 1
                if score and (best is None or (score, m["order"]) > best[0]):
                    best = ((score, m["order"]), mission_id)
            if best is None:
                return []
            result = []
            for host, distance in self.pickups[best[1]]:
                body = self.bodies.get(host)
                if body:
                    place = describe(body, distance)
                    if place not in result:
                        result.append(place)
            return result

    def stop(self):
        self.stop_event.set()
