"""Turns README.md into README.html for the ready-made app package, so players can read it in any browser.

Used by build_exe.bat:  python tools/readme_html.py
"""
import os
import re

import markdown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STYLE = """
body{background:#0b0f14;color:#d6dde6;font:15px/1.6 "Segoe UI",system-ui,sans-serif;margin:0}
main{max-width:900px;margin:0 auto;padding:32px 28px 60px}
h1{color:#f2b544;font-size:32px;letter-spacing:.04em;margin:0 0 6px}
h2{color:#f2b544;font-size:19px;letter-spacing:.06em;text-transform:uppercase;margin:38px 0 12px;
   padding-bottom:6px;border-bottom:1px solid #1f2a36}
h3{color:#e8c77a;font-size:16px;margin:24px 0 8px}
a{color:#7fc4ff} strong{color:#fff} em{color:#b9c3cf}
code{background:#121922;border:1px solid #1f2a36;border-radius:4px;padding:1px 5px;font-size:13px}
table{border-collapse:collapse;width:100%;margin:10px 0 18px;font-size:14px}
th,td{text-align:left;vertical-align:top;padding:7px 10px;border-bottom:1px solid #1f2a36}
th{color:#7d8a99;font-weight:600;background:#0f151d}
tr:nth-child(even) td{background:#0e141b}
ol,ul{padding-left:22px} li{margin:3px 0}
"""


def main():
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        text = f.read()
    body = markdown.markdown(text, extensions=["tables", "toc", "sane_lists"])
    # links to the repository's own files point at the copies shipped with the app
    body = body.replace('href="LICENSE"', 'href="LICENSE.txt"')
    title = re.search(r"^# (.+)$", text, re.M).group(1)
    page = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>'
            f"<style>{STYLE}</style></head><body><main>{body}</main></body></html>")
    with open(os.path.join(ROOT, "README.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("README.html written")


if __name__ == "__main__":
    main()
