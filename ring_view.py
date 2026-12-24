#!/usr/bin/env python3
"""Analyst ring view: one self-contained HTML page, one flagged cluster per screen.

    python3 ring_view.py --apps testcases/applications.csv --scores scores.csv --out report/ring_view.html

Reads only the detector's output and the applications, and reuses run.py's entity resolution.
"""
import argparse, html, math, os
from collections import defaultdict
import run as det

ACCT, SIMC, DEVC = "#b45309", "#0f766e", "#6d28d9"


def inr(x):
    s = str(int(x))
    if len(s) <= 3:
        return "\u20b9" + s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return "\u20b9" + ",".join(parts + [tail])


def span_text(h):
    return "%d hours" % round(h) if h < 48 else "%.0f days" % (h / 24)


def analyse(rows):
    res = det.analyse_cluster(rows)
    n, person, t = res["n"], res["person"], res["t"]
    grp = defaultdict(list)
    for i in range(n):
        grp[person[i]].append(i)
    variant = {i for i, v in enumerate(res["variant"]) if v}
    ents = []
    for kind, key, colour, max_hh in (
        ("Payout account", "acct", ACCT, 3),
        ("SIM", "sim", SIMC, 4),
        ("Device", "dev", DEVC, 4),
    ):
        vals = res[key]
        d = defaultdict(list)
        for i, v in enumerate(vals):
            if v:
                d[v].append(i)
        for v, m in sorted(d.items()):
            if len(m) >= 2:
                reps = {}
                for i in m:
                    reps.setdefault(person[i], i)
                hh = det.is_household(
                    list(reps.values()), res["pin"], res["long_tk"], max_hh
                )
                ents.append({
                    "kind": kind, "id": v, "members": m, "colour": colour,
                    "people": len(reps), "household": hh,
                })
    return {"groups": list(grp.values()), "variant": variant, "ents": ents, "t": t, "res": res}


def headline(rows, a):
    n, span = len(rows), (max(a["t"]) - min(a["t"]))
    acc = [e for e in a["ents"] if e["kind"] == "Payout account" and e["people"] >= 2 and not e["household"]]
    sims = [e for e in a["ents"] if e["kind"] == "SIM" and e["people"] >= 2 and not e["household"]]
    devs = [e for e in a["ents"] if e["kind"] == "Device" and e["people"] >= 2 and not e["household"]]
    big_acc = max(acc, key=lambda e: e["people"], default=None)
    big_dev = max(devs, key=lambda e: e["people"], default=None)
    big_sim = max(sims, key=lambda e: e["people"], default=None)
    biggest_person = max(a["groups"], key=len)
    if big_acc and big_acc["people"] >= 3:
        return ("%d different people were paid out to one bank account" % big_acc["people"],
                "%d applications in this ring, all inside %s." % (n, span_text(span)))
    if len(acc) >= 3 and not devs and not sims:
        return ("%d pairs of people share payout accounts, all inside %s" % (len(acc), span_text(span)),
                "No single account links the ring, but rotating pairs cluster tightly: %d applications." % n)
    if big_dev and big_dev["people"] >= 4 and len(acc) <= 1 and len(sims) <= 1:
        return ("One phone submitted %d applications across %d different people" % (len(big_dev["members"]), big_dev["people"]),
                "%d applications in this ring, over %s." % (n, span_text(span)))
    if len(acc) >= 1 and len(sims) >= 1 and len(devs) >= 1:
        return ("%d applications form a linked chain across accounts, SIMs and phones" % n,
                "Connected hop-by-hop across %d shared entities over %s." % (len(acc) + len(sims) + len(devs), span_text(span)))
    if big_sim and big_sim["people"] >= 3:
        return ("One SIM card was used by %d different people" % big_sim["people"],
                "%d applications in this ring, over %s." % (n, span_text(span)))
    if len(biggest_person) >= 4:
        return ("One person appears %d times under slightly different details" % len(biggest_person),
                "%d applications in this ring, over %s. Names or birth dates change a little each time." % (n, span_text(span)))
    return ("%d applications look like one organised ring" % n,
            "Linked by shared accounts, SIMs or devices over %s." % span_text(span))


def graph(rows, a):
    n, W, H = len(rows), 640, 520
    cx, cy, R = W / 2, H / 2, 205
    order = sorted(range(n), key=lambda i: (a["t"][i], i))
    pos = {}
    for k, i in enumerate(order):
        ang = -math.pi / 2 + 2 * math.pi * k / n
        pos[i] = (cx + R * math.cos(ang), cy + R * math.sin(ang))
    s = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Graph of applications and shared entities">' % (W, H)]
    for g in a["groups"]:
        g = sorted(g, key=lambda i: (a["t"][i], i))
        for x, y in zip(g, g[1:]):
            s.append('<line x1="%.0f" y1="%.0f" x2="%.0f" y2="%.0f" class="same"/>' % (pos[x] + pos[y]))
    epos = []
    for e in a["ents"]:
        mx = sum(pos[i][0] for i in e["members"]) / len(e["members"])
        my = sum(pos[i][1] for i in e["members"]) / len(e["members"])
        ex, ey = cx + (mx - cx) * 0.5, cy + (my - cy) * 0.5
        epos.append((ex, ey))
        for i in e["members"]:
            s.append('<line x1="%.0f" y1="%.0f" x2="%.0f" y2="%.0f" stroke="%s" class="link"/>' % (ex, ey, pos[i][0], pos[i][1], e["colour"]))
    for i in range(n):
        cls = "app alt" if i in a["variant"] else "app"
        s.append('<circle cx="%.0f" cy="%.0f" r="8" class="%s"><title>%s \u00b7 %s \u00b7 %s</title></circle>' % (
            pos[i][0], pos[i][1], cls, html.escape(rows[i]["application_id"]), html.escape(rows[i]["name"]), rows[i]["ts"][:16].replace("T", " ")))
    for e, (ex, ey) in zip(a["ents"], epos):
        r = 9 + min(len(e["members"]), 14)
        s.append('<rect x="%.0f" y="%.0f" width="%d" height="%d" rx="4" fill="%s" class="ent"><title>%s %s \u00b7 %d applications</title></rect>' % (
            ex - r / 2 - 4, ey - r / 2 - 4, r + 8, r + 8, e["colour"], e["kind"], html.escape(e["id"][:10]), len(e["members"])))
        s.append('<text x="%.0f" y="%.0f" class="entx">%d</text>' % (ex, ey + 4, len(e["members"])))
    s.append("</svg>")
    return "".join(s)


def section(rid, rows, k):
    a = analyse(rows)
    head, sub = headline(rows, a)
    span = max(a["t"]) - min(a["t"])
    total = sum(int(float(r["amount"])) for r in rows)
    shared_ids = {e["id"] for e in a["ents"] if len(e["members"]) >= 2}

    reasons = []
    pay = [e for e in a["ents"] if e["kind"] == "Payout account" and e["people"] >= 2 and not e["household"]]
    if pay:
        reasons.append("%d payout account%s used by more than one person (up to %d people on one)." % (
            len(pay), "" if len(pay) == 1 else "s", max(e["people"] for e in pay)))
    for kind, word in (("SIM", "SIM card"), ("Device", "phone")):
        m = [e for e in a["ents"] if e["kind"] == kind and not e["household"]]
        if m:
            reasons.append("%d %s%s reused across applications (up to %d times)." % (
                len(m), word, "" if len(m) == 1 else "s", max(len(e["members"]) for e in m)))
    if a["variant"]:
        reasons.append("%d applications have a name or birth date that differs slightly from another application by the same person." % len(a["variant"]))
    reasons.append("All applications arrived within %s." % span_text(span))

    ents_sorted = sorted(a["ents"], key=lambda e: (-len(e["members"]), e["kind"], e["id"]))
    ent_rows = "".join(
        '<tr><td><span class="sw" style="background:%s"></span>%s</td><td class="mono">%s</td><td>%d</td><td>%d</td></tr>' % (
            e["colour"], e["kind"], html.escape(e["id"][:10]), len(e["members"]), e["people"])
        for e in ents_sorted[:10]
    ) or '<tr><td colspan="4">No exact shared identifiers: linked by similar names and birth dates only.</td></tr>'
    if len(ents_sorted) > 10:
        ent_rows += '<tr><td colspan="4" class="more">+ %d more shared entities</td></tr>' % (len(ents_sorted) - 10)

    def chip(val, colour):
        short = html.escape(val[:6]) if val else "\u2014"
        if val in shared_ids:
            return '<span class="chip" style="border-color:%s;color:%s">%s</span>' % (colour, colour, short)
        return '<span class="dim">%s</span>' % short

    order = sorted(range(len(rows)), key=lambda i: (a["t"][i], i))
    app_rows = "".join(
        '<tr><td class="mono">%s</td><td>%s</td><td%s>%s</td><td%s>%s</td><td>%s</td>'
        '<td class="mono">%s</td><td class="mono">%s</td><td class="mono">%s</td><td class="mono">%s</td>'
        '<td>%s</td><td class="num">%s</td><td class="num">%.2f</td></tr>' % (
            html.escape(rows[i]["application_id"]), rows[i]["ts"][:16].replace("T", " "),
            ' class="alt"' if i in a["variant"] else "", html.escape(rows[i]["name"]),
            ' class="alt"' if i in a["variant"] else "", html.escape(rows[i]["dob"]), html.escape(rows[i]["pin_code"]),
            chip(a["res"]["acct"][i], ACCT), chip(a["res"]["sim"][i], SIMC), chip(a["res"]["dev"][i], DEVC),
            html.escape(a["res"]["ifsc"][i] or "\u2014"), html.escape(rows[i].get("channel", "")),
            inr(float(rows[i]["amount"])), float(rows[i]["fraud_score"])) for i in order)

    return ('<section id="r%d" %s><h1>%s</h1><p class="sub">%s</p>'
            '<div class="stats"><div><b>%d</b>applications</div><div><b>%s</b>requested in total</div><div><b>%s</b>between first and last</div></div>'
            '<div class="cols"><div><div class="graphbox">%s</div>'
            '<p class="legend"><span class="dot"></span>application <span class="dot alt"></span>details altered '
            '<span class="sw" style="background:%s"></span>account <span class="sw" style="background:%s"></span>SIM '
            '<span class="sw" style="background:%s"></span>phone <span class="dash"></span>same person. '
            'Hover a circle for the name. Squares show how many applications share that entity.</p></div>'
            '<div><h2>Why it is flagged</h2><ul>%s</ul>'
            '<h2>Shared entities</h2><table><thead><tr><th>Type</th><th>Id</th><th>Applications</th><th>People</th></tr></thead><tbody>%s</tbody></table></div></div>'
            '<h2>Applications, in the order they arrived</h2><div class="scroll"><table>'
            '<thead><tr><th>Id</th><th>Time</th><th>Name</th><th>Date of birth</th><th>Pin</th>'
            '<th>Account</th><th>SIM</th><th>Phone</th><th>IFSC</th><th>Channel</th><th>Amount</th><th>Score</th></tr></thead>'
            '<tbody>%s</tbody></table></div></section>') % (
        k, "" if k == 0 else "hidden", html.escape(head), html.escape(sub), len(rows), inr(total), span_text(span),
        graph(rows, a), ACCT, SIMC, DEVC, "".join("<li>%s</li>" % html.escape(x) for x in reasons), ent_rows, app_rows)


CSS = """
:root{--bg:#f5f6f8;--panel:#fff;--ink:#14202b;--mut:#5b6b7a;--line:#d5dae0;--alt:#fde9c4;--node:#e8edf2;--same:#7a8896}
@media (prefers-color-scheme:dark){:root{--bg:#10171e;--panel:#18222c;--ink:#e8eef4;--mut:#9aabba;--line:#2c3947;--alt:#4a3a14;--node:#2a3744;--same:#8fa0af}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:20px 20px 48px}
.topbar{display:flex;gap:14px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin-bottom:18px;color:var(--mut)}
.pick{display:flex;gap:10px;align-items:center}select{font:inherit;padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--ink)}
.meta{font-size:13.5px}
h1{font-size:clamp(26px,4.2vw,38px);line-height:1.12;margin:6px 0 8px;letter-spacing:-.01em;max-width:26ch}
.sub{font-size:17px;color:var(--mut);margin:0 0 18px;max-width:62ch}
.stats{display:flex;gap:28px;flex-wrap:wrap;margin-bottom:22px}.stats div{color:var(--mut)}.stats b{display:block;font-size:22px;color:var(--ink)}
.cols{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:24px}@media(max-width:860px){.cols{grid-template-columns:1fr}}
.graphbox{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:6px}svg{width:100%;height:auto;display:block}
.app{fill:var(--node);stroke:var(--ink);stroke-width:1.4}.app.alt{fill:#f2b84b}.same{stroke:var(--same);stroke-width:1.3;stroke-dasharray:4 3;opacity:.8}.link{stroke-width:1.5;opacity:.55}
.ent{stroke:var(--panel);stroke-width:1.5}.entx{fill:#fff;font:700 11px system-ui;text-anchor:middle}
.legend{font-size:13px;color:var(--mut);margin:8px 2px}.dot{display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--node);border:1.4px solid var(--ink);margin:0 4px 0 8px}.dot.alt{background:#f2b84b}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 6px 0 8px;vertical-align:baseline}td .sw{margin-left:0}.dash{display:inline-block;width:18px;border-top:2px dashed var(--same);margin:0 4px 3px 8px}
h2{font-size:16px;margin:0 0 8px}ul{margin:0 0 20px;padding-left:20px}li{margin-bottom:5px}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);font-size:13px}th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}th{color:var(--mut);font-weight:600}
td.alt{background:var(--alt)}.mono{font-family:ui-monospace,Menlo,monospace;font-size:12px}.num{text-align:right}.scroll{overflow-x:auto;margin-bottom:12px}h2+.scroll{margin-top:0}
.chip{display:inline-block;border:1px solid;border-radius:4px;padding:0 5px;font-weight:600}.dim{color:var(--mut)}.more{color:var(--mut);font-style:italic}
section.hidden{display:none}section>h2{margin-top:26px}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apps", required=True)
    ap.add_argument("--scores", required=True)
    ap.add_argument("--out", default="report/ring_view.html")
    a = ap.parse_args()
    apps = {r["application_id"]: r for r in det.load(a.apps)}
    cl = defaultdict(list)
    for s in det.load(a.scores):
        if s["ring_id"]:
            r = dict(apps[s["application_id"]])
            r["fraud_score"] = s["fraud_score"]
            cl[s["ring_id"]].append(r)
    ordered = sorted(cl.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    total_apps = sum(len(rows) for _, rows in ordered)
    total_amt = sum(int(float(r["amount"])) for _, rows in ordered for r in rows)
    summary = "%d flagged rings \u00b7 %d applications \u00b7 %s total exposure" % (len(ordered), total_apps, inr(total_amt))
    opts = "".join('<option value="%d">%s \u00b7 %d applications</option>' % (k, html.escape(rid), len(rows)) for k, (rid, rows) in enumerate(ordered))
    secs = "".join(section(rid, rows, k) for k, (rid, rows) in enumerate(ordered)) or "<p>No ring flagged.</p>"
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Ring view</title><style>%s</style></head><body><main>'
            '<div class="topbar"><label class="pick">Flagged ring <select id="pick">%s</select></label><div class="meta">%s</div></div>%s</main>'
            '<script>document.getElementById("pick").addEventListener("change",function(e){document.querySelectorAll("section").forEach(function(s){s.classList.add("hidden")});'
            'document.getElementById("r"+e.target.value).classList.remove("hidden")});</script></body></html>') % (CSS, opts, html.escape(summary), secs)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    open(a.out, "w", encoding="utf-8").write(page)
    print("wrote %s with %d rings" % (a.out, len(ordered)))


if __name__ == "__main__":
    main()
