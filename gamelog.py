"""Optional: reads contract details from Star Citizen's own Game.log.

The telemetry API only gives the contract's top objective (usually the drop-off). When a contract is accepted,
the game writes to Game.log:
  * the contract's title, company and internal name
  * one marker per pick-up and drop-off: the parent body's entity id and a position relative to that body
  * "New Objective" notices: "Deliver 0/974 SCU of Hydrogen to Port Tressler", "Collect X From Y"
  * the bodies' names when they load ("Planet 'OOC_Stanton_3_ArcCorp' (entity N)")
  * when an objective is completed, and when a contract ends

From that, pick-up and drop-off points get names. A position that a notice names is learned directly. When a
pick-up or drop-off is completed, the place telemetry says you are at is tied to that position (see knowledge.py).
Old logs in logbackups/ are read once, to learn the places and titles in them.

This reads a local log file that the game writes anyway. It only reads it, and only when the player turns the
option on. Game.log is not one of the interfaces RSI designates for third-party tools; see README.
"""
import calendar
import glob
import math
import os
import re
import string
import threading
import time

from knowledge import company_name

# Bodies whose radius (km) and orbital station are known. Moons have no orbital station.
BODIES = {
    "Hurston": (1000, "Everus Harbor"),
    "Crusader": (7450, "Seraphim Station"),
    "ArcCorp": (800, "Baijini Point"),
    "microTech": (1000, "Port Tressler"),   # the log writes "Microtech"; names are compared ignoring case
}
ORBIT_MARGIN_KM = 40   # more than this above the surface counts as "in orbit"
LIVE_WINDOW_S = 60     # only lines this fresh are tied to where telemetry says you are now

RE_TIME = re.compile(r"^<(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)")
RE_PLANET = re.compile(r"Planet '([^']+)' \(entity (\d+)\)")
RE_ACCEPTED = re.compile(r'Added notification "Contract Accepted:\s+(.+?)\s*: "\s.*?MissionId: \[([0-9a-f-]{36})\]')
RE_JOIN_PU = re.compile(r"\{Join PU\}")
RE_TO_MENU = re.compile(r"CSessionManager::RequestFrontEnd\] Started")
RE_AWARDED = re.compile(r'Added notification "Awarded ([\d,.\s]+) aUEC')
RE_COMPLETE = re.compile(r'Added notification "Contract Complete:.*?MissionId: \[([0-9a-f-]{36})\]')
RE_ENDED = re.compile(r"<MissionEnded> Received MissionEnded push message for: mission_id ([0-9a-f-]{36})")
RE_MARKER = re.compile(r"CreateMarker> Creating objective marker: missionId \[([0-9a-f-]{36})\], "
                       r"generator name \[([^\]]*)\], contract \[([^\]]*)\], contractDefinitionId\[([^\]]*)\], "
                       r"objectiveId \[([^\]]*)\].*?"
                       r"zoneHostId \[(\d+)\], position \[x: (-?[\d.]+), y: (-?[\d.]+), z: (-?[\d.]+)\]")
RE_NEW_OBJECTIVE = re.compile(r'Added notification "New Objective: (.+?): "\s.*?MissionId: \[([0-9a-f-]{36})\]'
                              r"(?:, ObjectiveId: \[([^\]]*)\])?")
RE_UPSERT = re.compile(r"ObjectiveUpserted push message for: mission_id ([0-9a-f-]{36}) - objective_id (\S+) - "
                       r"state MISSION_OBJECTIVE_STATE_(\w+)")
RE_DELIVER = re.compile(r"Deliver (\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?) SCU of (.+?) to (.+)$", re.I)
RE_COLLECT = re.compile(r"Collect (.+?) From (.+)$", re.I)
RE_DELIVER_ITEM = re.compile(r"Deliver (.+?) To (.+)$")
RE_GO_TO = re.compile(r"^Go to (?:the )?(.+)$", re.I)   # retrievals start with "Go to Constellation wreck site"
RE_ON_BODY = re.compile(r"^(.+?) (?:on|above|orbiting) ([A-Z][\w' -]+)$")   # "Seraphim Station above Crusader"


DELIVERY_WORDS = ("courier", "recoveritem", "retriev", "delivery", "deliver")


def is_cargo_mission(generator, contract, texts=(), objective_ids=(), for_learning=False):
    """Whether a contract is cargo work that N.I.X. Logistics plans: hauling, courier, delivery or retrieval.

    Decided by what the contract is, not by a list of companies, so new kinds work by themselves:
    - a giver named '..._Hauling' (Covalex, Ling Family, Red Wind, ...) or a courier giver,
    - a contract named 'HaulCargo_...',
    - an objective 'Deliver 0/974 SCU of Hydrogen to ...',
    - a giver or contract named for courier, delivery or retrieval work ('FTL_RecoverItem_...'),
    - any contract with both a pick-up and a drop-off objective, such as deliveries of 1 SCU containers.
    Bounties, patrols, story and investigation missions have neither and stay out.
    for_learning: only hauling and courier work, whose places are stations and outposts. Deliveries and
    retrievals name wrecks and other temporary sites, which must not become places."""
    gen, kind = (generator or "").lower(), (contract or "").lower()
    if "hauling" in gen or gen.startswith("ftl_courier") or kind.startswith("haulcargo"):
        return True
    if any(RE_DELIVER.match(t or "") for t in texts):
        return True
    if for_learning:
        return False
    if any(w in gen or w in kind for w in DELIVERY_WORDS):
        return True
    ids = [o for o in objective_ids if o]
    return any(o.startswith("pickup") for o in ids) and any(o.startswith("dropoff") for o in ids)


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


def parse_ooc(internal):
    """'OOC_Stanton_1a_Ariel' -> ('Ariel', 'Stanton', '1a'); other names -> (name, None, None)."""
    parts = internal.split("_")
    if len(parts) >= 4 and parts[0] == "OOC":
        return parts[-1], parts[1], parts[2]
    return internal, None, None


def body_name(internal):
    return parse_ooc(internal)[0]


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


def scu_number(text):
    """'974' -> 974, '0.25' -> 0.25."""
    x = float(text)
    return int(x) if x == int(x) else x


def split_place(text):
    """'Covalex Distribution Center SNDCN on Hurston' -> ('Covalex Distribution Center SNDCN', 'Hurston');
    'Seraphim Station above Crusader' -> ('Seraphim Station', 'Crusader')."""
    m = RE_ON_BODY.match(text.strip())
    return (m.group(1).strip(), m.group(2).strip()) if m else (text.strip(), None)


def line_time(line):
    m = RE_TIME.match(line)
    return calendar.timegm(tuple(int(v) for v in m.groups()) + (0, 0, 0)) if m else None


def pretty_contract(internal):
    """'HaulCargo_SingleToMulti2_Gas_Hydrogen_Stanton_BulkGrade' -> 'Hydrogen · SingleToMulti2 · Bulk'."""
    parts = (internal or "").split("_")
    if not parts or parts[0] != "HaulCargo":
        return internal or "Contract"
    grade = next((p.replace("Grade", "") for p in parts if p.endswith("Grade") or p.startswith(("Small", "Supply"))), "")
    words = [p for p in parts[2:] if not p.endswith("Grade") and not re.match(r"^(Stanton|Pyro|Nyx)\d*$", p)]
    return " · ".join(x for x in (" ".join(words[-1:]), parts[1], grade) if x)


def commodity_hint(internal):
    """The cargo named in the internal contract name, for contracts whose log has no "New Objective" notices:
    'HaulCargo_Multi3ToSingle_Waste_Waste_Stanton_BulkGrade' -> 'Waste',
    'HaulCargo_AToB_Processed_ProcessedFood_Stanton_BulkGrade' -> 'Processed Food'. Mixed or abbreviated -> None."""
    parts = (internal or "").split("_")
    if len(parts) < 5 or parts[0] != "HaulCargo" or parts[2] in ("Interstellar",) or parts[3] in ("Mixed",):
        return None
    if re.match(r"^(Stanton|Pyro|Nyx)\d*$", parts[2]):
        return None
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", parts[3])


class LogState:
    """What one Game.log says about bodies and missions."""

    def __init__(self):
        self.started = None         # when you last joined the universe (or the log began): the game session
        self.bodies = {}            # entity id -> body name
        self.missions = {}          # mission id -> record (see _mission)
        self.order = 0
        self.last_ended = None      # (mission id, time): the payout notice that follows names no mission

    def mission(self, mission_id):
        if mission_id not in self.missions:
            self.order += 1
            self.missions[mission_id] = {
                "title": None, "ended": False, "order": self.order, "definition": None, "generator": None,
                "contract": None, "objectives": set(), "markers": {}, "texts": {}, "done": set(), "ts": None,
                "completed": False, "ended_ts": None, "awarded": None, "lost": False,
                "activity": set()}   # pick-up / drop-off objectives the game has reported loading or unloading at
        return self.missions[mission_id]


class GameLogWatcher(threading.Thread):
    """Follows Game.log: contract titles, pick-up and drop-off points, and what has been completed."""

    def __init__(self, path=None, knowledge=None):
        super().__init__(daemon=True)
        self.path = path or find_game_log()
        self.knowledge = knowledge
        self.lock = threading.Lock()
        self.state = LogState()
        self.stop_event = threading.Event()

    # ------------------------------------------------------------------ reading
    def run(self):
        try:
            self._backfill()
        except Exception:   # an odd old log must never stop the live reading
            pass
        position, size_seen, first_line = 0, 0, None
        while not self.stop_event.is_set():
            if not self.path or not os.path.isfile(self.path):
                self.path = self.path if self.path and os.path.isfile(self.path) else find_game_log()
                self.stop_event.wait(10)
                continue
            try:
                size = os.path.getsize(self.path)
                with open(self.path, encoding="utf-8", errors="replace") as f:
                    head = f.readline()
                if size < size_seen or (first_line is not None and head != first_line):
                    position = 0              # the game started again and wrote a new log
                    with self.lock:
                        self.state = LogState()
                first_line = head
                with self.lock:
                    if self.state.started is None and position == 0:
                        self.state.started = line_time(head)
                size_seen = size
                if size > position:
                    with open(self.path, encoding="utf-8", errors="replace") as f:
                        f.seek(position)
                        for line in f:
                            self._parse(line, self.state, live=True)
                        position = f.tell()
            except OSError:
                pass
            self.stop_event.wait(2)

    def _backfill(self):
        """Reads each old log in logbackups/ once, to learn places, bodies, titles and commodities."""
        if not self.knowledge or not self.path:
            return
        folder = os.path.join(os.path.dirname(self.path), "logbackups")
        for path in sorted(glob.glob(os.path.join(folder, "*.log")), key=os.path.getmtime):
            if self.stop_event.is_set():
                return
            name = os.path.basename(path)
            if self.knowledge.was_scanned(name):
                continue
            state = LogState()
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        self._parse(line, state, live=False)
            except OSError:
                continue
            self.knowledge.mark_scanned(name)

    def _parse(self, line, st, live):
        k = self.knowledge
        if "{Join PU}" in line or "RequestFrontEnd] Started" in line or \
                ("<Channel Disconnected>" in line and "eCVS_InGame" in line):
            # Disconnected (e.g. "Remote Disconnect - player inactive" after the AFK timer), back to the menu,
            # or into the universe again: the game drops your contracts
            ts = line_time(line)
            reason = re.search(r'reason="([^"]+)"', line)
            with self.lock:
                for m in st.missions.values():
                    if not m["ended"]:
                        m.update({"ended": True, "lost": True, "ended_ts": ts,
                                  "lost_reason": reason.group(1) if reason else None})
                if "{Join PU}" in line and ts is not None:
                    st.started = ts
            return
        if "Planet '" in line:
            m = RE_PLANET.search(line)
            if m:
                name, system, index = parse_ooc(m.group(1))
                with self.lock:
                    st.bodies[m.group(2)] = name
                    if index:
                        st.bodies.setdefault("ooc:" + index, name)
                if k and system:
                    planet = st.bodies.get("ooc:" + re.sub(r"[a-z]$", "", index)) if index and index[-1].isalpha() else name
                    k.learn_body(name, planet if planet else None, system)
        elif "Contract Accepted" in line and "Added notification" in line:
            m = RE_ACCEPTED.search(line)
            if m:
                with self.lock:
                    mission = st.mission(m.group(2))
                    mission["title"] = m.group(1).strip()
                    mission["ts"] = line_time(line)
                if k:
                    k.learn_title(mission["title"], mission["generator"])
        elif "New Objective:" in line and "Added notification" in line:
            m = RE_NEW_OBJECTIVE.search(line)
            if m:
                text, mission_id, objective_id = m.group(1).strip(), m.group(2), m.group(3) or ""
                with self.lock:
                    mission = st.mission(mission_id)
                    mission["objectives"].add(normalise_objective(text))
                    mission["texts"][objective_id or text] = text
                self._learn_from_text(st, mission, objective_id, text)
        elif "ObjectiveUpserted" in line:
            m = RE_UPSERT.search(line)
            if m and m.group(3) == "INPROGRESS":   # cargo is being loaded or unloaded for this objective
                with self.lock:
                    st.mission(m.group(1))["activity"].add(m.group(2))
            if m and m.group(3) == "COMPLETED":
                with self.lock:
                    mission = st.mission(m.group(1))
                    mission["done"].add(m.group(2))
                    marker = mission["markers"].get(m.group(2))
                if live and k and marker:
                    ts = line_time(line)
                    if ts is None or abs(time.time() - ts) <= LIVE_WINDOW_S:
                        self._learn_presence(st, marker)
        elif "Contract Complete:" in line and "Added notification" in line:
            m = RE_COMPLETE.search(line)
            if m:
                with self.lock:
                    st.mission(m.group(1))["completed"] = True
        elif "Awarded" in line and "Added notification" in line:
            m = RE_AWARDED.search(line)
            ts = line_time(line)
            if m and st.last_ended and ts is not None and ts - st.last_ended[1] <= 10:
                with self.lock:   # "Awarded N aUEC" comes right after the contract that paid it ends
                    mission = st.mission(st.last_ended[0])
                    mission["awarded"] = int(re.sub(r"\D", "", m.group(1)) or 0)
                    mission["completed"] = True
                st.last_ended = None
        elif "<MissionEnded>" in line:   # completed, failed or abandoned
            m = RE_ENDED.search(line)
            if m:
                with self.lock:
                    mission = st.mission(m.group(1))
                    mission["ended"] = True
                    mission["ended_ts"] = line_time(line)
                    st.last_ended = (m.group(1), mission["ended_ts"] or 0)
        elif "CreateMarker>" in line and "objectiveId [" in line:
            m = RE_MARKER.search(line)
            if m:
                pos = tuple(float(v) for v in m.group(7, 8, 9))
                with self.lock:
                    mission = st.mission(m.group(1))
                    if mission["lost"]:   # the game brought it back: it was not dropped after all
                        mission.update({"ended": False, "lost": False, "ended_ts": None})
                    mission["generator"], mission["contract"] = m.group(2), m.group(3)
                    mission["definition"] = m.group(4) or None
                    if mission["ts"] is None:
                        mission["ts"] = line_time(line)
                    text = None
                    if m.group(5).startswith(("pickup", "dropoff")):   # other steps ("go to the wreck site"):
                        mission["markers"][m.group(5)] = (m.group(6), pos)   # only the giver above is kept
                        text = mission["texts"].get(m.group(5))
                if text:   # the notice came first
                    self._learn_from_text(st, mission, m.group(5), text)

    def _body(self, st, host):
        with self.lock:
            name = st.bodies.get(host)
        return self.knowledge.canonical_body(name) if (name and self.knowledge) else name

    def _learn_from_text(self, st, mission, objective_id, text):
        """'Deliver 0/974 SCU of Hydrogen to Port Tressler' names the drop-off's position."""
        k = self.knowledge
        if not k or (mission.get("generator") and
                     not is_cargo_mission(mission.get("generator"), mission.get("contract"), (text,), for_learning=True)):
            return   # only hauling and courier contracts: other missions name wrecks, rooms and event sites
        place = None
        d = RE_DELIVER.match(text)
        if d:
            k.learn_commodity(d.group(3))
            place = d.group(4)
        else:
            # courier pick-ups name a place ("From Covalex Distribution Center SNDCN on Hurston"); their drop-offs
            # often name a room inside one ("To Security Compound"), so those are not learned
            c = RE_COLLECT.match(text)
            if c:
                place = c.group(2)
        if not place or place.strip().lower().endswith(" system") or not place.strip()[:1].isupper():
            return
        name, body_in_text = split_place(place)
        marker = mission["markers"].get(objective_id)
        if marker:
            body = self._body(st, marker[0])
            if body:
                k.add_spot(name, body, marker[1])
                return
        k.learn_place(name, body_in_text)

    def _learn_presence(self, st, marker):
        """A pick-up or drop-off was completed: the place you are at is that objective's place."""
        place, place_body = self.knowledge.current_place()
        body = self._body(st, marker[0])
        if not place or not body:
            return
        k = self.knowledge
        if place_body and k.canonical_body(place_body) != body and k.planet_of(place_body) != body:
            return   # you are somewhere else than the objective (e.g. the station above a surface pick-up)
        if k.name_at(body, marker[1]) is None:
            k.add_spot(place, body, marker[1])

    # ------------------------------------------------------------------ for the N.I.X. Economy window
    def _named_place(self, text):
        """(label, known) for a place the game names in words, e.g. 'Seraphim Station above Crusader'."""
        name, body = split_place(text)
        if self.knowledge:
            found = self.knowledge._find_place(name)
            if found:
                return self.knowledge.label(found), True
        return (f"{name} ({body})" if body else name), False

    def _place_of(self, st, marker):
        """(label, known): 'Port Tressler (microTech)' when learned, else a description of where it is."""
        host, pos = marker
        body = self._body(st, host)
        if not body:
            return None, False
        if self.knowledge:
            name = self.knowledge.name_at(body, pos)
            if name:
                return self.knowledge.label(name), True
        kind, station, body = describe(body, math.dist((0, 0, 0), pos) / 1000)
        if kind == "station":
            return f"{station} ({body})", True
        return (f"{body} (surface)" if kind == "surface" else f"near {body}"), False

    def pickups_for(self, title, objective=None, contract_id=None):
        """Pick-up places for the tracked contract: a list of (kind, station, body).

        Several open contracts can share a title (and bugged ones may never end), so the best match wins:
        the same objective text (ignoring progress) > the same contract definition id > the same title.
        Among equal matches the newest contract wins."""
        wanted = normalise_objective(objective)
        st = self.state
        with self.lock:
            best = None
            for mission_id, m in st.missions.items():
                if m["ended"] or not any(o.startswith("pickup") for o in m["markers"]):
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
            mission = st.missions[best[1]]
            markers = [v for o, v in mission["markers"].items() if o.startswith("pickup")]
            collect = [mission["texts"][o] for o in mission["texts"] if o.startswith("pickup")]
        result = []
        for host, pos in markers:
            body = self._body(st, host)
            if not body:
                continue
            name = self.knowledge.name_at(body, pos) if self.knowledge else None
            place = ("station", name, body) if name else describe(body, math.dist((0, 0, 0), pos) / 1000)
            if place not in result:
                result.append(place)
        if not result:   # a marker inside a station names no body: use the words, "Collect ... From Seraphim Station above Crusader"
            for text in collect:
                c = RE_COLLECT.match(text)
                if c:
                    name, body = split_place(c.group(2))
                    found = self.knowledge._find_place(name) if self.knowledge else None
                    place = ("station", found or name, body)
                    if place not in result:
                        result.append(place)
        return result

    def note_tracked(self, contract_id, objective):
        """Telemetry's top objective of the tracked contract fills in a drop-off the log didn't announce."""
        if not contract_id or not objective or not RE_DELIVER.match(objective):
            return
        st = self.state
        with self.lock:
            candidates = [m for m in st.missions.values() if m["definition"] == contract_id and not m["ended"]]
            if not candidates:
                return
            mission = max(candidates, key=lambda m: m["order"])
            norm = normalise_objective(objective)
            if norm in mission["objectives"]:
                return
            mission["objectives"].add(norm)
            mission["texts"]["telemetry:" + norm] = objective

    # ------------------------------------------------------------------ for N.I.X. Logistics
    def session_started(self):
        """When the running game session began (first line of Game.log), or None."""
        with self.lock:
            return self.state.started

    def ended_missions(self):
        """Contracts that ended in the game this session: {mission id: {"how": "completed" | "ended", "awarded": aUEC}}.
        A handed-in contract is followed by "Awarded N aUEC" (older builds: "Contract Complete"); an abandoned or
        failed one only ends. A just-ended contract waits a few seconds for its payout notice."""
        now = time.time()
        with self.lock:
            return {mid: {"how": "completed" if m["completed"] else ("lost" if m["lost"] else "ended"),
                          "awarded": m["awarded"], "reason": m.get("lost_reason")}
                    for mid, m in self.state.missions.items()
                    if m["ended"] and (m["completed"] or m["ended_ts"] is None or now - m["ended_ts"] > 15)}

    def cargo_progress(self):
        """What the game says about each contract's cargo: {mission id: {"pickup": state, "dropoff": state}}, where
        state is "none" (nothing loaded/unloaded yet), "partial" (started, not finished) or "done" (all of it).
        The game doesn't log amounts, only that loading or unloading happened and when an objective is finished."""
        out = {}
        with self.lock:
            for mid, m in self.state.missions.items():
                if m["ended"] and not m["completed"]:
                    continue
                entry = {}
                for kind in ("pickup", "dropoff"):
                    ids = {o for o in m["markers"] if o.startswith(kind)} | \
                          {o for o in m["activity"] | m["done"] if o.startswith(kind)}
                    if not ids:
                        continue
                    if ids <= m["done"]:
                        entry[kind] = "done"
                    elif (m["activity"] | m["done"]) & ids:
                        entry[kind] = "partial"
                    else:
                        entry[kind] = "none"
                if entry:
                    out[mid] = entry
        return out

    def contracts(self):
        """Open contracts with their pick-ups and drop-offs, newest first, for the planner.

        Every open contract is listed, because all of them use one of the game's 10 contract slots, but only
        hauling, courier and delivery contracts have "cargo": True. The planner offers only those."""
        st = self.state
        out = []
        with self.lock:
            missions = [(mid, dict(m, markers=dict(m["markers"]), texts=dict(m["texts"]), done=set(m["done"])))
                        for mid, m in st.missions.items()
                        if not m["ended"] and (m["markers"] or m["texts"] or m["generator"])]
        for mission_id, m in sorted(missions, key=lambda kv: -kv[1]["order"]):
            pickups, drops = [], []

            def pickup_place(objective_id):
                """Where a pick-up is: from its marker, or from the objective's words ("Collect Medical Supplies
                From Seraphim Station above Crusader") when the marker sits inside a station and names no body."""
                marker = m["markers"].get(objective_id)
                label, known = self._place_of(st, marker) if marker else (None, False)
                if known:
                    return label, known
                c = RE_COLLECT.match(m["texts"].get(objective_id, ""))
                if c:
                    named, named_known = self._named_place(c.group(2))
                    if named_known:
                        return named, True
                    # an unknown site, e.g. a wreck: its name, with the planet or moon the marker is on
                    body = self._body(st, marker[0]) if marker else None
                    name = split_place(c.group(2))[0]
                    return (f"{name} ({body})" if body and "(" not in named else named), False
                return label, known

            pickup_ids = sorted({o for o in list(m["markers"]) + list(m["texts"]) if o.startswith("pickup")})

            def source_of(objective_id):
                """The pick-up for drop-off number i is pick-up number i (the game numbers them in pairs);
                pick-ups without a place of their own share the first one's place."""
                twin = "pickup_" + objective_id[len("dropoff_"):] if objective_id.startswith("dropoff_") else None
                for o in ([twin] if twin else []) + pickup_ids:
                    label = pickup_place(o)[0] if o in pickup_ids else None
                    if label:
                        return label
                return None

            for objective_id in pickup_ids:
                label, known = pickup_place(objective_id)
                if label and all(p["place"] != label for p in pickups):
                    pickups.append({"place": label, "known": known, "done": objective_id in m["done"]})
            if not pickup_ids:
                # a retrieval names its pick-up and drop-off only when you reach the site; until then the
                # "Go to Cutlass wreck site" step is where the cargo is
                for key, text in sorted(m["texts"].items()):
                    g = RE_GO_TO.match(text or "")
                    if g and not key.startswith(("pickup", "dropoff")):
                        name = split_place(g.group(1).strip())[0]
                        if all(p["place"] != name for p in pickups):
                            pickups.append({"place": name, "known": False, "done": False})
            seen_texts = set()
            for key, text in sorted(m["texts"].items()):
                norm = normalise_objective(text)
                if norm in seen_texts:
                    continue
                seen_texts.add(norm)
                d = RE_DELIVER.match(text)
                c = RE_DELIVER_ITEM.match(text) if not d else None
                if not d and not c:
                    continue
                place = (d or c).group(4 if d else 2).strip()
                known = True
                if place.lower().endswith(" system") and key in m["markers"]:
                    label, known = self._place_of(st, m["markers"][key])
                    place = label or place
                elif self.knowledge:
                    name, body = split_place(place)
                    found = self.knowledge._find_place(name)
                    if found:
                        place = self.knowledge.label(found)
                    else:
                        marker = m["markers"].get(key)
                        body = body or (self._body(st, marker[0]) if marker else None)
                        place, known = (f"{name} ({body})" if body else name), False
                drops.append({"place": place, "known": known, "commodity": d.group(3) if d else c.group(1),
                              "scu": scu_number(d.group(2)) if d else None,
                              "delivered": scu_number(d.group(1)) if d else None,
                              "done": key in m["done"], "from": source_of(key)})
            if not drops:   # no notices: name the drop-off points from their markers
                for objective_id, marker in sorted(m["markers"].items()):
                    if objective_id.startswith("dropoff"):
                        label, known = self._place_of(st, marker)
                        if label:
                            drops.append({"place": label, "known": known, "commodity": None, "scu": None,
                                          "delivered": None, "done": objective_id in m["done"],
                                          "from": source_of(objective_id)})
            hint = commodity_hint(m["contract"])
            for d in drops:
                if not d["commodity"]:
                    d["commodity"] = hint
            out.append({"id": mission_id,
                        "cargo": is_cargo_mission(m["generator"], m["contract"], m["texts"].values(),
                                                  list(m["markers"]) + list(m["texts"])),
                        "title": m["title"] or pretty_contract(m["contract"]),
                        "company": company_name(m["generator"]), "kind": m["contract"], "accepted": m["ts"],
                        "commodity": hint, "pickups": pickups, "drops": drops})
        return out

    def stop(self):
        self.stop_event.set()
