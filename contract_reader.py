"""Reads a contract from the screen: a picture of the area the player marks, Windows' own text recognition,
and a parser that turns the text into pick-ups, drop-offs, amounts and the reward.

Opt-in and started by the player only. It reads pixels the player already sees; nothing is sent to the game
or anywhere else. Windows only (Windows.Media.Ocr is part of Windows 10 and 11; nothing to install).
"""
import difflib
import os
import re
import subprocess
import sys
import tempfile

from i18n import scu_value

# Capture (or open a saved picture), enlarge 2x and recognise the text. PowerShell is part of Windows, so the
# app needs no extra packages. The script makes itself DPI aware so the screen area matches the window's pixels.
OCR_SCRIPT = r'''
param([string]$Image = "", [int]$X = 0, [int]$Y = 0, [int]$W = 0, [int]$H = 0, [string]$Save = "", [int]$Scale = 2, [int]$Invert = 0)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public static class NixDpi { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }'
[void][NixDpi]::SetProcessDPIAware()
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -AssemblyName System.Drawing
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(); $task.Result }
if ($Image) {
    $full = [System.Drawing.Bitmap]::FromFile($Image)
    if ($W -le 0) { $X = 0; $Y = 0; $W = $full.Width; $H = $full.Height }
} else {
    $full = New-Object System.Drawing.Bitmap $W, $H
    $g0 = [System.Drawing.Graphics]::FromImage($full)
    $g0.CopyFromScreen($X, $Y, 0, 0, (New-Object System.Drawing.Size $W, $H))
    $g0.Dispose(); $X = 0; $Y = 0
}
$big = New-Object System.Drawing.Bitmap ($W * $Scale), ($H * $Scale)
$g = [System.Drawing.Graphics]::FromImage($big); $g.InterpolationMode = 'HighQualityBicubic'
$attr = New-Object System.Drawing.Imaging.ImageAttributes
if ($Invert) {   # light text on a dark HUD -> dark text on white, in grey, with more contrast
    $r = [single](-0.3 * 1.6); $gr = [single](-0.59 * 1.6); $b = [single](-0.11 * 1.6)
    $m = New-Object System.Drawing.Imaging.ColorMatrix(,[single[][]]@(
        [single[]]@($r, $r, $r, 0, 0), [single[]]@($gr, $gr, $gr, 0, 0), [single[]]@($b, $b, $b, 0, 0),
        [single[]]@(0, 0, 0, 1, 0), [single[]]@(1.15, 1.15, 1.15, 0, 1)))
    $attr.SetColorMatrix($m)
}
$g.DrawImage($full, (New-Object System.Drawing.Rectangle 0, 0, ($W * $Scale), ($H * $Scale)), $X, $Y, $W, $H, 'Pixel', $attr)
$g.Dispose(); $full.Dispose()
if (-not $Save) { $Save = Join-Path $env:TEMP "nix_contract_read.png" }
$big.Save($Save, [System.Drawing.Imaging.ImageFormat]::Png); $big.Dispose()
$engine = $null
foreach ($tag in @("en-US", "en-GB", "en")) {
    $lang = New-Object Windows.Globalization.Language $tag
    if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang); break }
}
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
"#LANG " + $engine.RecognizerLanguage.LanguageTag
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Save)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
foreach ($line in $res.Lines) { $line.Text }
"#S " + $Scale
foreach ($line in $res.Lines) { foreach ($word in $line.Words) {
    $rect = $word.BoundingRect
    "#W {0} {1} {2} {3} {4}" -f [int]$rect.X, [int]$rect.Y, [int]$rect.Width, [int]$rect.Height, $word.Text } }
$stream.Dispose()
'''


class ReadError(Exception):
    pass


def recognise(region=None, image=None, save=None, timeout=40, scale=2, invert=False, with_words=False):
    """Text lines in a screen area (x, y, width, height) or a saved picture. Raises ReadError.
    with_words: (lines, words, scale), words as (x, y, w, h, text) in the saved (enlarged) picture."""
    if sys.platform != "win32":
        raise ReadError("Windows only")
    script = os.path.join(tempfile.gettempdir(), "nix_contract_ocr.ps1")
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(OCR_SCRIPT)
    cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script]
    if image:
        cmd += ["-Image", image]
    if region:
        x, y, w, h = (int(v) for v in region)
        cmd += ["-X", str(x), "-Y", str(y), "-W", str(w), "-H", str(h)]
    if save:
        cmd += ["-Save", save]
    cmd += ["-Scale", str(int(scale)), "-Invert", "1" if invert else "0"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=0x08000000)   # no console window
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ReadError(str(e)) from e
    text = out.stdout.decode("utf-8", "replace")
    if out.returncode != 0 and not text.strip():
        raise ReadError(out.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or "PowerShell failed")
    lines, words, used = [], [], scale
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#W "):
            parts = line.split(" ", 5)
            if len(parts) == 6:
                words.append((int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4]), parts[5]))
        elif line.startswith("#S "):
            used = int(line[3:] or scale)
        elif line:
            lines.append(line)
    return (lines, words, used) if with_words else lines


# ---------------------------------------------------------------- parsing

HEADERS = ("details", "primary objectives", "secondary objectives", "optional objectives", "reward",
           "contract deadline", "contracted by", "abandon", "share", "track", "untrack", "accept", "offers",
           "accepted", "history", "beacons", "mark all read", "mark read", "hauling", "delivery", "courier")
RE_AMOUNT = re.compile(r"(\d[\d,.\s]*)\s*/\s*(\d[\d,.\s]*)\s*[s5][cс](?:[uv]|[il1|]j)\b", re.I)
RE_DELIVER = re.compile(r"^deliver\s+(.+?)\s?to\s+(.+?)\s*(?::|$)", re.I)
RE_COLLECT = re.compile(r"^(?:collect|pick\s*up|retrieve)\s+(.+?)\s+from\s+(.+?)\.?$", re.I)
RE_GOTO = re.compile(r"^go\s+to\s+(?:the\s+)?(.+?)\.?$", re.I)
RE_REWARD = re.compile(r"^\W{0,3}\s*(\d{1,3}(?:[.,\s]\d{3})+|\d{4,})\s*\W{0,2}$")
RE_REWARD_SIGN = re.compile(r"[¤\ufffd]\s*(\d{1,3}(?:[.,\s]\d{3})+|\d{4,})")
RE_PLACE_ON = re.compile(r"^(.+?)\s+(?:above|on|orbiting|at|in)\s+(\S.*)$", re.I)
RE_TAIL_AMOUNT = re.compile(r":\s*(\d[\d,.]*)\s*/\s*(\d[\d,.]*)\s*$")   # "...: 0/6" when "SCU" wrapped away
BODIES = ["Hurston", "Arial", "Aberdeen", "Magda", "Ita", "Crusader", "Cellin", "Daymar", "Yela", "ArcCorp", "Lyria",
          "Wala", "microTech", "Calliope", "Clio", "Euterpe", "Pyro I", "Monox", "Bloom", "Pyro IV", "Pyro V",
          "Ignis", "Vatra", "Adir", "Fairo", "Fuego", "Vuur", "Terminus", "Delamar", "Nyx I", "Nyx II", "Nyx III"]
CITIES = {"Lorville": "Hurston", "Area18": "ArcCorp", "Area 18": "ArcCorp", "New Babbage": "microTech",
          "Orison": "Crusader", "Levski": "Delamar"}
STARTS = ("deliver", "collect", "pick up", "pickup", "retrieve", "go to", "drop off")

COMMON_COMMODITIES = [
    "Agricultural Supplies", "Agricium", "Aluminum", "Aluminium", "Ammonia", "Argon", "Astatine", "Atlasium",
    "Beryl", "Bexalite", "Borase", "Carbon", "Chlorine", "Construction Materials", "Copper", "Corundum",
    "Diamond", "Distilled Spirits", "Fluorine", "Fresh Food", "Gold", "Hephaestanite", "Helium", "Hydrogen",
    "Hydrogen Fuel", "Iodine", "Iron", "Laranite", "Medical Supplies", "Methane", "Neon", "Nitrogen",
    "Pressurized Ice", "Processed Food", "Quantainium", "Quantum Fuel", "Quartz", "Recycled Material Composite",
    "Scrap", "Ship Ammunition", "Silicon", "Souvenirs", "Stims", "Taranite", "ThermalFoam", "Tin", "Titanium",
    "Tungsten", "Waste", "Water", "Plasma", "Polymer", "Hadanite", "Dolivine", "Aphorite", "MedGel",
    "Iron (Ore)", "Copper (Ore)", "Quartz (Raw)", "Tin (Ore)", "Aluminum (Ore)", "Titanium (Ore)", "Tungsten (Ore)"]


def _norm(text):
    """Lower case, with the letters the HUD font confuses made alike: BaiJinl / BelJlnl ~ Baijini."""
    s = (text or "").lower().replace("&", "a")
    s = re.sub(r"[jl1|!]", "i", s)
    s = s.replace("0", "o").replace("5", "s").replace("rn", "m")
    return re.sub(r"[^a-z0-9 ]+", "", s).strip()


def best_match(text, candidates, cutoff=0.78):
    """The candidate the read text most likely means, or None."""
    if not text:
        return None
    target = _norm(text)
    scored = []
    for c in candidates:
        r = difflib.SequenceMatcher(None, target, _norm(c)).ratio()
        if r >= cutoff:
            scored.append((r, len(c), c))
    return max(scored)[2] if scored else None


def _clean(line):
    s = line.strip()
    s = re.sub(r"^(?:[oO0◇◆♦•<>·\-–*]\s+)+", "", s)   # list bullets the recogniser reads as letters
    first = s.split(" ", 1)
    for word in ("Deliver", "Collect"):   # "Denver Processed Food ..." is "Deliver"
        if len(first) == 2 and first[0].lower() != word.lower() and \
                difflib.SequenceMatcher(None, first[0].lower(), word.lower()).ratio() >= 0.7:
            s = word + " " + first[1]
    return s.strip()


def _amount(text):
    s = re.sub(r"\s+", "", text or "")
    if re.fullmatch(r"[1-9]\d{0,2}([,.]\d{3})+", s):
        s = re.sub(r"[,.]", "", s)
    s = s.replace(",", ".")
    try:
        return scu_value(float(s))
    except ValueError:
        return None


def parse(lines, places=(), bodies=(), commodities=(), titles=()):
    """Contract details from recognised text, in the shape of gamelog.GameLogWatcher.contracts() entries, plus
    "reward" and "unsure" (read names that matched nothing known, to check)."""
    lines = [l for l in (_clean(x) for x in lines) if l and not l.startswith("#LANG")]
    low = [l.lower() for l in lines]
    start = next((i + 1 for i, l in enumerate(low) if l.startswith("primary objectives")), 0)

    def complete(item):
        text = " ".join(item).strip()
        return bool(RE_AMOUNT.search(text)) or text.endswith(".")

    # the objectives: a line starting with Deliver/Collect/Go to, plus the lines it wraps onto while unfinished
    items, cur = [], None
    for l in lines[start:]:
        lw = l.lower()
        if any(lw.startswith(h) for h in HEADERS):
            cur = None
            continue
        if l.isupper() and len(l.split()) <= 3 and not re.search(r"\d", l) and not re.fullmatch(r"[s5]c\S{0,2}", l, re.I):
            continue          # menu buttons (HOME, JOURNAL, TRACK ...) caught in the picture
        if lw.startswith(STARTS):
            cur = [l]
            items.append(cur)
        elif cur is not None and len(l) > 1 and not complete(cur):
            cur.append(l)
    objectives = [re.sub(r"\s+", " ", " ".join(i)).strip() for i in items]

    # reward: a number after the aUEC sign, else the first number on its own after "Reward"
    reward = None
    for l in lines:
        m = RE_REWARD_SIGN.search(l)
        if m:
            reward = _amount(m.group(1))
            break
    if reward is None:
        after = next((i for i, l in enumerate(low) if l.startswith("reward")), 0)
        for l in lines[after:]:
            m = RE_REWARD.match(l)
            if m:
                reward = _amount(m.group(1))
                break

    # title: a known contract title, else the first ordinary line that is none of the labels, objectives or numbers
    title = ""
    for l in lines:
        hit = best_match(l, titles, 0.88) if not l.isupper() else None
        if hit:
            title = hit
            break
    for l in ([] if title else lines[:start or len(lines)]):
        lw = l.lower()
        if len(l) > 6 and not l.isupper() and not any(lw.startswith(h) for h in HEADERS) \
                and not lw.startswith(STARTS) and not RE_REWARD.match(l) and "\ufffd" not in l \
                and not re.match(r"^(hi|hey|hello|greetings)\b", lw):
            title = l
            break

    place_names = list(places)
    plain = {}
    for p in place_names:
        plain.setdefault(re.sub(r"\s*\([^)]*\)$", "", p), p)
    unsure = []

    def place(text):
        text = text.strip().rstrip(".:")
        text = re.sub(r"\bHO(MS|PC)\b", r"HD\1", text)   # Hurston Dynamics sites: the HUD font's D reads as O
        text = re.sub(r"\b(HD(?:MS|PC))\W+(?=[A-Z])", r"\1-", text)    # HDMS.Ryder, HDMS�Bezdek -> HDMS-Ryder
        start = _norm(text)
        if len(start) >= 5:     # a name cut short by a wrapped line: "Everus" for Everus Harbor
            whole = [p for p in place_names if _norm(p).startswith(start)]
            if len(whole) == 1:
                return whole[0], True
        m = RE_PLACE_ON.match(text)
        name, body = (m.group(1), m.group(2)) if m else (text, None)
        hit = best_match(text, place_names) or best_match(name, list(plain))
        if hit:
            return plain.get(hit, hit), True
        b = None
        if body:
            b = best_match(body, list(bodies) + BODIES, 0.8)
            city = None if b else best_match(body, list(CITIES), 0.7)
            b = b or (CITIES[city] if city else best_match(body, list(bodies) + BODIES, 0.6))
        label = f"{name} ({b or body})" if body else name
        unsure.append(label)
        return label, False

    def commodity(text):
        text = text.strip()
        hit = best_match(text, list(commodities) + COMMON_COMMODITIES, 0.8)
        if not hit:
            unsure.append(text)
        return hit or text

    drops, sources, goto = [], [], None
    for o in objectives:
        d = RE_DELIVER.match(o)
        c = RE_COLLECT.match(o)
        if d:
            a = RE_AMOUNT.search(o) or RE_TAIL_AMOUNT.search(o)
            p, known = place(re.sub(r":\s*\d[\d,.]*\s*/.*$", "", d.group(2)))
            drops.append({"place": p, "known": known, "commodity": commodity(d.group(1)),
                          "scu": _amount(a.group(2)) if a else None, "delivered": _amount(a.group(1)) if a else None,
                          "done": False, "from": None, "_src": []})
        elif c:
            p, known = place(c.group(2))
            item = {"place": p, "known": known, "commodity": commodity(c.group(1))}
            if drops:
                drops[-1]["_src"].append(item)
            else:
                sources.append(item)       # pick-ups listed before their drop-off
        else:
            g = RE_GOTO.match(o)
            if g and goto is None:
                goto = place(g.group(1))
    pickups = []
    for d in drops:
        src = d.pop("_src") or sources[:1]
        if len(src) == 1:
            d["from"] = src[0]["place"]
        for s in src:
            if all(p["place"] != s["place"] for p in pickups):
                pickups.append({"place": s["place"], "known": s["known"], "done": False})
    for s in sources:
        if all(p["place"] != s["place"] for p in pickups):
            pickups.append({"place": s["place"], "known": s["known"], "done": False})
    if not pickups and goto:
        pickups.append({"place": goto[0], "known": goto[1], "done": False})
    seen, unique = set(), []
    for u in unsure:
        if _norm(u) not in seen:
            seen.add(_norm(u))
            unique.append(u)
    return {"id": None, "cargo": True, "title": title, "commodity": None, "reward": reward,
            "pickups": pickups, "drops": drops, "objectives": objectives, "unsure": unique}
