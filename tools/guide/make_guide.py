"""Rebuilds the player guide: docs/NIX-Economy-Player-Guide.pdf.

Run it after every change to the program that players can see (new features, changed buttons or texts,
a new version number), and commit the new PDF together with the change:

    python tools/guide/make_guide.py

What it does:
  1. copies the program to a throw-away folder (the repository and your own data are never touched),
  2. plays simulated sessions into the real program and screenshots its windows (shots.py),
  3. screenshots the history page in a headless browser,
  4. builds the PDF twice, the second time with the right page numbers in the contents (build_pdf.py).

Needs: Python 3.10+ with the packages in requirements.txt and tools/guide/requirements.txt; Google Chrome
or Playwright's Chromium; the DejaVu Sans font. On Linux also Xvfb (xvfb-run) and ImageMagick (import). On Windows the windows are screenshotted where they open, so leave the screen
alone while it runs and use 100 % display scaling.
The texts are in build_pdf.py, the simulated play data in shots.py.
"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PDF = os.path.join(REPO, "docs", "NIX-Economy-Player-Guide.pdf")
PERSONAL = {"config.json", "economy.db", "knowledge.json", "knowledge.json.tmp", "logistics.json",
            "logistics.json.tmp", "Game.log"}


def version():
    with open(os.path.join(REPO, "build_exe.bat"), encoding="utf-8") as f:
        m = re.search(r'set "VERSION=([^"]+)"', f.read())
    return m.group(1) if m else "dev"


def copy_program(dest):
    def skip(folder, names):
        drop = {".git", ".venv", "build", "dist", "docs", "tools", "__pycache__", "release"}
        return [n for n in names if n in drop or n in PERSONAL or n.startswith("history") and n.endswith(".html")
                or n.endswith((".zip", ".log"))]
    shutil.copytree(REPO, dest, ignore=skip)
    if not os.path.exists(os.path.join(dest, "gen", "sc", "game", "telemetry", "v1", "api_pb2.py")):
        os.makedirs(os.path.join(dest, "gen"), exist_ok=True)
        subprocess.run([sys.executable, "-m", "grpc_tools.protoc", "-Iproto", "--python_out=gen", "--grpc_python_out=gen",
                        "proto/sc/game/telemetry/v1/api.proto", "proto/sc/game/telemetry/v1/types.proto"],
                       cwd=dest, check=True)


def take_shots(env):
    cmd = [sys.executable, os.path.join(HERE, "shots.py")]
    if sys.platform != "win32" and not os.environ.get("DISPLAY"):
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1920x1200x24"] + cmd
    subprocess.run(cmd, env=env, check=True, timeout=300)


def shoot_history(app, img):
    """The history page for Locin, cut in two: the top (totals, charts, sessions) and the middle tables."""
    from playwright.sync_api import sync_playwright
    from PIL import Image
    page_file = os.path.join(app, "history_Locin.html")
    full = os.path.join(img, "history_full.png")
    with sync_playwright() as p:
        chrome = shutil.which("google-chrome") or shutil.which("chrome")
        browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"]) if chrome else p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 900}, device_scale_factor=1.5)
        page.goto("file:///" + page_file.replace("\\", "/").lstrip("/"))
        page.wait_for_timeout(1500)
        tops = page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('h2')]
                                 .map(h => [h.textContent.trim(), h.getBoundingClientRect().top + window.scrollY]))""")
        page.screenshot(path=full, full_page=True)
        browser.close()
    by_cat = next(v for k, v in tops.items() if k.startswith("By category"))
    trans = next(v for k, v in tops.items() if k.startswith("Transactions"))
    im = Image.open(full)
    cut1, cut2 = int((by_cat - 14) * 1.5), int((trans - 14) * 1.5)
    im.crop((0, 0, im.width, cut1)).save(os.path.join(img, "history_top.png"))
    im.crop((0, cut1, im.width, cut2)).save(os.path.join(img, "history_mid.png"))


def trim_logistics(img):
    """Cut the empty space under the content and the scrollbar off the Logistics screenshots."""
    from PIL import Image, ImageChops
    bg = (11, 15, 20)
    for name in ("lg_overview_route", "lg_game", "lg_add_multi", "lg_contracts", "lg_ship_controls"):
        im = Image.open(os.path.join(img, name + ".png")).convert("RGB")
        body = im.crop((0, 0, im.width - 16, im.height))
        mask = ImageChops.difference(body, Image.new("RGB", body.size, bg)).convert("L").point(lambda v: 255 if v > 12 else 0)
        bottom = min(im.height, mask.getbbox()[3] + 14)
        im.crop((0, 0, im.width - 14, bottom)).save(os.path.join(img, name + "_c.png"))


def main():
    os.makedirs(os.path.dirname(PDF), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nix-guide-") as tmp:
        app, img = os.path.join(tmp, "app"), os.path.join(tmp, "img")
        os.makedirs(img)
        copy_program(app)
        today = dt.date.today()
        env = dict(os.environ, NIX_GUIDE_APP=app, NIX_GUIDE_IMG=img, NIX_GUIDE_PDF=PDF, NIX_GUIDE_VERSION=version(),
                   NIX_GUIDE_MONTH=today.strftime("%B %Y"), PYTHONIOENCODING="utf-8")
        print("Taking screenshots ...", flush=True)
        take_shots(env)
        missing = [n for n in ("main", "main_compact", "lg_overview_route", "lg_game", "lg_add_multi", "lg_contracts",
                               "lg_ship_controls", "lg_log", "lg_folded", "lg_done")
                   if not os.path.exists(os.path.join(img, n + ".png"))]
        if missing:
            sys.exit("screenshots missing: " + ", ".join(missing))
        print("History page ...", flush=True)
        shoot_history(app, img)
        trim_logistics(img)
        print("Building the PDF ...", flush=True)
        for _ in range(2):     # the second build puts the right page numbers in the contents
            subprocess.run([sys.executable, os.path.join(HERE, "build_pdf.py")], env=env, check=True)
        with open(os.path.join(img, "pages.json")) as f:
            pages = json.load(f)
    print(f"Done: {PDF} (version {version()}, contents on pages {sorted(set(pages.values()))[0]}–{max(pages.values())})")


if __name__ == "__main__":
    main()
