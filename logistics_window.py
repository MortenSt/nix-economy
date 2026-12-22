"""Opens N.I.X. Logistics (the route, cargo and fuel planner) in its own window.

The page in logistics/ is served by a tiny web server that only listens on this PC (127.0.0.1), on a fixed
port so the page's saved data (kept by the browser for that address) is found again next time. The window is
Microsoft Edge (or Chrome) in app mode, without tabs or an address bar. Edge comes with Windows 10 and 11.
"""
import functools
import http.server
import json
import os
import shutil
import subprocess
import threading
import urllib.request
import webbrowser

from paths import RESOURCE_DIR

PORT = 47290                       # fixed: the browser keeps the page's data per address, port included
URL = f"http://127.0.0.1:{PORT}/index.html"
PAGE_DIR = os.path.join(RESOURCE_DIR, "logistics")
MARKER = "N.I.X. Logistics"        # used to recognise our own server if the port is already open

_server = None
_provider = None                   # returns what the planner may read: learned places, ships, open contracts
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


def set_provider(func):
    global _provider
    _provider = func


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.split("?")[0] == "/api/state":
            # only for pages opened from this PC's own address (stops other web sites reading it via DNS tricks)
            if self.headers.get("Host") not in ALLOWED_HOSTS:
                self.send_error(403)
                return
            try:
                body = json.dumps(_provider() if _provider else {}, ensure_ascii=False).encode("utf-8")
            except Exception:
                self.send_error(500)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/api/"):
            self.send_error(404)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")   # show a new version of the page straight after an update
        super().end_headers()


def ensure_server():
    """Starts the local server once. Returns True when the page can be reached."""
    global _server
    if _server is not None:
        return True
    try:
        handler = functools.partial(_QuietHandler, directory=PAGE_DIR)
        _server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    except OSError:
        # the port is taken: fine if it is our own page (for example a second copy of the app)
        try:
            with urllib.request.urlopen(URL, timeout=2) as r:
                return MARKER in r.read(4000).decode("utf-8", "replace")
        except OSError:
            return False
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    return True


def _app_browser():
    """Edge or Chrome, for a window without tabs and address bar."""
    env = os.environ
    candidates = [
        os.path.join(env.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(env.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(env.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(env.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(env.get("ProgramFiles(x86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(env.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return shutil.which("msedge") or shutil.which("chrome")


def open_window():
    """Opens the planner. Returns False if the local server could not be started."""
    if not ensure_server():
        return False
    browser = _app_browser()
    if browser:
        subprocess.Popen([browser, f"--app={URL}", "--window-size=1400,900"])
    else:
        webbrowser.open(URL)
    return True
