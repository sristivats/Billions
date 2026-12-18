#!/usr/bin/env python3
"""PS-02 One Person, Many Phones: ring detector (standard library only, deterministic, no network).

    python run.py --input applications.csv --output scores.csv

Pipeline
 1. Blocking: candidate pairs only from shared keys (device, SIM, account, IFSC, pin neighbourhood, name+birth-year).
 2. Entity resolution (see ENTITY RESOLUTION below): fuzzy "same person" links -> person ids.
 3. Micro clusters: same person, plus accounts / SIMs / devices shared by DIFFERENT people (households excluded).
 4. Burst merge: suspicious micro clusters in the same pin prefix and within 72 h are one ring; tight bursts
    also absorb lone applications of the same prefix inside the burst window.
 5. Cluster score from evidence points (variation, churn, shared payout, burst, size); app score = cluster score.

ENTITY RESOLUTION (written rule)
 Two applications are the SAME PERSON when name similarity >= 0.80 (token-wise, tolerant of typos, initials and
 reordering) AND dates of birth are equal or near (+-2 days, day/month swap, day-digit swap, year-digit swap) AND
 they share a pin neighbourhood (first 5 digits) or an IFSC or a device/SIM/account. Without such context the
 bar is higher (similarity >= 0.90), so a ring that fabricates pins is still linked by name + date of birth.
 Two devices / SIMs / accounts are never merged by similarity: they are equal only when the hashes are identical.
 Different people sharing one value are a HOUSEHOLD (benign) when they have the same pin and a common name token.
"""
import argparse
import csv
from collections import defaultdict
from datetime import datetime, date
from difflib import SequenceMatcher

CAP = 150          # blocks bigger than this are paired only with time neighbours
NAME_T = 0.80      # name similarity for "same person" when pin/IFSC/device/SIM/account also agree
NAME_T_NOCTX = 0.85  # stricter when only name + date of birth agree
SUS_T = 0.30       # micro cluster is suspicious
RING_T = 0.60      # cluster gets a ring_id
MAX_CLUSTER = 80   # safety: never chain-merge beyond this size (real rings here are 2-10% of 5,000 rows in several rings)
EPOCH = datetime(2000, 1, 1)
# Rule switches. All on in the submitted detector; lofo.py turns them off one at a time to measure what each rule buys.
CFG = {"fuzzy_identity": True, "account_links": True, "sim_device_links": True, "burst_merge": True}


class UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.p[rb] = ra
            else:
                self.p[ra] = rb


def toks(name):
    s = "".join(c if c.isalpha() else " " for c in name.lower())
    return s.split()


def tsim(x, y):
    if x == y:
        return 1.0
    if len(x) == 1 or len(y) == 1:
        return 0.9 if x[0] == y[0] else 0.0
    return SequenceMatcher(None, x, y).ratio()


def name_sim(a, b):
    if not a or not b:
        return 0.0
    one = lambda A, B: sum(max(tsim(x, y) for y in B) for x in A) / len(A)
    return min(one(a, b), one(b, a))


def dob_rel(a, b):
    """2 exact, 1 near (typo-like), 0 different."""
    if a == b:
        return 2
    if abs((a - b).days) <= 2:
        return 1
    if a.year == b.year and a.month == b.day and a.day == b.month:
        return 1
    if a.year == b.year and a.month == b.month and ("%02d" % a.day)[::-1] == "%02d" % b.day:
        return 1
    if a.month == b.month and a.day == b.day:
        ya, yb = str(a.year), str(b.year)
        if sorted(ya) == sorted(yb) and sum(1 for p, q in zip(ya, yb) if p != q) == 2:
            return 1
    return 0


def load(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def parse_date(s):
    try:
        return date.fromisoformat(s[:10])
    except Exception:
        return date(1900, 1, 1)


def parse_ts(s):
    try:
        return (datetime.fromisoformat(s) - EPOCH).total_seconds() / 3600.0
    except Exception:
        return 0.0


def detect(rows):
    n = len(rows)
    ids = [r["application_id"] for r in rows]
    dev = [r["device_id"] for r in rows]
    sim = [r["sim_hash"] for r in rows]
    acct = [r["payout_account_hash"] for r in rows]
    ifsc = [r["ifsc"] for r in rows]
    pin = [int(r["pin_code"]) if r["pin_code"].isdigit() else 0 for r in rows]
    tk = [toks(r["name"]) for r in rows]
    long_tk = [set(t for t in x if len(t) >= 3) for x in tk]
    dob = [parse_date(r["dob"]) for r in rows]
    t = [parse_ts(r["ts"]) for r in rows]

    # ---- 1. blocking ----
    blocks = defaultdict(list)
    for i in range(n):
        for k in (("d", dev[i]), ("s", sim[i]), ("a", acct[i]), ("f", ifsc[i]), ("p", pin[i] // 10)):
            blocks[k].append(i)
        for tok in long_tk[i]:
            blocks[("n", tok[:3], dob[i].year)].append(i)
    pairs = set()
    for v in blocks.values():
        if len(v) < 2:
            continue
        if len(v) > CAP:
            v = sorted(v, key=lambda i: (t[i], i))
            for a in range(len(v)):
                for b in range(a + 1, min(a + 16, len(v))):
                    pairs.add((min(v[a], v[b]), max(v[a], v[b])))
        else:
            for a in range(len(v)):
                for b in range(a + 1, len(v)):
                    pairs.add((v[a], v[b]))

    # ---- 2. entity resolution: same person ----
    uf_id = UF(n)
    variant = [False] * n
    ident = []
    cache = {}
    for i, j in sorted(pairs):
        shared = dev[i] == dev[j] or sim[i] == sim[j] or acct[i] == acct[j]
        ctx = shared or pin[i] // 10 == pin[j] // 10 or ifsc[i] == ifsc[j]
        dr = dob_rel(dob[i], dob[j])
        if dr == 0:
            continue
        key = (tuple(tk[i]), tuple(tk[j]))
        if key not in cache:
            cache[key] = name_sim(tk[i], tk[j])
        ns = cache[key]
        if not CFG["fuzzy_identity"] and not (ns >= 0.999 and dr == 2):
            continue
        if ns >= (NAME_T if ctx else NAME_T_NOCTX):
            ident.append((i, j))
            uf_id.union(i, j)
            if ns < 0.999 or dr < 2:
                variant[i] = variant[j] = True
    person = [uf_id.find(i) for i in range(n)]

    def household(reps):
        if len({pin[i] for i in reps}) > 1:
            return False
        common = set(long_tk[reps[0]])
        for i in reps[1:]:
            common &= long_tk[i]
        return bool(common)

    # ---- 3. micro clusters ----
    uf = UF(n)
    for i, j in ident:
        uf.union(i, j)
    link_fields = ([acct] if CFG["account_links"] else []) + ([sim, dev] if CFG["sim_device_links"] else [])
    for vals in link_fields:
        g = defaultdict(list)
        for i in range(n):
            g[vals[i]].append(i)
        for members in g.values():
            if len(members) < 2:
                continue
            reps = {}
            for i in members:
                reps.setdefault(person[i], i)
            if len(reps) >= 2 and not household(list(reps.values())):
                for i in members[1:]:
                    uf.union(members[0], i)

    def pts_of(idx):
        m = len(idx)
        p = 0.12 * min(sum(1 for i in idx if variant[i]), 6)
        byp = defaultdict(list)
        for i in idx:
            byp[person[i]].append(i)
        best = 0.0
        for lst in byp.values():
            if len(lst) >= 3:
                churn = ((len({dev[i] for i in lst}) >= 2) + (len({sim[i] for i in lst}) >= 2)
                         + (len({acct[i] for i in lst}) >= 2))
                if churn >= 2:
                    best = max(best, 0.25 + 0.04 * min(len(lst), 10))
        p += best

        def grp(vals, w_many, w_two):
            g = defaultdict(dict)
            for i in idx:
                g[vals[i]].setdefault(person[i], i)
            b = 0.0
            for d in g.values():
                if len(d) >= 2 and not household(list(d.values())):
                    b = max(b, w_many if len(d) >= 3 else w_two)
            return b

        p += grp(acct, 0.60, 0.35) + grp(sim, 0.40, 0.40) + grp(dev, 0.25, 0.10)
        if m >= 3:
            span = max(t[i] for i in idx) - min(t[i] for i in idx)
            p += 0.25 if span <= 72 else (0.10 if span <= 360 else 0.0)
        return p + 0.02 * min(m, 10)

    comps = defaultdict(list)
    for i in range(n):
        comps[uf.find(i)].append(i)
    clist = [comps[k] for k in sorted(comps)]
    cpts = [pts_of(c) if len(c) >= 2 else 0.0 for c in clist]
    sus = [c for c in range(len(clist)) if len(clist[c]) >= 2 and cpts[c] >= SUS_T]

    # ---- 4. burst merge + attach ----
    meta = {}
    for c in sus:
        idx = clist[c]
        meta[c] = ({pin[i] // 1000 for i in idx}, min(t[i] for i in idx), max(t[i] for i in idx))
    ufc = UF(len(clist))
    size = {c: len(clist[c]) for c in sus}
    multi = {c: len({person[i] for i in clist[c]}) >= 2 for c in sus}

    def acct_shared(c):                       # an account used by two or more different people
        seen = defaultdict(set)
        for i in clist[c]:
            seen[acct[i]].add(person[i])
        return any(len(v) >= 2 for v in seen.values())

    pay = {c: acct_shared(c) for c in sus}

    def try_union(a, b):
        ra, rb = ufc.find(a), ufc.find(b)
        if ra != rb and size[ra] + size[rb] <= MAX_CLUSTER:
            ufc.union(ra, rb)
            size[ufc.find(ra)] = size[ra] + size[rb]

    for a in range(len(sus) if CFG["burst_merge"] else 0):
        for b in range(a + 1, len(sus)):
            ca, cb = sus[a], sus[b]
            pa, lo_a, hi_a = meta[ca]
            pb, lo_b, hi_b = meta[cb]
            near = lo_b <= hi_a + 72 and lo_a <= hi_b + 72
            # a run of small multi-person pairs (e.g. one account per two people) inside a burst is itself a signal
            weak = (pay[ca] and pay[cb] and len(clist[ca]) <= 4 and len(clist[cb]) <= 4
                    and cpts[ca] < RING_T and cpts[cb] < RING_T and lo_b <= hi_a + 48 and lo_a <= hi_b + 48)
            if (pa & pb and near and multi[ca] and multi[cb]) or weak:
                try_union(ca, cb)
    merged = defaultdict(list)
    for c in sus:
        merged[ufc.find(c)].append(c)
    clusters = []
    for root in sorted(merged):
        parts = merged[root]
        idx = sorted(i for c in parts for i in clist[c])
        clusters.append({"idx": idx, "parts": len(parts)})
    in_cluster = {i for cl in clusters for i in cl["idx"]}
    for cl in clusters:
        lo, hi = min(t[i] for i in cl["idx"]), max(t[i] for i in cl["idx"])
        if CFG["burst_merge"] and hi - lo <= 96:
            p3 = {pin[i] // 1000 for i in cl["idx"]}
            extra = [i for i in range(n) if i not in in_cluster and pin[i] // 1000 in p3 and lo - 6 <= t[i] <= hi + 6]
            cl["idx"] = sorted(cl["idx"] + extra)
            in_cluster.update(extra)
    score = [0.0] * n
    ring = [""] * n
    for c in range(len(clist)):                      # weak scores for non-suspicious small clusters
        if c not in sus and len(clist[c]) >= 2:
            for i in clist[c]:
                score[i] = min(0.25, cpts[c] * 0.5)
    for cl in clusters:
        p = pts_of(cl["idx"]) + (0.40 if cl["parts"] >= 3 else 0.15 if cl["parts"] == 2 else 0.0)
        s = min(1.0, p)
        for i in cl["idx"]:
            score[i] = max(score[i], s)
            if s >= RING_T and len(cl["idx"]) >= 3:
                ring[i] = "G%05d" % (min(cl["idx"]) + 1)
    return ids, score, ring


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    ids, score, ring = detect(load(a.input))
    with open(a.output, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["application_id", "fraud_score", "ring_id"])
        for i in range(len(ids)):
            w.writerow([ids[i], "%.4f" % score[i], ring[i]])


if __name__ == "__main__":
    main()