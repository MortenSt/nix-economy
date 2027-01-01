"""Builds the player guide PDF from the screenshots that shots.py took. Run by make_guide.py."""
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Image, Table, TableStyle,
                                PageBreak, KeepTogether, NextPageTemplate, CondPageBreak)
from PIL import Image as PILImage
import json

import os
import sys

IMG = os.environ["NIX_GUIDE_IMG"].rstrip("/\\") + os.sep
OUT = os.environ["NIX_GUIDE_PDF"]
VERSION = os.environ["NIX_GUIDE_VERSION"]
PAGES_FILE = os.path.join(IMG, "pages.json")     # page numbers for the contents, from the first of two builds
MONTH = os.environ.get("NIX_GUIDE_MONTH", "")


def _font_dir():
    """DejaVu Sans has every symbol the guide uses (▾ ▴ ✓ ↻ ↳ ●)."""
    for d in (os.environ.get("NIX_GUIDE_FONTS", ""), "/usr/share/fonts/truetype/dejavu",
              os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"),
              os.path.expanduser("~/AppData/Local/Microsoft/Windows/Fonts")):
        if d and os.path.exists(os.path.join(d, "DejaVuSans.ttf")):
            return d
    sys.exit("DejaVu Sans not found: install it (fonts-dejavu) or set NIX_GUIDE_FONTS to its folder")


F = _font_dir()
pdfmetrics.registerFont(TTFont("Sans", os.path.join(F, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("Sans-Bold", os.path.join(F, "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("Sans-It", os.path.join(F, "DejaVuSans-Oblique.ttf")))
pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans-It", boldItalic="Sans-Bold")

DARK = colors.HexColor("#0b0f14")
PANEL = colors.HexColor("#121922")
GOLD = colors.HexColor("#f2b544")
GOLD_INK = colors.HexColor("#9a6a0c")      # gold that reads on white paper
INK = colors.HexColor("#1d2630")
MUTED = colors.HexColor("#5d6b7a")
RULE = colors.HexColor("#d9dee4")
TINT = colors.HexColor("#f4f6f8")
GREEN = colors.HexColor("#1f9d6a")

PAGE_W, PAGE_H = A4
M = 18 * mm
W = PAGE_W - 2 * M

body = ParagraphStyle("body", fontName="Sans", fontSize=9.6, leading=14, textColor=INK, spaceAfter=5)
small = ParagraphStyle("small", parent=body, fontSize=8.2, leading=11.5, textColor=MUTED, spaceAfter=3)
h1 = ParagraphStyle("h1", fontName="Sans-Bold", fontSize=19, leading=24, textColor=INK, spaceBefore=2, spaceAfter=4)
kicker = ParagraphStyle("kicker", fontName="Sans-Bold", fontSize=8, leading=10, textColor=GOLD_INK, spaceAfter=2)
h2 = ParagraphStyle("h2", fontName="Sans-Bold", fontSize=12.5, leading=16, textColor=INK, spaceBefore=10, spaceAfter=4)
h3 = ParagraphStyle("h3", fontName="Sans-Bold", fontSize=10.2, leading=13.5, textColor=INK, spaceBefore=6, spaceAfter=2)
bullet = ParagraphStyle("bullet", parent=body, leftIndent=12, bulletIndent=2, spaceAfter=3)
cell = ParagraphStyle("cell", parent=body, fontSize=8.8, leading=12, spaceAfter=0)
cellb = ParagraphStyle("cellb", parent=cell, fontName="Sans-Bold")
caption = ParagraphStyle("caption", parent=small, fontName="Sans-It", alignment=TA_LEFT, spaceBefore=3, spaceAfter=8)
note = ParagraphStyle("note", parent=body, fontSize=9, leading=13, textColor=INK)


def P(text, style=body):
    return Paragraph(text, style)


def bullets(items, style=bullet):
    return [Paragraph(t, style, bulletText="•") for t in items]


def steps(items):
    return [Paragraph(t, bullet, bulletText=f"{i}.") for i, t in enumerate(items, 1)]


def pic(name, width=None, height=None):
    path = IMG + name
    w, h = PILImage.open(path).size
    if width and not height:
        height = width * h / w
    elif height and not width:
        width = height * w / h
    img = Image(path, width=width, height=height)
    return img


def framed(img):
    """A screenshot with a thin dark frame."""
    t = Table([[img]], colWidths=[img.drawWidth + 2], rowHeights=[img.drawHeight + 2])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#2a3644")),
                           ("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 1),
                           ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    return t


def side(image_flow, text_flows, img_w, gap=7 * mm, cap=None):
    """Screenshot on the left, text on the right."""
    left = [image_flow] + ([P(cap, caption)] if cap else [])
    t = Table([[left, text_flows]], colWidths=[img_w + 6 + gap, W - img_w - 6 - gap], hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (0, 0), gap), ("RIGHTPADDING", (1, 0), (1, 0), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def table(rows, widths, header=True):
    data = [[P(c, cellb if (header and r == 0) else cell) for c in row] for r, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), TINT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, GOLD_INK)]
    t.setStyle(TableStyle(style))
    return t


def callout(title, text):
    t = Table([[[P(f"<b>{title}</b>", note), P(text, note)]]], colWidths=[W], hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TINT), ("LINEBEFORE", (0, 0), (0, -1), 2.5, GOLD),
                           ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return t


PAGES = {}
try:
    PAGES = json.load(open(PAGES_FILE))
except Exception:
    pass


def mark(flow, key):
    flow._toc = key
    return flow


def section(kick, title):
    return [mark(P(kick.upper(), kicker), kick), P(title, h1),
            Table([[""]], colWidths=[W], rowHeights=[1.2],
                  style=[("LINEABOVE", (0, 0), (-1, -1), 1.2, GOLD)]), Spacer(1, 6)]


# ---------------------------------------------------------------- page decoration
def cover_page(c, doc):
    c.saveState()
    c.setFillColor(DARK)
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    c.setFillColor(GOLD)
    c.rect(M, PAGE_H - 52 * mm, 28 * mm, 1.6 * mm, stroke=0, fill=1)
    c.setFont("Sans-Bold", 30)
    c.drawString(M, PAGE_H - 70 * mm, "N.I.X. Economy")
    c.setFont("Sans", 15)
    c.setFillColor(colors.HexColor("#d6dde6"))
    c.drawString(M, PAGE_H - 80 * mm, "with N.I.X. Logistics  ·  Player guide")
    c.setFont("Sans", 9.5)
    c.setFillColor(colors.HexColor("#7d8a99"))
    c.drawString(M, PAGE_H - 89 * mm, f"Version {VERSION}  ·  {MONTH}  ·  For the N.I.X. org")
    # screenshots
    a = IMG + "main.png"
    b = IMG + "lg_overview_route_c.png"
    ah = 128 * mm
    aw0, ah0 = PILImage.open(a).size
    aw = ah * aw0 / ah0
    c.drawImage(a, M, 34 * mm, width=aw, height=ah)
    bw0, bh0 = PILImage.open(b).size
    bw = ah * bw0 / bh0
    c.drawImage(b, M + aw + 8 * mm, 34 * mm, width=bw, height=ah)
    c.setFont("Sans", 7.6)
    c.setFillColor(colors.HexColor("#7d8a99"))
    c.drawString(M, 26 * mm, "Screenshots use simulated values modelled on real hauling sessions from 22–23 December 2026.")
    c.drawString(M, 21 * mm, "N.I.X. Economy is unofficial and independent. It is neither endorsed nor supported by "
                             "Roberts Space Industries or Cloud Imperium Games.")
    c.restoreState()


def normal_page(c, doc):
    c.saveState()
    c.setStrokeColor(RULE)
    c.setLineWidth(0.5)
    c.line(M, PAGE_H - 12 * mm, PAGE_W - M, PAGE_H - 12 * mm)
    c.setFont("Sans", 7.5)
    c.setFillColor(MUTED)
    c.drawString(M, PAGE_H - 10 * mm, "N.I.X. Economy · Player guide")
    c.drawRightString(PAGE_W - M, PAGE_H - 10 * mm, f"Version {VERSION}")
    c.drawRightString(PAGE_W - M, 10 * mm, str(doc.page))
    c.drawString(M, 10 * mm, "Unofficial and independent · not endorsed or supported by RSI or CIG")
    c.restoreState()


class Doc(BaseDocTemplate):
    seen = {}

    def afterFlowable(self, f):
        key = getattr(f, "_toc", None)
        if key and key not in self.seen:
            self.seen[key] = self.page


doc = Doc(OUT, pagesize=A4, leftMargin=M, rightMargin=M, topMargin=18 * mm, bottomMargin=17 * mm,
                      title="N.I.X. Economy – Player guide", author="N.I.X.",
                      subject="N.I.X. Economy and N.I.X. Logistics for Star Citizen")
frame = Frame(M, 17 * mm, W, PAGE_H - 35 * mm, id="f", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
doc.addPageTemplates([PageTemplate("cover", frames=[frame], onPage=cover_page),
                      PageTemplate("normal", frames=[frame], onPage=normal_page)])

s = [NextPageTemplate("normal"), PageBreak()]

# ---------------------------------------------------------------- contents
s += section("Guide", "What's in this guide")
contents = [
    ("1", "What the two windows do"), ("2", "Install and connect to the game"),
    ("3", "The N.I.X. Economy window"), ("4", "Using it as an overlay"),
    ("5", "History page"), ("6", "Pick-up points from Game.log (optional)"),
    ("7", "N.I.X. Logistics"), ("8", "A hauling run, step by step"),
    ("9", "What happens by itself, and what you do"), ("10", "Data, privacy and rules"),
    ("11", "Limits and troubleshooting"),
]
contents = [(n, name, str(PAGES.get(n, "–"))) for n, name in contents]
t = Table([[P(f"<b>{n}</b>", cell), P(name, cell), P(pg, cell)] for n, name, pg in contents],
          colWidths=[10 * mm, W - 30 * mm, 20 * mm], hAlign="LEFT")
t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE), ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                       ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                       ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
s += [t, Spacer(1, 10)]
s.append(callout("About the screenshots",
                 "The pictures in this guide were taken from the real program, filled with simulated values modelled on "
                 "two real hauling sessions in a MISC Hull C on 22 and 23 December 2026: Covalex contracts between "
                 "Everus Harbor, Seraphim Station, Port Tressler and Baijini Point, with payouts of 52,250 to 188,500 aUEC. "
                 "Your own numbers will differ."))

# ---------------------------------------------------------------- 1
s.append(PageBreak())
s += section("1", "What the two windows do")
s.append(P("N.I.X. Economy is a small companion app for Star Citizen. It runs next to the game on your own PC and "
           "reads what the game reports about you through its <b>telemetry</b> service. It has two windows:"))
s.append(table([
    ["Window", "What it is for"],
    ["<b>N.I.X. Economy</b>", "Your aUEC: live balance, every income and expense of the session, earnings per hour, the "
                              "contract you are tracking, and a history page with charts across all your sessions."],
    ["<b>N.I.X. Logistics</b>", "A hauling planner: your cargo contracts, the best order of stops, what to load and unload "
                                "where, cargo on board, quantum fuel, and earnings per hour. It follows your ship, your "
                                "location and your contracts in the game."],
], [38 * mm, W - 38 * mm]))
s.append(Spacer(1, 3))
s.append(P("Both are read-only towards the game. The app never presses keys, never sends anything to the game and "
           "never automates gameplay."))

s += [mark(P("2  Install and connect to the game", h2), "2")]
s.append(P("You need <b>Windows 10 or 11</b> and Star Citizen. Download the app from the repository's <b>Releases</b> "
           "page. Pick one of the two options:"))
s.append(table([
    ["", "Option A: ready-made app", "Option B: with Python"],
    ["For", f"Most players: NIX-Economy-{VERSION}-windows.zip", "Players with Python 3.10 or newer: the repository as a ZIP"],
    ["Start with", "NIX-Economy.exe", "start.bat"],
], [24 * mm, (W - 24 * mm) / 2, (W - 24 * mm) / 2]))
s.append(P("Option A", h3))
s += steps(["Unzip into a folder you can write to, for example <i>Documents\\NIX Economy</i> (not <i>Program Files</i>).",
            "Double-click <b>NIX-Economy.exe</b>.",
            "If Windows shows <i>“Windows protected your PC”</i>, click <b>More info</b> → <b>Run anyway</b>. The app is not "
            "signed with a paid certificate; this only happens the first time.",
            "Paste your telemetry passphrase when the app asks (see below)."])
s.append(P("Option B", h3))
s += steps(["Install Python from python.org and tick <b>“Add python.exe to PATH”</b>.",
            "Unzip the repository and double-click <b>start.bat</b>. The first start sets itself up (about a minute, "
            "internet needed once).",
            "Paste your telemetry passphrase when the app asks."])
s.append(P("Turn on telemetry in Star Citizen", h3))
s.append(P("In the game, open <b>Options → Comms, FOIP, VR &amp; Head Tracking</b>:"))
s.append(table([
    ["Setting", "Value"],
    ["Game Telemetry", "Yes"],
    ["Local Services Access", "Local Only"],
    ["Game Telemetry Actions", "Off (not needed)"],
], [60 * mm, W - 60 * mm]))
s.append(Spacer(1, 4))
s.append(P("Then click <b>Game Telemetry Passphrase</b> on the same page to copy your passphrase, and paste it into the "
           "app. If you make a new passphrase later, the app asks for the new one. The status at the top of the window "
           "turns green: <b>● Connected</b>. The passphrase is saved in <i>config.json</i> in the app folder: "
           "keep that file to yourself."))

# ---------------------------------------------------------------- 3
s.append(PageBreak())
s += section("3", "The N.I.X. Economy window")
img = framed(pic("main.png", width=62 * mm))
right = [
    P("Top row", h3),
    *bullets(["<b>Status</b>: ● Connected when the game is sending data, <i>Waiting for the game</i> otherwise.",
              "<b>% box</b>: size of the window, 50–300 %. Pick one or type your own and press Enter.",
              "<b>Language</b>: English, Norsk, Deutsch, Français."]),
    P("Balance", h3),
    P("Your aUEC balance, with your character, location and ship underneath."),
    P("Session", h3),
    P("Net, net per hour, income and expenses since the session started. A session ends by itself after 10 minutes "
      "without data, or with <b>End session</b>, and then shows a summary."),
    P("Contract", h3),
    P("The contract you track in mobiGlas: title, giver, current objective and progress. With the Game.log option on, "
      "a <b>↳ Pick-up</b> line shows where to collect the cargo."),
    P("Transactions", h3),
    P("Every balance change, labelled <b>Contract</b>, <b>Income</b>, <b>Expense</b> or <b>Fine</b>."),
]
s.append(side(img, right, 62 * mm, cap="The main window during the simulated session of 23 December: four contract "
                                        "payouts, a refuel and a drink."))
s.append(P("How transactions are labelled", h2))
s.append(table([
    ["Label", "When"],
    ["Contract", "Money comes in while all objectives of your tracked contract are done, or within 45 seconds of the "
                 "tracked contract ending."],
    ["Income", "Any other money coming in, for example sales or the small +9 / +13 / +16 aUEC that sometimes comes at a "
               "cargo transfer."],
    ["Expense", "Money going out: purchases, repairs, refuelling, food."],
    ["Fine", "Money going out within 15 seconds of your CrimeStat dropping."],
], [26 * mm, W - 26 * mm]))
s.append(P("Buttons", h2))
s.append(table([
    ["Button / option", "What it does"],
    ["History", "Opens the history page in your browser (one view per character)."],
    ["End session", "Ends the session now and shows its summary."],
    ["Passphrase", "Enter a new telemetry passphrase."],
    ["Logistics", "Shows or hides the N.I.X. Logistics window."],
    ["Always on top", "Keeps the window above the game (windowed or borderless mode)."],
    ["Hide title bar", "Removes the Windows title bar. Drag the top row to move, ✕ to close, grip in the corner to "
                       "resize. Right-click the top row to get it back."],
], [44 * mm, W - 44 * mm]))

# ---------------------------------------------------------------- 4
s.append(PageBreak())
s += section("4", "Using it as an overlay")
s.append(P("Run Star Citizen in <b>windowed</b> or <b>borderless</b> mode (overlays can't sit on top of exclusive "
           "fullscreen). Then make the window small and keep only what you need:"))
img = framed(pic("main_compact.png", width=92 * mm))
right = bullets([
    "Click a section heading (▾ / ▸) to fold it away. Here <b>Session</b>, <b>Transactions</b> and <b>Controls</b> are "
    "folded, leaving the balance and the tracked contract.",
    "<b>Ctrl + mouse wheel</b> over the window, or <b>Ctrl + Plus / Minus</b>, changes the size in 5 % steps. "
    "<b>Ctrl + 0</b> goes back to 100 %. This one is at 80 %.",
    "Tick <b>Always on top</b> and <b>Hide title bar</b> for a clean overlay.",
    "<b>Opacity</b> (under <i>Controls</i>) lets the game show through the window, down to 20 %. "
    "<b>Ctrl + Shift + mouse wheel</b> over a window changes it in 5 % steps.",
    "The window remembers its size, position and folded sections.",
])
s.append(side(img, right, 92 * mm, cap="A compact overlay at 80 %: balance, tracked contract and pick-up point."))
s.append(Spacer(1, 8))
s.append(callout("Tip", "Put N.I.X. Economy in one corner and N.I.X. Logistics, folded to one line (section 7), in "
                        "another. Both stay on top of the game and out of the way."))

# ---------------------------------------------------------------- 5
s += [Spacer(1, 6), mark(P("5  History page", h2), "5")]
s.append(P("<b>History</b> writes a page with all your sessions and opens it in your browser. It works offline; nothing "
           "is loaded from the internet. With several characters, each gets its own view."))
s.append(framed(pic("history_top.png", width=W - 2)))
s.append(P("Top of the page: totals, balance over time, income and expenses per day, and every session with its net per "
           "hour.", caption))

s.append(PageBreak())
s.append(framed(pic("history_mid.png", width=W - 2)))
s.append(P("Further down: by category, by location, best-paying contracts and every tracked contract. The full list of "
           "transactions comes last.", caption))

# ---------------------------------------------------------------- 6
s += [Spacer(1, 4), mark(P("6  Pick-up points from Game.log (optional)", h2), "6")]
s.append(P("The game's telemetry only gives a contract's main objective, usually the drop-off. Star Citizen also writes a "
           "log file, <i>Game.log</i>, in its LIVE folder. With <b>Pick-up points from Game.log</b> ticked (under <i>Controls</i> in the main window), the app reads "
           "that file to find where the cargo is and to follow your contracts:"))
s.append(table([
    ["Where the pick-up is", "Shown as"],
    ["A place the app has learned", "Its name, for example <b>Shubin Mining Facility SCD-1</b>"],
    ["In orbit around Hurston, Crusader, ArcCorp or microTech", "The planet's station, for example <b>Baijini Point (ArcCorp)</b>"],
    ["On or near the surface of those planets", "<b>ArcCorp (surface)</b>"],
    ["Anywhere else (moons, other systems)", "<b>near Daymar</b>"],
], [72 * mm, W - 72 * mm]))
s.append(Spacer(1, 4))
s.append(P("The same option lets N.I.X. Logistics show the contracts you accept, see hand-ins and payouts, and notice when "
           "loading or unloading happens (section 7). The first time, it also reads the old logs in <i>logbackups</i> "
           "once, to learn the places and contract titles you have met before."))
s.append(callout("Your choice",
                 "Game.log is <b>not</b> one of the interfaces RSI designates for third-party tools in the Star Citizen "
                 "Developer Terms. Many community tools read it, and it only shows what the game already shows you, but "
                 "there is no written permission for it. That is why the option is <b>off by default</b>. The app only "
                 "reads the file; nothing is sent anywhere."))

# ---------------------------------------------------------------- 7 Logistics
s.append(PageBreak())
s += section("7", "N.I.X. Logistics")
s.append(P("A route, cargo and fuel planner in a second window with the same look as N.I.X. Economy. Show and hide it "
           "with the <b>Logistics</b> button, or with <b>Ctrl+Shift+L</b>, which also works while the game has focus. "
           "The key only notices the key combination; it never sends anything to the game. You can choose another key "
           "under <i>Controls</i>."))
s.append(P("The bar at the top always shows the next stop. Click <b>▴</b> to fold the window to just that bar, "
           "<b>▾</b> to open it again, <b>✕</b> to hide it."))
s.append(framed(pic("lg_folded.png", width=110 * mm)))
s.append(P("Folded to one line: the next stop and what to do there.", caption))
s.append(P("The window has eight sections that fold away like the main window's: <b>Overview</b>, <b>Route</b>, "
           "<b>From the game</b>, <b>Add contract</b>, <b>Contracts</b>, <b>Ship and location</b>, <b>Controls</b> and "
           "<b>Log</b>. Ctrl + mouse wheel changes its size."))

img = framed(pic("lg_game_c.png", width=74 * mm))
right = [P("With <b>Pick-up points from Game.log</b> on, the hauling, courier, delivery and retrieval contracts you "
           "accept in the game appear here with their cargo, pick-ups and drop-offs, and how many of your 10 contract "
           "slots are open in the game. A retrieval names its pick-up and drop-off only when you reach the wreck."),
         P("Bounties, patrols, story missions and other work are never listed, so they can't end up in the route. They "
           "still count toward the 10 slots: here 4 are open, one of them a bounty."),
         *bullets(["<b>Fill form</b> puts the contract in the <i>Add contract</i> form. Type the reward (the log doesn't "
                   "say it) and click <b>Add contract</b>.",
                   "<b>Hide</b> removes it from the list without adding it.",
                   "A place the app can't name yet is shown in yellow, like <i>near Daymar</i>. Type the right name in "
                   "the form; next time it is known."])]
_blk = side(img, right, 74 * mm, cap="Three cargo contracts from Covalex and Ling Family. The fourth open contract, a bounty, is not listed.")
s.append(KeepTogether([P("From the game", h2), _blk]))

s.append(PageBreak())
img = framed(pic("lg_overview_route_c.png", width=74 * mm))
right = [
    P("Overview", h3),
    *bullets(["<b>Earned</b>: what this session's contracts have paid. When you hand in a contract, the game's "
              "actual payout is used: 533,000 here, from four payouts.",
              "<b>Potential</b>: rewards of the contracts still active.",
              "<b>Time</b> and <b>aUEC / hour</b> for the session.",
              "<b>Cargo</b> on board out of the ship's capacity, and how many of the game's <b>10 contract slots</b> you use.",
              "<b>Quantum fuel</b>, read from the ship while you sit in the pilot seat."]),
    P("Route", h3),
    *bullets(["The stops in order, with the distance (✓ = measured, ~ = estimated), what to <font color='#1f9d6a'>load"
              "</font> and <font color='#9a6a0c'>unload</font>, and cargo and fuel after the stop.",
              "▲▼ change the order. <b>↻ Reset route</b> plans the best order again.",
              "A contract bigger than the ship is split into several trips.",
              "If you fly somewhere else than the next stop, the route is planned again from where you are.",
              "At the first stop, <b>Done ✓</b> records what you actually moved (next page)."]),
]
_blk = side(img, right, 74 * mm, cap="Mid-run at Everus Harbor: load food and agricultural supplies, then "
                                       "Seraphim, Port Tressler, Baijini and back.")
s.append(KeepTogether([P("Overview and route", h2), _blk]))

s.append(PageBreak())
img = framed(pic("lg_done.png", width=86 * mm))
right = [P("At the first stop, <b>Done ✓</b> asks what was actually loaded or unloaded, and the quantum fuel shown in "
           "NAV mode."),
         *bullets(["The boxes start from what the game logged, not from the plan. Nothing logged for a contract → "
                   "<b>0</b>. Loading that started but didn't finish → a yellow box and a note, as for the food here.",
                   "A finished pick-up or drop-off in the game is counted by itself, so you often don't need "
                   "<b>Done ✓</b> at all.",
                   "The game doesn't log amounts. When loading stops halfway, only you know how much came on board."])]
_blk = side(img, right, 86 * mm, cap="The game started loading the processed food but didn't finish it.")
s.append(KeepTogether([P("Done ✓: recording a stop", h2), _blk]))

img = framed(pic("lg_add_multi_c.png", width=74 * mm))
right = [P("Name, reward, and one line per pick-up and drop-off: place, commodity and SCU. Places, commodities and "
           "contract titles can be typed freely; the lists suggest what you have met before."),
         *bullets(["<b>+</b> adds a line, <b>✕</b> removes one.",
                   "Titles from your own game come first in the list, then every rank and size from Extra Small to Bulk.",
                   "<b>Several pick-ups, one drop-off</b>: the game only gives the total to deliver (574 SCU of waste "
                   "here). It is shared evenly between the pick-ups as yellow estimates. When you correct one "
                   "(Seraphim: 150), the rest is shared again.",
                   "Amounts can have decimals, for the small boxes of courier contracts: 0.25 or 0,25 SCU.",
                   "<b>Read from screen</b> (optional, off by default): place the frame over the contract in mobiGlas "
                   "and click <b>Read</b> or press <b>Ctrl+Shift+R</b>. Windows' text recognition fills in the form. The reward "
                   "is read by the app's own digit reader, which learns from the contracts you add and the payouts.",
                   "A line with something missing can't be added, and the planner warns before an 11th active contract."])]
_blk = side(img, right, 74 * mm, cap="A Senior Rank waste contract with three pick-ups and one drop-off.")
s.append(KeepTogether([P("Add contract", h2), _blk]))

s.append(PageBreak())
img = framed(pic("lg_contracts_c.png", width=74 * mm))
right = [P("Active contracts first, with cargo, progress and reward."),
         *bullets(["<b>Edit</b> puts a contract back in the form to correct any detail, also how much has been picked "
                   "up and delivered. Cargo on board and earnings follow the change.",
                   "<b>End ▾</b> → <b>Abandon contract</b>, <b>Failed (bugged)</b> or <b>Completed</b>. The contract "
                   "leaves the route; what it earned so far stays.",
                   "<b>Ended contracts</b> are listed below: green completed (with the payout), grey abandoned, red "
                   "failed. <b>Restore</b> makes one active again; <b>Forget</b> deletes it.",
                   "With the Game.log option on, hand-ins, abandoning, disconnects, the AFK log-out and going back to "
                   "the menu end contracts here by themselves, because the game drops them too."])]
_blk = side(img, right, 74 * mm, cap="Three active contracts; four handed in and one abandoned.")
s.append(KeepTogether([P("Contracts", h2), _blk]))

s.append(PageBreak())
img = framed(pic("lg_ship_controls_c.png", width=74 * mm))
right = [P("Ship and location", h3),
         *bullets(["<b>You are at</b> and <b>Ship</b> follow the game while N.I.X. Economy is connected. You can pick "
                   "something else; it follows again when you move or change ship.",
                   "<b>Cargo SCU</b> and <b>Fuel tank</b> come from the game's values for your ship (Hull C: "
                   "4,608 SCU and a 21.9 SCU quantum tank). Cargo is the cargo grid only, not ore "
                   "pods or a salvage ship's buffer. A value you type is remembered; <b>↺ Use game values</b> "
                   "undoes it.",
                   "<b>Fuel now</b> is read from the ship while you sit in the pilot seat.",
                   "<b>Quantum drive</b>: the drives that fit your ship's size, its standard drive first. The game doesn't "
                   "tell which one is fitted, so pick yours if you have swapped it. It is remembered for each ship.",
                   "Each quantum jump measures the real fuel use per Gm for your ship and drive (24.6 mSCU/Gm here) and "
                   "the real distance between the two places."]),
         P("Controls", h3),
         *bullets(["<b>Backup</b> / <b>Restore</b>: save or load all planner data. Restore also accepts a backup from the "
                   "earlier web version.",
                   "<b>Report</b>: a summary file. <b>Reset</b>: clears contracts, earnings and log, keeps ship settings "
                   "and measured routes.",
                   "<b>Always on top</b>, <b>Hide title bar</b>, <b>Opacity</b> and the <b>show/hide key</b>."]),
         P("Log", h3),
         P("What happened this session: contracts added, loaded, paid, abandoned, measured jumps and route changes.")]
_blk = side(img, right, 74 * mm, cap="Hull C at Everus Harbor with a measured fuel use.")
s.append(KeepTogether([P("Ship and location, Controls", h2), _blk]))

s.append(PageBreak())
# ---------------------------------------------------------------- 8 a run
s += section("8", "A hauling run, step by step")
s.append(P("This is how the simulated session of 23 December goes in practice, with <b>Pick-up points from Game.log</b> on."))
s += steps([
    "<b>Start the game and N.I.X. Economy.</b> Wait for ● Connected. Press <b>Ctrl+Shift+L</b> to show N.I.X. Logistics.",
    "<b>Accept contracts in mobiGlas.</b> They appear under <i>From the game</i>. For each: <b>Fill form</b>, type the "
    "reward, <b>Add contract</b>. Mind the 10-slot limit shown in the overview.",
    "<b>Check the route.</b> It starts where you are (Port Tressler) and orders the stops. Change it with ▲▼ if you "
    "prefer, or <b>↻ Reset route</b> to go back to the planner's order.",
    "<b>Fold the window</b> with ▴. The one-line bar tells you the next stop: <i>Port Tressler: Load 22 Pressurized Ice, "
    "Load 512 Waste, Load 296 Pressurized Ice</i>.",
    "<b>Load at the freight elevator.</b> When the game finishes a pick-up, the cargo counts as on board by itself. If "
    "loading stops halfway, use <b>Done ✓</b> and type what actually came on board.",
    "<b>Fly.</b> In the pilot seat, fuel is read from the ship and each quantum jump is measured. If you go somewhere "
    "else than planned, the route follows you.",
    "<b>Deliver and hand in.</b> The game's payout ends the contract as completed with the real amount: +52,250, "
    "+127,250, +165,250, and +188,250 for the hydrogen run that was only partly delivered.",
    "<b>A contract that won't work</b> (cargo error, nothing to load): <b>End ▾ → Failed (bugged)</b> or "
    "<b>Abandon contract</b>, and abandon it in mobiGlas too.",
    "<b>Logging out.</b> Going back to the menu or being logged out for AFK ends the contracts you had, in the game and in "
    "the planner. Next session starts clean.",
])
s.append(Spacer(1, 6))
s.append(callout("Cargo bugs", "Hauling still has game bugs: cargo managers that stop loading, elevators that refuse "
                               "cargo, contracts that can't be completed. The planner can't see crates, only what the "
                               "game logs. When something looks wrong, <b>Edit</b> the contract with what you actually have "
                               "on board, or end it."))

# ---------------------------------------------------------------- 9
s += [Spacer(1, 6), mark(P("9  What happens by itself, and what you do", h2), "9")]
s.append(table([
    ["", "By itself", "You do it"],
    ["Location and ship", "Followed from telemetry", "Pick another if you want to plan ahead"],
    ["Quantum fuel", "Read while you sit in the pilot seat", "Type it if you are not seated"],
    ["Fuel use and distances", "Measured on every quantum jump", "—"],
    ["New contracts", "Listed under <i>From the game</i>*", "Fill form, type the reward, Add contract"],
    ["Loading / unloading", "Finished pick-ups and drop-offs count by themselves*", "Done ✓ or Edit when loading stops halfway"],
    ["Hand-ins", "Completed, with the game's payout*", "—"],
    ["Abandon / disconnect / menu", "Contracts end as abandoned*", "End ▾ for a contract you give up on"],
    ["Places, ships, titles, commodities", "Learned as you meet them", "Type a name the app doesn't know yet"],
], [44 * mm, (W - 44 * mm) / 2, (W - 44 * mm) / 2]))
s.append(P("* Needs <b>Pick-up points from Game.log</b>.", small))

# ---------------------------------------------------------------- 10
s.append(PageBreak())
s += section("10", "Data, privacy and rules")
s.append(P("Everything stays <b>on your own PC</b>. Nothing is shared with N.I.X., the author or anyone else, and "
           "telemetry is never pooled across players. The app only talks to the game's telemetry service on your own "
           "computer (127.0.0.1:2942)."))
s.append(table([
    ["File (in the app folder)", "Contains"],
    ["economy.db", "Your balance changes, sessions with character name, tracked contracts, deaths and respawns"],
    ["config.json", "Your settings and your <b>telemetry passphrase</b>. Don't share it."],
    ["logistics.json", "N.I.X. Logistics: contracts, route, earnings, log, ship settings, measured fuel use and distances"],
    ["knowledge.json", "What the app has learned: places and their positions relative to a planet or moon, ships, contract "
                       "titles, commodities, which old logs it has read"],
    ["history.html", "The history pages, made when you click History"],
    ["contract_read.png / .txt", "Only with <i>Read contracts from the screen</i> on: the picture and text of the last "
                                 "contract you read"],
    ["glyphs.json", "Only with <i>Read contracts from the screen</i> on: the game's digits as the reader has learned "
                    "them from your contracts"],
    ["Game.log, logbackups", "Only with the option on. Read only; what is learned goes into knowledge.json."],
], [42 * mm, W - 42 * mm]))
s.append(Spacer(1, 4))
s.append(P("To delete everything, close the app and delete those files, or the whole folder. When updating, unzip the new "
           "version over the old folder: your data files are kept."))
s.append(P("Rules", h3))
s.append(P("The app follows the <i>Star Citizen Developer Terms and Licence</i>: it is free and non-commercial, for Star "
           "Citizen only, only reads data about the player using it, keeps that data on the player's own device, and "
           "never triggers game actions or automates gameplay. By default it uses only the interface RSI provides for "
           "third-party tools; the Game.log option is your own choice (section 6)."))
s.append(P("Star Citizen, Squadron 42, Roberts Space Industries, Cloud Imperium and related names and logos are trademarks "
           "of Cloud Imperium Games. This project is for Star Citizen, but is not affiliated with it. N.I.X. Economy is "
           "unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud "
           "Imperium Games.", small))

# ---------------------------------------------------------------- 11
s += [PageBreak(), mark(P("11  Limits and troubleshooting", h2), "11")]
s.append(P("Limits", h3))
s += bullets([
    "The game reports only your <b>balance</b>, not a list of transactions: item names, prices and quantities are not "
    "available. Balance changes within about 2 seconds become one transaction.",
    "Only the <b>tracked</b> contract is visible through telemetry; contract rewards and cargo amounts are not.",
    "Fuel and quantum jumps are only reported while you sit in the <b>pilot seat</b>.",
    "Game.log says <i>that</i> loading happened and when an objective is finished, not <i>how many</i> SCU.",
    "The telemetry interface and the log can change between patches; the app may then need an update.",
])
s.append(P("Troubleshooting", h3))
s.append(table([
    ["Problem", "What to do"],
    ["“Windows protected your PC”", "More info → Run anyway."],
    ["Status: <i>Waiting for the game</i>", "Start Star Citizen and check the telemetry settings (section 2)."],
    ["Status: <i>Wrong passphrase</i>", "Copy the passphrase from the game again. If you made a new one, use that."],
    ["Balance shows — aUEC", "The game sends your balance once you are in the game world, not in the main menu."],
    ["Ctrl+Shift+L does nothing", "Another program may use it. Choose another key under Logistics → Controls "
                                  "(e.g. Ctrl+Alt+L) and click Apply."],
    ["Logistics shows cargo that isn't on board", "The game may have stopped loading. Edit the contract with what you "
                                                   "really have, or End it."],
    ["Window too big or small", "Ctrl + mouse wheel over it, or type a size in the % box."],
], [58 * mm, W - 58 * mm]))
s.append(Spacer(1, 6))
s.append(P("Questions and problems: open an issue on the repository's <b>Issues</b> page. Never post your passphrase or "
           "your economy.db there.", small))

doc.build(s)
json.dump(Doc.seen, open(PAGES_FILE, "w"))
print("written", OUT, Doc.seen)
