"""Rebuilds gamedata.py: every quantum drive and every ship's drive size, standard drive, fuel tank and cargo space.

Run it after a game update that changes ships or drives, and look at the changes before you commit them:

    python tools/fetch_gamedata.py

The data comes from the Star Citizen Wiki's open API (api.star-citizen.wiki). Only the person making a release needs
this; the app itself never contacts the wiki.
"""
import json
import os
import re
import sys
import urllib.request

API = "https://api.star-citizen.wiki/api/v2/"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gamedata.py")
SIZES = {"MISC Hull C": (3, "Kama")}     # ships whose drive the API doesn't list


def pages(path):
    n = last = 1
    while n <= last:
        req = urllib.request.Request(f"{API}{path}&page[number]={n}", headers={"Accept": "application/json",
                                                                              "User-Agent": "nix-economy"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
        yield from d["data"]
        last, n = d["meta"]["last_page"], n + 1


def drive_ports(ports):
    for p in ports or []:
        if p.get("type") == "QuantumDrive":
            yield p
        yield from drive_ports(p.get("ports"))


def main():
    drives, by_class, version = {}, {}, ""
    for x in pages("items?filter[type]=QuantumDrive&page[size]=100"):
        q = x.get("quantum_drive") or {}
        jump = q.get("standard_jump") or {}
        if not q.get("quantum_fuel_requirement") or not jump.get("drive_speed"):
            continue
        name = re.sub(r" Quantum Drive$", "", x["name"])
        by_class[x["class_name"]] = name
        drives[name] = (x["size"], x.get("class") or "", x.get("grade") or "", round(q["quantum_fuel_requirement"] * 1000, 2),
                        round(jump["drive_speed"] / 1000), jump.get("spool_up_time") or 0)
        version = x.get("version") or version
    ships = {}
    for v in pages("vehicles?include=ports&page[size]=100"):
        name = re.sub(r"\s+", " ", v.get("game_name") or "").strip()
        tank = (v.get("quantum") or {}).get("quantum_fuel_capacity")
        if not name or not tank:
            continue
        size, stock = SIZES.get(name, (None, None))
        for p in drive_ports(v.get("ports")):
            size = (p.get("sizes") or {}).get("max") or p.get("installed_size") or size
            stock = by_class.get(p.get("class_name"))
        cargo = v.get("cargo_capacity") or 0         # the cargo grid only, not ore pods or a salvage ship's buffer
        cargo = int(cargo) if cargo == int(cargo) else cargo
        old = ships.get(name)
        if old and old[0] != cargo:                  # the same ship with different modules
            cargo = None
        ships[name] = (cargo, tank, size, stock)
    if len(drives) < 40 or len(ships) < 150:
        sys.exit(f"Only {len(drives)} drives and {len(ships)} ships: the API has changed, nothing written")
    lines = ['"""Quantum drives and ships. Made by tools/fetch_gamedata.py, don\'t edit by hand.', "",
             f"Game data {version} from the Star Citizen Wiki (api.star-citizen.wiki).", '"""', f'GAME_VERSION = "{version}"', "",
             "# name: (size, class, grade, quantum fuel in mSCU per Gm, top speed in km/s, spool-up in s)", "DRIVES = {"]
    lines += [f"    {json.dumps(n, ensure_ascii=False)}: {json_tuple(d)}," for n, d in sorted(drives.items(), key=lambda kv: (kv[1][0], kv[0]))]
    lines += ["}", "", "# name: (cargo grid SCU, quantum fuel tank SCU, quantum drive size, standard drive); None = unknown", "SHIPS = {"]
    lines += [f"    {json.dumps(n, ensure_ascii=False)}: {json_tuple(s)}," for n, s in sorted(ships.items())]
    lines += ["}", ""]
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    print(f"{OUT}: {len(drives)} drives, {len(ships)} ships, {version}")


def json_tuple(values):
    return "(" + ", ".join("None" if v is None else json.dumps(v, ensure_ascii=False) for v in values) + ")"


if __name__ == "__main__":
    main()
