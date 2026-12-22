"""Builds history.html from economy.db: balance over time, net per day, categories, locations, contracts, sessions.

All text comes from the language files (see i18n.py). The page is written next to this file and opened in the
default browser. The charting library is bundled in vendor/, so the page works offline and loads nothing
from the internet.
"""
import datetime as dt
import html
import json
import os
import re
import webbrowser

import i18n
from economy_core import APP_DIR, Database, load_config
from i18n import fmt_number
from paths import RESOURCE_DIR

OUTPUT_PATH = os.path.join(APP_DIR, "history.html")
VENDOR_DIR = os.path.join(RESOURCE_DIR, "vendor")
CHART_FILES = ["chart.umd.min.js", "chartjs-adapter-date-fns.bundle.min.js"]

TEXT_KEYS = [
    "h_page_title", "app_title", "h_balance_now", "h_income_total", "h_expenses_total", "h_net", "h_playtime",
    "h_net_per_hour", "h_balance_over_time", "h_per_day", "h_sessions", "h_by_category", "h_by_location",
    "h_best_contracts", "h_tracked_contracts", "h_transactions", "h_col_start", "h_col_duration", "h_col_income",
    "h_col_expenses", "h_col_net", "h_col_per_hour", "h_col_transactions", "h_col_category", "h_col_count",
    "h_col_in", "h_col_out", "h_col_location", "h_col_contract", "h_col_paid", "h_col_started", "h_col_giver",
    "h_col_objectives", "h_col_status", "h_col_time", "h_col_amount", "h_col_vehicle", "h_col_balance_after"]


def _script_tags():
    tags = []
    for name in CHART_FILES:
        path = os.path.join(VENDOR_DIR, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                tags.append(f"<script>{f.read()}</script>")
    return "\n".join(tags)


def page_path(player=None):
    """history.html for all characters, history_<name>.html for one character."""
    if not player:
        return OUTPUT_PATH
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", player)
    return os.path.join(APP_DIR, f"history_{safe}.html")


def characters(db):
    return [r["player"] for r in db.query(
        "SELECT player, MAX(start_ts) AS last FROM sessions WHERE player <> '' GROUP BY player ORDER BY last DESC")]


def build_all(db=None, open_browser=True, current_player=None):
    """Writes one page for all characters and one per character; opens the current character's page."""
    db = db or Database()
    players = characters(db)
    build(db, None, players)
    for p in players:
        build(db, p, players)
    target = page_path(current_player) if current_player in players else page_path(None)
    if open_browser:
        webbrowser.open("file:///" + target.replace("\\", "/"))
    return target


def build(db=None, player=None, players=None, output_path=None):
    db = db or Database()
    players = players if players is not None else characters(db)
    output_path = output_path or page_path(player)
    T = {k: html.escape(i18n.t(k)) for k in TEXT_KEYS}
    if player:
        where, args = "WHERE session_id IN (SELECT id FROM sessions WHERE player=?)", (player,)
        txs = db.query(f"SELECT * FROM transactions {where} ORDER BY ts", args)
        sessions = db.query("SELECT * FROM sessions WHERE player=? ORDER BY start_ts DESC", args)
        contracts = db.query(f"SELECT * FROM contracts {where} ORDER BY start_ts DESC LIMIT 100", args)
    else:
        txs = db.query("SELECT * FROM transactions ORDER BY ts")
        sessions = db.query("SELECT * FROM sessions ORDER BY start_ts DESC")
        contracts = db.query("SELECT * FROM contracts ORDER BY start_ts DESC LIMIT 100")

    # navigation between characters (only shown when there is more than one)
    nav = ""
    if len(players) > 1:
        links = [(None, i18n.t("h_all_characters"))] + [(p, p) for p in players]
        nav = '<div class="nav">' + "".join(
            f'<a class="{"on" if p == player else ""}" href="{os.path.basename(page_path(p))}">{html.escape(label)}</a>'
            for p, label in links) + "</div>"

    balance_points = [{"x": int(tx["ts"] * 1000), "y": tx["balance_after"]} for tx in txs]
    per_day = {}
    for tx in txs:
        day = dt.date.fromtimestamp(tx["ts"]).isoformat()
        totals = per_day.setdefault(day, [0, 0])
        totals[0 if tx["amount"] > 0 else 1] += tx["amount"]
    days = sorted(per_day)
    per_category, per_location = {}, {}
    for tx in txs:
        c = per_category.setdefault(tx["category"], [0, 0, 0])
        c[0 if tx["amount"] > 0 else 1] += tx["amount"]
        c[2] += 1
        place = (tx["location"] or "").split(" › ")[-1] or i18n.t("h_unknown")
        p = per_location.setdefault(place, [0, 0])
        p[0 if tx["amount"] > 0 else 1] += tx["amount"]

    income = sum(tx["amount"] for tx in txs if tx["amount"] > 0)
    expenses = sum(tx["amount"] for tx in txs if tx["amount"] < 0)
    playtime = sum(max((s["end_ts"] or s["start_ts"]) - s["start_ts"], 0) for s in sessions)
    balance_now = txs[-1]["balance_after"] if txs else (sessions[0]["end_balance"] if sessions else 0)

    def row(cells):
        return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"

    def amount(n):
        return f"<span class='{'pos' if n > 0 else 'neg' if n < 0 else ''}'>{fmt_number(n, True)}</span>"

    session_rows = []
    for s in sessions[:50]:
        sm = db.session_summary(s["id"])
        session_rows.append(row([i18n.fmt_time(s["start_ts"]), i18n.fmt_duration(sm["duration_s"]), amount(sm["income"]),
                                 amount(sm["expenses"]), amount(sm["net"]), amount(round(sm["per_hour"])), sm["count"]]))
    category_rows = [row([html.escape(i18n.category_name(k)), v[2], amount(v[0]), amount(v[1]), amount(v[0] + v[1])])
                     for k, v in sorted(per_category.items(), key=lambda kv: -(kv[1][0] + kv[1][1]))]
    location_rows = [row([html.escape(k), amount(v[0]), amount(v[1]), amount(v[0] + v[1])])
                     for k, v in sorted(per_location.items(), key=lambda kv: -(kv[1][0] + kv[1][1]))[:25]]
    paid = {}
    for tx in txs:
        if tx["category"] == "contract" and tx["contract_title"]:
            paid[tx["contract_title"]] = paid.get(tx["contract_title"], 0) + tx["amount"]
    contract_rows = []
    for c in contracts:
        if not c["end_ts"]:
            status = i18n.t("status_active")
        elif c["expired"]:
            status = i18n.t("status_expired")
        elif c["objectives_total"] and c["objectives_done"] >= c["objectives_total"]:
            status = i18n.t("status_completed")
        else:
            status = i18n.t("status_ended")
        contract_rows.append(row([i18n.fmt_time(c["start_ts"]), html.escape(c["title"] or ""), html.escape(c["giver"] or ""),
                                  f"{c['objectives_done']}/{c['objectives_total']}", status]))
    best_rows = [row([html.escape(name), amount(total)]) for name, total in sorted(paid.items(), key=lambda kv: -kv[1])[:15]]
    tx_rows = [row([i18n.fmt_time(tx["ts"]), amount(tx["amount"]), html.escape(i18n.category_name(tx["category"])),
                    html.escape(tx["contract_title"] if tx["category"] == "contract" else ""),
                    html.escape(tx["location"] or ""),
                    html.escape(tx["vehicle"] or i18n.locomotion_name(tx["locomotion"])), fmt_number(tx["balance_after"])])
               for tx in reversed(txs[-300:])]

    data = {"balance": balance_points, "days": days,
            "dayIncome": [per_day[d][0] for d in days], "dayExpenses": [per_day[d][1] for d in days],
            "locale": i18n.t("_number_locale"), "dateFormat": i18n.t("_chart_date"),
            "lBalance": i18n.t("h_balance"), "lIncome": i18n.t("h_col_income"), "lExpenses": i18n.t("h_col_expenses")}
    generated = html.escape(i18n.t("h_generated", time=i18n.fmt_time(dt.datetime.now().timestamp()),
                                   tx=len(txs), sessions=len(sessions)))
    net_per_hour = round((income + expenses) / (playtime / 3600)) if playtime > 60 else 0

    page = f"""<!DOCTYPE html>
<html lang="{i18n.language()}"><head><meta charset="utf-8"><title>{T['h_page_title']}</title>
{_script_tags()}
<style>
 body{{background:#0b0f14;color:#d6dde6;font:14px/1.4 "Segoe UI",system-ui,sans-serif;margin:0;padding:24px 32px}}
 h1{{color:#f2b544;font-weight:600;letter-spacing:.06em;margin:0 0 4px}} h2{{color:#f2b544;font-size:15px;letter-spacing:.08em;
 text-transform:uppercase;margin:28px 0 10px}} .sub{{color:#7d8a99;margin-bottom:18px}}
 .cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}}
 .card{{background:#121922;border:1px solid #1f2a36;border-radius:6px;padding:12px 14px}}
 .card .l{{color:#7d8a99;font-size:12px;text-transform:uppercase;letter-spacing:.06em}} .card .v{{font-size:22px;font-weight:600;margin-top:4px}}
 .grid{{display:grid;grid-template-columns:1fr 1fr;gap:18px}} @media(max-width:1100px){{.grid{{grid-template-columns:1fr}}}}
 .box{{background:#121922;border:1px solid #1f2a36;border-radius:6px;padding:14px}}
 table{{width:100%;border-collapse:collapse;font-size:13px}} th{{text-align:left;color:#7d8a99;font-weight:500;
 border-bottom:1px solid #1f2a36;padding:6px}} td{{padding:5px 6px;border-bottom:1px solid #161f29}}
 .pos{{color:#3ddc97}} .neg{{color:#ff6b6b}} canvas{{max-height:300px}}
 .nav{{margin:0 0 18px}} .nav a{{display:inline-block;margin:0 6px 6px 0;padding:5px 12px;border:1px solid #1f2a36;border-radius:14px;
 color:#d6dde6;text-decoration:none;font-size:13px}} .nav a.on{{background:#f2b544;color:#0b0f14;border-color:#f2b544}}
</style></head><body>
<h1>{T['app_title']}{(' · ' + html.escape(player)) if player else ''}</h1><div class="sub">{generated}</div>
{nav}
<div class="cards">
 <div class="card"><div class="l">{T['h_balance_now']}</div><div class="v">{fmt_number(balance_now)} aUEC</div></div>
 <div class="card"><div class="l">{T['h_income_total']}</div><div class="v pos">{fmt_number(income, True)}</div></div>
 <div class="card"><div class="l">{T['h_expenses_total']}</div><div class="v neg">{fmt_number(expenses, True)}</div></div>
 <div class="card"><div class="l">{T['h_net']}</div><div class="v">{amount(income + expenses)}</div></div>
 <div class="card"><div class="l">{T['h_playtime']}</div><div class="v">{i18n.fmt_duration(playtime)}</div></div>
 <div class="card"><div class="l">{T['h_net_per_hour']}</div><div class="v">{amount(net_per_hour)}</div></div>
</div>
<div class="grid">
 <div><h2>{T['h_balance_over_time']}</h2><div class="box"><canvas id="balance"></canvas></div></div>
 <div><h2>{T['h_per_day']}</h2><div class="box"><canvas id="perday"></canvas></div></div>
</div>
<h2>{T['h_sessions']}</h2><div class="box"><table><tr><th>{T['h_col_start']}</th><th>{T['h_col_duration']}</th><th>{T['h_col_income']}</th><th>{T['h_col_expenses']}</th><th>{T['h_col_net']}</th><th>{T['h_col_per_hour']}</th><th>{T['h_col_transactions']}</th></tr>{''.join(session_rows)}</table></div>
<div class="grid">
 <div><h2>{T['h_by_category']}</h2><div class="box"><table><tr><th>{T['h_col_category']}</th><th>{T['h_col_count']}</th><th>{T['h_col_in']}</th><th>{T['h_col_out']}</th><th>{T['h_col_net']}</th></tr>{''.join(category_rows)}</table></div></div>
 <div><h2>{T['h_by_location']}</h2><div class="box"><table><tr><th>{T['h_col_location']}</th><th>{T['h_col_in']}</th><th>{T['h_col_out']}</th><th>{T['h_col_net']}</th></tr>{''.join(location_rows)}</table></div></div>
</div>
<div class="grid">
 <div><h2>{T['h_best_contracts']}</h2><div class="box"><table><tr><th>{T['h_col_contract']}</th><th>{T['h_col_paid']}</th></tr>{''.join(best_rows)}</table></div></div>
 <div><h2>{T['h_tracked_contracts']}</h2><div class="box"><table><tr><th>{T['h_col_started']}</th><th>{T['h_col_contract']}</th><th>{T['h_col_giver']}</th><th>{T['h_col_objectives']}</th><th>{T['h_col_status']}</th></tr>{''.join(contract_rows)}</table></div></div>
</div>
<h2>{T['h_transactions']}</h2><div class="box"><table><tr><th>{T['h_col_time']}</th><th>{T['h_col_amount']}</th><th>{T['h_col_category']}</th><th>{T['h_col_contract']}</th><th>{T['h_col_location']}</th><th>{T['h_col_vehicle']}</th><th>{T['h_col_balance_after']}</th></tr>{''.join(tx_rows)}</table></div>
<script>
const D = {json.dumps(data)};
const fmt = v => Math.round(v).toLocaleString(D.locale);
if (window.Chart) {{
 Chart.defaults.color = '#7d8a99'; Chart.defaults.borderColor = '#1f2a36';
 new Chart(document.getElementById('balance'), {{type:'line', data:{{datasets:[{{label:D.lBalance, data:D.balance, stepped:true,
   borderColor:'#f2b544', backgroundColor:'rgba(242,181,68,.12)', fill:true, pointRadius:0, borderWidth:2}}]}},
   options:{{plugins:{{legend:{{display:false}}, tooltip:{{callbacks:{{label:c=>fmt(c.parsed.y)+' aUEC'}}}}}},
   scales:{{x:{{type:'time', time:{{tooltipFormat:D.dateFormat}}}}, y:{{ticks:{{callback:fmt}}}}}}}}}});
 new Chart(document.getElementById('perday'), {{type:'bar', data:{{labels:D.days, datasets:[
   {{label:D.lIncome, data:D.dayIncome, backgroundColor:'#3ddc97'}}, {{label:D.lExpenses, data:D.dayExpenses, backgroundColor:'#ff6b6b'}}]}},
   options:{{scales:{{x:{{stacked:true}}, y:{{stacked:true, ticks:{{callback:fmt}}}}}},
   plugins:{{tooltip:{{callbacks:{{label:c=>c.dataset.label+': '+fmt(c.parsed.y)}}}}}}}}}});
}}
</script></body></html>"""
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(page)
    return output_path


if __name__ == "__main__":
    i18n.set_language(load_config().get("language", "en"))
    build_all()
