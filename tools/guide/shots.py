"""Screenshots for the player guide, with simulated data modelled on the 22-23 Dec 2026 play sessions.

Run by make_guide.py, never by hand: it runs in a throw-away copy of the program (NIX_GUIDE_APP), so the
simulated economy.db, config.json and other data files never touch the repository or a player's data.
"""
import os, sys, time, json, subprocess, traceback, datetime as dt
APP = os.environ["NIX_GUIDE_APP"]          # the throw-away copy made by make_guide.py
OUT = os.environ["NIX_GUIDE_IMG"]          # where the screenshots go
sys.path.insert(0, APP); sys.path.insert(0, os.path.join(APP, "gen")); os.chdir(APP)
os.makedirs(OUT, exist_ok=True)
for f in ("economy.db", "knowledge.json", "logistics.json", "config.json"):
    if os.path.exists(f): os.remove(f)
json.dump({"passphrase": "x", "language": "en", "geometry": "470x760+0+0", "read_game_log": False,
           "logistics": {"visible": False, "geometry": "480x1180+500+0", "always_on_top": True}},
          open("config.json", "w"))

from sc.game.telemetry.v1 import api_pb2 as A, types_pb2 as T
import economy_core
from economy_core import Database, Tracker

HUB = {"Seraphim": ["Stanton System", "Stanton", "Crusader", "Seraphim Station"],
       "Everus": ["Stanton System", "Stanton", "Hurston", "Everus Harbor"],
       "Tressler": ["Stanton System", "Stanton", "microTech", "Port Tressler"],
       "Baijini": ["Stanton System", "Stanton", "ArcCorp", "Baijini Point"],
       "space": ["Stanton System", "Stanton"]}
rev = [0]

def frame(bal, where, contract=None, ship="MISC Hull C", qt=0.86, seated=True):
    f = A.TelemetryStreamResponse()
    f.game.state = T.GAME_STATE_IN_GAME
    st = f.actor.state
    st.player_name = "Locin"; st.uec_balance = bal
    for name in HUB[where]:
        st.location.hierarchy.add().display_name = name
    st.locomotion = T.ACTOR_LOCOMOTION_STATE_SEATED if seated else T.ACTOR_LOCOMOTION_STATE_ON_FOOT
    if seated:
        st.seat_name = "Pilot"
        f.vehicle.state.name = ship
        f.vehicle.state.flight.instruments.quantum_fuel = qt
    if contract:
        rev[0] += 1
        tc = st.tracked_contract
        tc.revision = rev[0]
        d = tc.details
        d.contract_id = contract["id"]; d.title = contract["title"]; d.giver_name = "Covalex Independent Contractors"
        d.current_objective.text = contract["obj"]; d.objectives_completed = contract["done"]; d.objectives_total = 1
    return f

def run(tracker, start, events):
    """events: (minutes after start, balance, where, contract or None). Frames every 4 minutes in between keep the
    session going (a gap of 10 minutes would end it)."""
    prev = None
    for minute, bal, where, c in events:
        now = start + minute * 60
        if prev:
            t = prev[0] + 240
            while t < now - 5:
                tracker.frame(frame(*prev[1:]), now=t)
                t += 240
        tracker.frame(frame(bal, where, c), now=now)
        tracker.frame(frame(bal, where, c), now=now + 3)   # a second frame closes the 2 s grouping window
        prev = (now + 3, bal, where, c)

def C(cid, title, obj, done=0):
    return {"id": cid, "title": title, "obj": obj, "done": done}

# ---------------------------------------------------------------- earlier sessions (history page)
db = Database()
tr = Tracker(db, notify=lambda *a: None)
day1 = dt.datetime(2026, 12, 22, 7, 20).timestamp()
food = C("0c40417a", "Experienced Rank - Direct Large Cargo Haul", "Deliver 0/2637 SCU of Processed Food to Seraphim Station")
bal = 3_214_880
run(tr, day1, [
    (0, bal, "Baijini", None),
    (4, bal - 1_640, "Baijini", None),                                     # refuel
    (9, bal - 1_640, "Baijini", food),
    (52, bal - 1_640, "Seraphim", dict(food, obj="Deliver 2624/2637 SCU of Processed Food to Seraphim Station")),
    (54, bal - 1_640, "Seraphim", dict(food, done=1)),
    (55, bal - 1_640 + 188_500, "Seraphim", dict(food, done=1)),
    (58, bal - 1_640 + 188_500, "Seraphim", None),
    (63, bal - 1_640 + 188_500 + 13, "Tressler", None),
    (66, bal - 1_640 + 188_500 + 13 + 9, "Tressler", None),
    (90, bal - 1_640 + 188_500 + 22 - 12, "Tressler", None),
])
tr.end_session(day1 + 95 * 60)
bal = bal - 1_640 + 188_500 + 22 - 12
day1b = dt.datetime(2026, 12, 22, 15, 5).timestamp()
hyd = C("cc5f94cc", "Experienced Rank - Large Cargo Haul", "Deliver 0/974 SCU of Hydrogen to Port Tressler")
run(tr, day1b, [
    (0, bal, "Seraphim", hyd),
    (3, bal - 2_100, "Seraphim", hyd),                                     # repair
    (48, bal - 2_100, "Tressler", dict(hyd, obj="Deliver 960/974 SCU of Hydrogen to Port Tressler")),
    (61, bal - 2_100 + 39_500, "Tressler", None),                           # partial payout as the contract ends
    (64, bal - 2_100 + 39_500 + 13, "Tressler", None),
])
tr.end_session(day1b + 70 * 60)
start_bal = bal - 2_100 + 39_500 + 13
db.close() if hasattr(db, "close") else None

print("history seeded", flush=True)
if os.environ.get("ONLY_SEED"): sys.exit(0)
# ---------------------------------------------------------------- the app, with today's session played into it
import runpy
mod = runpy.run_path("nix_economy.pyw", run_name="nixtest")
App, tk = mod["App"], mod["tk"]
import logistics_ui
logistics_ui.GlobalHotkey.run = lambda self: self.ok.set()   # no Windows keyboard hook on the test screen
root = tk.Tk(); app = App(root)
app.reader.stop()

def shot(name, x0, y0, x1, y1):
    root.update(); time.sleep(0.4); root.update()
    path = os.path.join(OUT, name + ".png")
    if sys.platform == "win32":
        from PIL import ImageGrab
        ImageGrab.grab(bbox=(x0, y0, x1, y1), all_screens=True).save(path)
    else:
        subprocess.run(["import", "-window", "root", "-crop", f"{x1 - x0}x{y1 - y0}+{x0}+{y0}", path], check=True)

def geom(w):
    w.update_idletasks()
    return w.winfo_rootx(), w.winfo_rooty(), w.winfo_rootx() + w.winfo_width(), w.winfo_rooty() + w.winfo_height()

class FakeLog:
    """Stands in for Game.log with contracts like the ones accepted on 23 Dec."""
    def __init__(self): self.offered = []
    def contracts(self): return self.offered
    def ended_missions(self): return {}
    def session_started(self): return None
    def cargo_progress(self): return {}
    def pickups_for(self, title, objective=None, contract_id=None): return [("station", "Everus Harbor", "Hurston")]
    def note_tracked(self, *a): pass
    def stop(self): pass

def today():
    app.messages.put(("connection", ("connected", "")))
    now = time.time(); start = now - 2 * 3600 - 15 * 60
    small = C("5b0b", "Junior Rank - Direct Small Cargo Haul", "Deliver 0/22 SCU of Pressurized Ice to Seraphim Station")
    waste = C("210e", "Experienced Rank - Direct Large Cargo Haul", "Deliver 0/512 SCU of Waste to Everus Harbor")
    ice = C("56ef", "Experienced Rank - Direct Medium Cargo Haul", "Deliver 0/296 SCU of Pressurized Ice to Everus Harbor")
    hyd2 = C("91c7", "Experienced Rank - Direct Large Cargo Haul", "Deliver 0/2522 SCU of Hydrogen to Port Tressler")
    b = start_bal
    ev = [(0, b, "Tressler", None), (2, b - 1_850, "Tressler", None), (5, b - 1_850, "Tressler", small),
          (19, b - 1_850, "Seraphim", dict(small, done=1)), (20, b - 1_850 + 52_250, "Seraphim", dict(small, done=1)),
          (21, b - 1_850 + 52_250, "Seraphim", waste)]
    b2 = b - 1_850 + 52_250
    ev += [(33, b2, "Everus", dict(waste, done=1)), (34, b2 + 127_250, "Everus", dict(waste, done=1)),
           (35, b2 + 127_250, "Everus", ice), (36, b2 + 127_250, "Everus", dict(ice, done=1)),
           (36.5, b2 + 127_250 + 165_250, "Everus", dict(ice, done=1)), (37, b2 + 292_500, "Everus", None),
           (38, b2 + 292_500 + 13, "Everus", None), (52, b2 + 292_513 - 12, "Everus", None),
           (60, b2 + 292_501, "Seraphim", hyd2), (100, b2 + 292_501, "Tressler", dict(hyd2, obj="Deliver 1916/2522 SCU of Hydrogen to Port Tressler")),
           (101, b2 + 292_501 + 188_250, "Tressler", None), (104, b2 + 292_501 + 188_250 + 13, "Tressler", None)]
    b3 = b2 + 292_501 + 188_263
    proc = C("4020", "Experienced Rank - Direct Large Cargo Haul", "Deliver 0/1496 SCU of Processed Food to Seraphim Station")
    ev += [(110, b3, "Tressler", proc), (134, b3, "Everus", proc)]
    run(app.tracker, start, ev)
    # telemetry state now: sitting in the Hull C at Everus Harbor
    app.tracker.frame(frame(b3, "Everus", proc, qt=0.74), now=time.time())
    app.messages.put(("refresh", None))

def logistics_state():
    k = app.knowledge
    k.learn_ship("MISC Hull C")
    for n, b in [("Shubin Mining Facility SCD-1", "Daymar"), ("HDMS-Stanhope", "Microtech"), ("Sakura Sun Magnolia Workcenter", "microTech")]:
        k.learn_place(n, b)
    for tt in ["Experienced Rank - Direct Large Cargo Haul", "Junior Rank - Direct Small Cargo Haul", "Senior Rank - Large Cargo Haul",
               "Experienced Rank - Direct Medium Cargo Haul", "Rookie Rank - Direct Extra Small Cargo Haul"]:
        k.learn_title(tt, "Covalex_Hauling")
    for c in ["Processed Food", "Hydrogen", "Waste", "Pressurized Ice", "Tin", "Stims", "Agricultural Supplies"]:
        k.learn_commodity(c)
    k.here["ts"] = time.time() + 7200
    app.game_log = FakeLog()
    app.game_log.offered = [
        {"id": "ba9e46f6", "title": "Experienced Rank - Direct Large Cargo Haul", "company": "Covalex", "commodity": "Processed Food",
         "pickups": [{"place": "Baijini Point (ArcCorp)", "known": True, "done": False}],
         "drops": [{"place": "Seraphim Station (Crusader)", "known": True, "commodity": "Processed Food", "scu": 1922,
                    "delivered": 0, "done": False, "from": "Baijini Point (ArcCorp)"}]},
        {"id": "d2812f5f", "title": "Senior Rank - Large Cargo Haul", "company": "Covalex", "commodity": "Waste",
         "pickups": [{"place": "Port Tressler (microTech)", "known": True, "done": False},
                     {"place": "Seraphim Station (Crusader)", "known": True, "done": False},
                     {"place": "Baijini Point (ArcCorp)", "known": True, "done": False}],
         "drops": [{"place": "Everus Harbor (Hurston)", "known": True, "commodity": "Waste", "scu": 574, "delivered": 0,
                    "done": False, "from": "Port Tressler (microTech)"}]},
        {"id": "7f13aa02", "title": "Rookie Rank - Direct Extra Small Cargo Haul", "company": "Ling Family", "commodity": "Stims",
         "pickups": [{"place": "near Daymar", "known": False, "done": False}],
         "drops": [{"place": "Seraphim Station (Crusader)", "known": True, "commodity": "Stims", "scu": 8, "delivered": 0,
                    "done": False, "from": "near Daymar"}]},
        # not cargo: uses a contract slot, but is never offered to the planner
        {"id": "5c0ffee1", "cargo": False, "title": "Bounty Hunter - Low Risk Target", "company": "Bounty Hunters Guild",
         "commodity": None, "pickups": [], "drops": []},
    ]
    app.logistics.show()
    lg = app.logistics; L = lg.core; lg._sync()
    L.state["currentLocation"] = "Everus Harbor (Hurston)"
    L.state["sessionStartTS"] = int((time.time() - 2 * 3600 - 15 * 60) * 1000)
    line = lambda a, b, comm, n: ([{"location": a, "commodity": comm, "amount": n}], [{"location": b, "commodity": comm, "amount": n}])
    def add(name, price, a, b, comm, n, mid, up=0, down=0, status=None, awarded=None):
        p, d = line(a, b, comm, n)
        c = L.add_contract(name, price, p, d, mid)
        c["pickedUp"], c["droppedOff"] = up, down
        if status: c["feedback"]["status"] = status; c["endedAt"] = int(time.time() * 1000)
        if awarded is not None: c["awarded"] = awarded
        return c
    add("Junior Rank - Direct Small Cargo Haul", 52250, "Port Tressler (microTech)", "Seraphim Station (Crusader)", "Pressurized Ice", 22, "5b0b", 22, 22, "completed", 52250)
    add("Experienced Rank - Direct Large Cargo Haul", 127250, "Port Tressler (microTech)", "Everus Harbor (Hurston)", "Waste", 512, "210e", 512, 512, "completed", 127250)
    add("Experienced Rank - Direct Medium Cargo Haul", 165250, "Port Tressler (microTech)", "Everus Harbor (Hurston)", "Pressurized Ice", 296, "56ef", 296, 296, "completed", 165250)
    add("Experienced Rank - Direct Large Cargo Haul", 247750, "Seraphim Station (Crusader)", "Port Tressler (microTech)", "Hydrogen", 2522, "91c7", 2522, 2522, "completed", 188250)
    add("Junior Rank - Direct Medium Cargo Haul", 57750, "Everus Harbor (Hurston)", "Port Tressler (microTech)", "Tin", 88, "03f1", 0, 0, "abandoned")
    add("Experienced Rank - Direct Large Cargo Haul", 245500, "Everus Harbor (Hurston)", "Seraphim Station (Crusader)", "Processed Food", 1496, "4020", 0, 0)
    add("Experienced Rank - Direct Medium Cargo Haul", 162250, "Baijini Point (ArcCorp)", "Everus Harbor (Hurston)", "Pressurized Ice", 369, "4d22", 0, 0)
    add("Junior Rank - Direct Medium Cargo Haul", 61500, "Everus Harbor (Hurston)", "Port Tressler (microTech)", "Agricultural Supplies", 96, "6a1c", 0, 0)
    L.state["earnings"] = 52250 + 127250 + 165250 + 188250
    L.state["currentFuelSCU"] = round(0.74 * 21.9, 2)
    L.state["fuelRates"] = {"MISC Hull C|kama": 24.6}
    L.state["routeMemory"] = {"Everus Harbor (Hurston)_Seraphim Station (Crusader)": {"dist": 31.4, "count": 3},
                              "Port Tressler (microTech)_Seraphim Station (Crusader)": {"dist": 57.2, "count": 2}}
    L.state["calibratedRate"] = 24.6
    L.state["completedLegs"] = []
    for tm, a, loc, desc in [("08:07", "CONTRACT", "-", "Added Junior Rank - Direct Small Cargo Haul"), ("08:21", "LOADED", "-", "Junior Rank - Direct Small Cargo Haul: all 22 SCU (game)"),
                             ("08:29", "PAID", "-", "Junior Rank - Direct Small Cargo Haul: 52250 aUEC"), ("08:42", "PAID", "-", "Experienced Rank - Direct Large Cargo Haul: 127250 aUEC"),
                             ("08:43", "PAID", "-", "Experienced Rank - Direct Medium Cargo Haul: 165250 aUEC"), ("08:58", "LEARNING", "Port Tressler (microTech)", "Jump 57.2 Gm used 1.41 SCU → 24.6 mSCU/Gm"),
                             ("09:16", "PAID", "-", "Experienced Rank - Direct Large Cargo Haul: 188250 aUEC"), ("09:31", "ROUTE", "Everus Harbor (Hurston)", "Not the planned stop (Baijini Point (ArcCorp)): planned again from here"),
                             ("09:33", "ABANDONED", "-", "Junior Rank - Direct Medium Cargo Haul")]:
        L.state["completedLegs"].append({"time": tm, "action": a, "location": loc, "desc": desc})
    food = [c for c in L.state["contracts"] if c.get("missionId") == "4020"][0]
    food["gameCargo"] = {"pickup": "partial", "dropoff": "none"}   # the game logged loading that didn't finish
    L.save(); lg.cfg["show_ended"] = True
    lg.last_place = "Everus Harbor (Hurston)"; lg.last_ship = "MISC Hull C"
    lg._sync(); lg.refresh(force=True)

def open_sections(keep):
    lg = app.logistics
    lg.collapsed = set(logistics_ui.SECTIONS) - set(keep)
    lg.cfg["collapsed"] = sorted(lg.collapsed)
    lg.rebuild(); root.update(); lg.refresh(force=True); root.update()

def steps():
    print("steps start", flush=True)
    try:
        today()
        print("today done", flush=True)
        root.update(); time.sleep(0.5)
        for _ in range(30): root.update(); time.sleep(0.03)
        app.messages.put(("connection", ("connected", "")))
        for _ in range(10): root.update(); time.sleep(0.03)
        shot("main", *geom(root)); print("main shot", flush=True)
        logistics_state(); print("logistics state", flush=True)
        lg = app.logistics
        open_sections(["overview", "route"]); shot("lg_overview_route", *geom(lg.win))
        open_sections(["game"]); shot("lg_game", *geom(lg.win))
        waste = [c for c in lg.game_contracts if c["id"] == "d2812f5f"][0]
        open_sections(["add"]); lg.fill_from_game(waste); lg.price_var.set("262000"); root.update()
        lg.rows["pickup"][1]["vars"]["scu"].set("150"); root.update(); lg.canvas.yview_moveto(0); shot("lg_add_multi", *geom(lg.win))
        lg.clear_form()
        open_sections(["contracts"]); lg.canvas.yview_moveto(0); shot("lg_contracts", *geom(lg.win))
        open_sections(["ship", "controls"]); shot("lg_ship_controls", *geom(lg.win))
        open_sections(["log"]); shot("lg_log", *geom(lg.win))
        # folded bar
        lg.set_folded(True)
        for _ in range(20): root.update(); time.sleep(0.03)
        x0, y0, x1, _ = geom(lg.win); shot("lg_folded", x0, y0, x1, y0 + lg.win.winfo_reqheight())
        lg.set_folded(False)
        # Done dialog at the first stop
        open_sections(["route"]); route = lg.core.route(); lg._complete(route[0]); root.update(); time.sleep(0.3)
        dlg = [w for w in lg.win.winfo_children() if isinstance(w, tk.Toplevel)][-1]
        dlg.geometry("+1000+100"); root.update(); time.sleep(0.3); shot("lg_done", *geom(dlg)); dlg.grab_release(); dlg.destroy()
        # End menu: draw the menu next to a contract card
        open_sections(["contracts"])
        # compact overlay of the main window
    except Exception:
        traceback.print_exc()
    root.after(200, finish)

def finish():
    try:
        # compact overlay: fold Session-less sections and shrink
        for key in ("transactions", "controls", "session"):
            if key not in app.collapsed:
                app._toggle_section(key)
        app._apply_scale(0.8); root.update(); time.sleep(0.5); root.update()
        shot("main_compact", *geom(root))
        # history page
        import history
        history.build_all(app.db, open_browser=False, current_player="Locin")
        print("history files:", [f for f in os.listdir(APP) if f.startswith("history")])
    except Exception:
        traceback.print_exc()
    app.logistics.close()
    root.destroy()

import faulthandler; faulthandler.dump_traceback_later(60, exit=True)
root.after(1500, steps)
root.mainloop()
