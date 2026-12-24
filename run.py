#!/usr/bin/env python3
"""PS-02 One Person, Many Phones: ring detector (standard library only, deterministic, no network).

    python run.py --input applications.csv --output scores.csv

Pipeline
 1. Sanitize & block: ignore empty/placeholder identifiers; pair rows sharing valid device, SIM, account, IFSC,
    pin neighbourhood, or (name prefix, birth year). Large blocks (> CAP) pair only with time neighbours.
 2. Entity resolution (written rule below) -> person ids.
 3. Micro clusters: same person, plus valid accounts / SIMs / devices shared by DIFFERENT people (households skipped).
 4. Indexed burst merge: join suspicious non-agent clusters sharing exact 6-digit pin (<= 48 h) or small multi-person
    shared-account pairs sharing a rare IFSC branch (<= 96 h). Never merges on time alone or broad pin prefix, and
    never sweeps unrelated lone applications into a ring.
 5. Score each cluster from evidence points (identity variation, churn, shared payout/SIM/device, multi-entity chain,
    burst timing). Agent-like phones (local, spread over days, unique accounts & SIMs) stay below RING_T.

ENTITY RESOLUTION (written rule)
 Two applications are the SAME PERSON when normalized name similarity >= 0.80 (token-wise, tolerant of typos,
 initials, honorifics and reordering) AND dates of birth are equal or near (+-2 days, day/month swap, day-digit swap,
 or two year digits swapped) AND they share a valid pin neighbourhood (first 5 digits), IFSC, device, SIM or account.
 Without such context the name bar rises to 0.90. Missing DOBs never match.
 Two devices / SIMs / accounts are never merged by similarity: equal only when non-empty normalized hashes match.
 Different people sharing one value are a HOUSEHOLD (benign) when all have the same valid 6-digit pin, share a
 name token (>= 3 chars), and the group is small (<= 3 for payout account, <= 4 for SIM/device).
 Without shared context (pin neighbourhood, IFSC, device, SIM or account), matching requires name similarity >= 0.90
 AND an exact date of birth (so random cross-state birthday collisions do not glue strangers together).
"""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, date
from difflib import SequenceMatcher

CAP = 150          # blocks bigger than this pair only with time neighbours
NAME_T = 0.80      # name similarity with shared context
NAME_T_NOCTX = 0.90  # stricter when only name + DOB agree
SUS_T = 0.30       # micro cluster is suspicious
RING_T = 0.60      # cluster gets a ring_id
EPOCH = datetime(2000, 1, 1)
NULLS = {"", "null", "none", "na", "n/a", "nan", "nil", "unknown", "-", "0"}
TITLES = {"mr", "mrs", "ms", "miss", "shri", "sri", "smt", "km", "kumari", "dr", "late"}
ALIASES = {
    "md": "mohammad", "mohd": "mohammad", "mohamed": "mohammad",
    "mohamad": "mohammad", "mohammed": "mohammad", "muhammad": "mohammad",
    "kr": "kumar", "kum": "kumar",
}
# Rule switches for lofo.py ablations (all True in submitted detector).
CFG = {
    "fuzzy_identity": True,
    "account_links": True,
    "sim_links": True,
    "device_links": True,
    "burst_merge": True,
}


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


def clean_id(s):
    v = (s or "").strip()
    return "" if v.lower() in NULLS else v


def parse_pin(s):
    v = (s or "").strip()
    return int(v) if len(v) == 6 and v.isdigit() and v[0] != "0" else 0


def parse_date(s):
    try:
        return date.fromisoformat((s or "").strip()[:10])
    except Exception:
        return None


def parse_ts(s):
    v = (s or "").strip()
    if v.endswith("Z"):
        v = v[:-1]
    try:
        return (datetime.fromisoformat(v) - EPOCH).total_seconds() / 3600.0
    except Exception:
        return 0.0


def parse_hour(s):
    v = (s or "").strip()
    if v.endswith("Z"):
        v = v[:-1]
    try:
        return datetime.fromisoformat(v).hour
    except Exception:
        return 12


def toks(name):
    raw = "".join(c if c.isalpha() else " " for c in (name or "").lower()).split()
    out = [ALIASES.get(t, t) for t in raw]
    filtered = [t for t in out if t not in TITLES]
    return filtered or out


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
    """2 exact, 1 near (typo-like), 0 different or missing."""
    if a is None or b is None:
        return 0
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


def is_household(reps, pin, long_tk, max_size):
    """True when distinct people look like one small local household sharing a value."""
    if len(reps) < 2 or len(reps) > max_size:
        return False
    p0 = pin[reps[0]]
    if p0 == 0 or any(pin[i] != p0 for i in reps[1:]):
        return False
    common = set(long_tk[reps[0]])
    for i in reps[1:]:
        common &= long_tk[i]
        if not common:
            return False
    return True


def _prep(rows):
    n = len(rows)
    ids = [r.get("application_id", "") for r in rows]
    dev = [clean_id(r.get("device_id", "")) for r in rows]
    sim = [clean_id(r.get("sim_hash", "")) for r in rows]
    acct = [clean_id(r.get("payout_account_hash", "")) for r in rows]
    ifsc = [clean_id(r.get("ifsc", "")).upper() for r in rows]
    pin = [parse_pin(r.get("pin_code", "")) for r in rows]
    tk = [toks(r.get("name", "")) for r in rows]
    long_tk = [set(t for t in x if len(t) >= 3) for x in tk]
    dob = [parse_date(r.get("dob", "")) for r in rows]
    t = [parse_ts(r.get("ts", "")) for r in rows]
    hr = [parse_hour(r.get("ts", "")) for r in rows]
    return n, ids, dev, sim, acct, ifsc, pin, tk, long_tk, dob, t, hr


def _resolve_people(n, dev, sim, acct, ifsc, pin, tk, long_tk, dob, t):
    blocks = defaultdict(list)
    for i in range(n):
        if dev[i]:
            blocks[("d", dev[i])].append(i)
        if sim[i]:
            blocks[("s", sim[i])].append(i)
        if acct[i]:
            blocks[("a", acct[i])].append(i)
        if ifsc[i]:
            blocks[("f", ifsc[i])].append(i)
        if pin[i]:
            blocks[("p", pin[i] // 10)].append(i)
        if dob[i] is not None:
            yr = dob[i].year
            for tok in long_tk[i]:
                blocks[("n", tok[:3], yr)].append(i)

    pairs = set()
    for v in blocks.values():
        m = len(v)
        if m < 2:
            continue
        if m > CAP:
            v = sorted(v, key=lambda i: (t[i], i))
            for a in range(m):
                va = v[a]
                for b in range(a + 1, min(a + 12, m)):
                    vb = v[b]
                    pairs.add((va, vb) if va < vb else (vb, va))
        else:
            for a in range(m):
                va = v[a]
                for b in range(a + 1, m):
                    vb = v[b]
                    pairs.add((va, vb) if va < vb else (vb, va))

    uf_id = UF(n)
    variant = [False] * n
    ident = []
    cache = {}
    fuzzy = CFG["fuzzy_identity"]
    for i, j in pairs:
        dr = dob_rel(dob[i], dob[j])
        if dr == 0:
            continue
        key = (tuple(tk[i]), tuple(tk[j]))
        ns = cache.get(key)
        if ns is None:
            ns = name_sim(tk[i], tk[j])
            cache[key] = ns
        if not fuzzy and not (ns >= 0.999 and dr == 2):
            continue
        shared = (
            (dev[i] and dev[i] == dev[j])
            or (sim[i] and sim[i] == sim[j])
            or (acct[i] and acct[i] == acct[j])
        )
        ctx = shared or (pin[i] and pin[i] // 10 == pin[j] // 10) or (ifsc[i] and ifsc[i] == ifsc[j])
        if (ctx and ns >= NAME_T) or (not ctx and dr == 2 and ns >= NAME_T_NOCTX):
            ident.append((i, j))
            uf_id.union(i, j)
            if ns < 0.999 or dr < 2:
                variant[i] = variant[j] = True
    person = [uf_id.find(i) for i in range(n)]
    return person, variant, ident


def analyse_cluster(rows):
    """Shared helper for ring_view.py so UI matches detector's exact entity resolution."""
    n, ids, dev, sim, acct, ifsc, pin, tk, long_tk, dob, t, hr = _prep(rows)
    person, variant, _ = _resolve_people(n, dev, sim, acct, ifsc, pin, tk, long_tk, dob, t)
    return {
        "n": n, "dev": dev, "sim": sim, "acct": acct, "ifsc": ifsc,
        "pin": pin, "t": t, "person": person, "variant": variant,
        "long_tk": long_tk,
    }


def detect(rows):
    n, ids, dev, sim, acct, ifsc, pin, tk, long_tk, dob, t, hr = _prep(rows)
    if n == 0:
        return [], [], []
    max_cluster = max(120, int(0.05 * n))
    ifsc_freq = Counter(x for x in ifsc if x)
    pin6_freq = Counter(x for x in pin if x)

    # ---- 1 & 2. blocking + entity resolution ----
    person, variant, ident = _resolve_people(n, dev, sim, acct, ifsc, pin, tk, long_tk, dob, t)

    # ---- 3. micro clusters ----
    uf = UF(n)
    for i, j in ident:
        uf.union(i, j)
    link_specs = []
    if CFG["account_links"]:
        link_specs.append((acct, 3))
    if CFG["sim_links"]:
        link_specs.append((sim, 4))
    if CFG["device_links"]:
        link_specs.append((dev, 4))
    for vals, max_hh in link_specs:
        g = defaultdict(list)
        for i in range(n):
            v = vals[i]
            if v:
                g[v].append(i)
        for members in g.values():
            if len(members) < 2:
                continue
            reps = {}
            for i in members:
                reps.setdefault(person[i], i)
            if len(reps) >= 2 and not is_household(list(reps.values()), pin, long_tk, max_hh):
                m0 = members[0]
                for i in members[1:]:
                    uf.union(m0, i)

    def eval_cluster(idx):
        """Return (points, is_agent_like, has_shared_acct, has_shared_sim)."""
        m = len(idx)
        n_var = sum(1 for i in idx if variant[i])
        p = 0.14 * min(n_var, 6)

        byp = defaultdict(list)
        for i in idx:
            byp[person[i]].append(i)
        best_churn = 0.0
        for lst in byp.values():
            if len(lst) >= 3:
                churn = (
                    (len({dev[i] for i in lst if dev[i]}) >= 2)
                    + (len({sim[i] for i in lst if sim[i]}) >= 2)
                    + (len({acct[i] for i in lst if acct[i]}) >= 2)
                )
                if churn >= 2:
                    best_churn = max(best_churn, 0.25 + 0.04 * min(len(lst), 10))
        p += best_churn

        def shared_groups(vals, max_hh):
            g = defaultdict(list)
            for i in idx:
                v = vals[i]
                if v:
                    g[v].append(i)
            out = []
            for mem in g.values():
                if len(mem) < 2:
                    continue
                reps = {}
                for i in mem:
                    reps.setdefault(person[i], i)
                if len(reps) >= 2 and not is_household(list(reps.values()), pin, long_tk, max_hh):
                    out.append((mem, len(reps)))
            return out

        acct_g = shared_groups(acct, 3)
        sim_g = shared_groups(sim, 4)
        dev_g = shared_groups(dev, 4)

        has_acct = bool(acct_g)
        has_sim = bool(sim_g)
        if acct_g:
            mx = max(k for _, k in acct_g)
            p += 0.65 if mx >= 3 else 0.42
        if sim_g:
            mx = max(k for _, k in sim_g)
            p += 0.50 if mx >= 3 else 0.36

        agent_like = False
        if dev_g:
            mx_dev = 0.0
            all_agent = True
            for mem, k in dev_g:
                n_accts = len({acct[i] for i in mem if acct[i]})
                n_sims = len({sim[i] for i in mem if sim[i]})
                n_pin3 = len({pin[i] // 1000 for i in mem if pin[i]})
                span_h = max(t[i] for i in mem) - min(t[i] for i in mem)
                night = sum(1 for i in mem if hr[i] < 6) / len(mem)
                vel = k / max(1.0, span_h / 24.0)
                local_agent = (
                    not has_acct
                    and not has_sim
                    and n_var == 0
                    and best_churn == 0.0
                    and n_accts == len(mem)
                    and n_sims == len(mem)
                    and n_pin3 <= 1
                    and span_h > 72.0
                    and k <= 20
                    and vel < 1.5
                    and night < 0.35
                )
                if local_agent:
                    mx_dev = max(mx_dev, 0.16)
                else:
                    all_agent = False
                    if k >= 3 and (
                        k >= 8
                        or span_h <= 72.0
                        or n_pin3 >= 3
                        or has_acct
                        or has_sim
                        or n_var > 0
                        or vel >= 1.5
                        or night >= 0.35
                    ):
                        mx_dev = max(mx_dev, 0.60)
                    elif k >= 3:
                        mx_dev = max(mx_dev, 0.34)
                    else:
                        mx_dev = max(mx_dev, 0.12)
            p += mx_dev
            agent_like = all_agent and not has_acct and not has_sim and n_var == 0 and best_churn == 0.0

        # Multi-entity bridge bonus (chains/webs linking several distinct people across entities).
        n_ent = len(acct_g) + len(sim_g) + (0 if agent_like else len(dev_g))
        if n_ent >= 2:
            p += 0.15 * min(n_ent - 1, 3)

        if p > 0.0:
            if m >= 3 and not agent_like:
                span = max(t[i] for i in idx) - min(t[i] for i in idx)
                p += 0.20 if span <= 72.0 else (0.08 if span <= 360.0 else 0.0)
            p += 0.02 * min(m, 10)
        return p, agent_like, has_acct, has_sim

    comps = defaultdict(list)
    for i in range(n):
        comps[uf.find(i)].append(i)
    clist = [comps[k] for k in sorted(comps)]
    evals = [eval_cluster(c) if len(c) >= 2 else (0.0, False, False, False) for c in clist]
    cpts = [e[0] for e in evals]
    is_agent = [e[1] for e in evals]
    has_pay = [e[2] for e in evals]
    has_sim_c = [e[3] for e in evals]
    sus = [c for c in range(len(clist)) if len(clist[c]) >= 2 and cpts[c] >= SUS_T and not is_agent[c]]

    # ---- 4. indexed burst merge (no global time-only merge, no broad pin3 merge, no lone-app grab) ----
    ufc = UF(len(clist))
    size = {c: len(clist[c]) for c in sus}
    lo_t = {c: min(t[i] for i in clist[c]) for c in sus}
    hi_t = {c: max(t[i] for i in clist[c]) for c in sus}
    multi = {c: len({person[i] for i in clist[c]}) >= 2 for c in sus}
    strong = {c: has_pay[c] or has_sim_c[c] or any(variant[i] for i in clist[c]) for c in sus}

    def try_union(a, b):
        ra, rb = ufc.find(a), ufc.find(b)
        if ra != rb and size[ra] + size[rb] <= max_cluster:
            ufc.union(ra, rb)
            size[ufc.find(ra)] = size[ra] + size[rb]

    if CFG["burst_merge"] and sus:
        # (a) Exact 6-digit pin overlap between strong multi-person clusters within 48 h.
        by_pin6 = defaultdict(list)
        # (b) Small multi-person shared-account pairs sharing a rare IFSC branch within 96 h.
        by_ifsc = defaultdict(list)
        for c in sus:
            if multi[c] and strong[c]:
                for p6 in {pin[i] for i in clist[c] if pin[i]}:
                    if pin6_freq[p6] <= 30:
                        by_pin6[p6].append(c)
            if has_pay[c] and len(clist[c]) <= 6:
                for code in {ifsc[i] for i in clist[c] if ifsc[i]}:
                    if ifsc_freq[code] <= 40:
                        by_ifsc[code].append(c)

        for bucket, gap in ((by_pin6, 48.0), (by_ifsc, 96.0)):
            for members in bucket.values():
                if len(members) < 2:
                    continue
                members.sort(key=lambda c: lo_t[c])
                for a in range(len(members)):
                    ca = members[a]
                    hi_a = hi_t[ca]
                    for b in range(a + 1, len(members)):
                        cb = members[b]
                        if lo_t[cb] > hi_a + gap:
                            break
                        if lo_t[ca] <= hi_t[cb] + gap:
                            try_union(ca, cb)

    merged = defaultdict(list)
    for c in sus:
        merged[ufc.find(c)].append(c)
    clusters = []
    for root in sorted(merged):
        parts = merged[root]
        idx = sorted(i for c in parts for i in clist[c])
        clusters.append({"idx": idx, "parts": len(parts)})

    # ---- 5. final scores ----
    score = [0.0] * n
    ring = [""] * n
    sus_set = set(sus)
    for c in range(len(clist)):
        if c not in sus_set and len(clist[c]) >= 2 and cpts[c] > 0.0:
            ws = min(0.28, cpts[c] * 0.5)
            for i in clist[c]:
                score[i] = ws
    for cl in clusters:
        p, agent_like, _, _ = eval_cluster(cl["idx"])
        p += 0.35 if cl["parts"] >= 3 else 0.15 if cl["parts"] == 2 else 0.0
        s = min(1.0, p)
        gid = ("G%05d" % (min(cl["idx"]) + 1)) if (s >= RING_T and not agent_like and len(cl["idx"]) >= 3) else ""
        for i in cl["idx"]:
            if s > score[i]:
                score[i] = s
            if gid:
                ring[i] = gid
    return ids, score, ring


class OnlineIndex:
    """Minimal incremental scorer for pre-disbursal checks (one application at a time)."""

    def __init__(self):
        self.rows = []
        self.dev = defaultdict(list)
        self.sim = defaultdict(list)
        self.acct = defaultdict(list)
        self.ifsc = defaultdict(list)
        self.pin5 = defaultdict(list)
        self.name_yr = defaultdict(list)
        self.data = []

    def score_and_add(self, row):
        idx = len(self.rows)
        dv = clean_id(row.get("device_id", ""))
        sm = clean_id(row.get("sim_hash", ""))
        ac = clean_id(row.get("payout_account_hash", ""))
        fc = clean_id(row.get("ifsc", "")).upper()
        pn = parse_pin(row.get("pin_code", ""))
        tk = toks(row.get("name", ""))
        lt = {x for x in tk if len(x) >= 3}
        db = parse_date(row.get("dob", ""))
        ts = parse_ts(row.get("ts", ""))

        cands = set()
        for mp, k in ((self.dev, dv), (self.sim, sm), (self.acct, ac), (self.ifsc, fc)):
            if k and k in mp:
                cands.update(mp[k][-40:])
        if pn and (pn // 10) in self.pin5:
            cands.update(self.pin5[pn // 10][-40:])
        if db is not None:
            for tok in lt:
                key = (tok[:3], db.year)
                if key in self.name_yr:
                    cands.update(self.name_yr[key][-40:])

        same_var = acct_hit = sim_hit = dev_hit = 0
        for j in cands:
            jdv, jsm, jac, jfc, jpn, jtk, jlt, jdb, jts = self.data[j]
            dr = dob_rel(db, jdb)
            ns = name_sim(tk, jtk) if dr else 0.0
            shared = (dv and dv == jdv) or (sm and sm == jsm) or (ac and ac == jac)
            ctx = shared or (pn and pn // 10 == jpn // 10) or (fc and fc == jfc)
            is_same = dr > 0 and ((ctx and ns >= NAME_T) or (not ctx and dr == 2 and ns >= NAME_T_NOCTX))
            if is_same:
                if ns < 0.999 or dr < 2:
                    same_var += 1
            else:
                hh = pn != 0 and pn == jpn and bool(lt & jlt)
                if not hh:
                    if ac and ac == jac:
                        acct_hit += 1
                    if sm and sm == jsm:
                        sim_hit += 1
                    if dv and dv == jdv and abs(ts - jts) <= 168.0:
                        dev_hit += 1

        p = 0.14 * min(same_var, 6)
        p += 0.65 if acct_hit >= 2 else (0.42 if acct_hit == 1 else 0.0)
        p += 0.50 if sim_hit >= 2 else (0.36 if sim_hit == 1 else 0.0)
        p += 0.60 if dev_hit >= 5 else (0.30 if dev_hit >= 2 else (0.12 if dev_hit == 1 else 0.0))
        if p > 0.0 and (acct_hit + sim_hit + dev_hit + same_var) >= 2:
            p += 0.15
        s = min(1.0, p)

        self.rows.append(row)
        self.data.append((dv, sm, ac, fc, pn, tk, lt, db, ts))
        for mp, k in ((self.dev, dv), (self.sim, sm), (self.acct, ac), (self.ifsc, fc)):
            if k:
                mp[k].append(idx)
        if pn:
            self.pin5[pn // 10].append(idx)
        if db is not None:
            for tok in lt:
                self.name_yr[(tok[:3], db.year)].append(idx)
        return s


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
