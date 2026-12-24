#!/usr/bin/env python3
"""PS-02 test-set generator. Deterministic for a given --seed.

    python generator.py --seed 42 --hard --out testcases

Writes applications.csv (exactly 5,000 rows), labels.csv, README.md and dev/ring_meta.csv
(ring -> family/disguise, used only for evaluation and ablation).
All data is synthetic. Names come from small built-in lists; no real person is represented.
"""
import argparse, csv, math, os, random, re
from datetime import datetime, timedelta, date

START = datetime(2026, 10, 1)
END = START + timedelta(days=90)
N_ROWS = 5000
FIRST = ("Rahul Amit Suresh Ramesh Vijay Sanjay Anil Rajesh Manoj Deepak Pradeep Sunil Ajay Vikram Ravi Mohan Kiran "
         "Arun Naveen Sachin Rohit Nitin Dinesh Mukesh Santosh Prakash Ashok Gopal Hari Bhaskar Imran Salim Farhan "
         "Priya Sunita Anita Kavita Rekha Geeta Pooja Neha Sita Meena Rupali Lakshmi Radha Savita Anjali Sarita "
         "Manju Usha Seema Rani Mamta Sunaina Jyoti Nirmala Pushpa Kamla Babita Rina Dipika Bhanu Tapan Bikash").split()
LAST = ("Kumar Singh Sharma Das Devi Yadav Gupta Patel Verma Mishra Khan Ali Reddy Naidu Nair Pillai Borah Gogoi "
        "Sahu Mahato Mondal Ghosh Roy Jha Thakur Chauhan Rao Shaikh Ansari Prasad Mandal Paswan Bhuyan Saikia "
        "Deka Nath Chaudhary Rathod Jadhav Patil Pawar Kale More Joshi Tiwari Pandey Rawat Negi Bisht").split()
BANKS = ["SBIN", "IDIB", "PUNB", "BARB", "UBIN", "CNRB", "BKID", "HDFC", "ICIC", "UTIB", "CBIN", "INDB", "IOBA", "FDRL"]
BANK_W = [30, 6, 7, 8, 7, 6, 5, 8, 6, 6, 3, 2, 3, 3]
HOUR_W = [1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 8, 8, 8, 8, 8, 8, 9, 10, 10, 9, 6, 3, 2]
# Real Indian Tier 2-4 postal prefixes (illustrative subset across states; excludes metros).
PREFIXES = [
    121, 122, 124, 125, 131, 132, 134, 136, 141, 142, 143, 144, 146, 147, 151, 152,
    171, 172, 173, 174, 175, 176, 180, 181, 182, 184, 201, 202, 204, 206, 208, 209,
    211, 212, 221, 224, 225, 226, 228, 231, 232, 242, 243, 244, 245, 247, 248, 249,
    250, 261, 262, 263, 271, 272, 273, 274, 281, 282, 284, 301, 302, 303, 305, 306,
    311, 312, 313, 321, 324, 331, 332, 334, 335, 341, 342, 345, 360, 361, 362, 364,
    370, 382, 384, 385, 388, 390, 391, 394, 395, 396, 403, 413, 414, 415, 416, 421,
    422, 423, 424, 425, 431, 440, 441, 442, 444, 450, 451, 452, 455, 456, 462, 464,
    470, 474, 480, 482, 485, 486, 491, 492, 495, 496, 502, 504, 506, 507, 508, 515,
    517, 518, 520, 522, 524, 530, 531, 533, 570, 571, 572, 574, 575, 577, 580, 581,
    583, 585, 590, 620, 621, 625, 627, 629, 632, 636, 638, 641, 670, 673, 678, 680,
    682, 686, 691, 695, 711, 712, 713, 721, 722, 731, 732, 734, 741, 742, 751, 752,
    753, 754, 756, 757, 760, 761, 768, 769, 781, 782, 783, 784, 785, 786, 788, 790,
    793, 795, 797, 799, 801, 802, 811, 812, 814, 821, 823, 826, 827, 828, 831, 832,
    834, 835, 841, 842, 845, 846, 851, 854,
]
FAMILIES = {
    "shared_payout": "different people and phones reusing payout accounts (disguised: pairs across accounts at 1-2 recruiting branches)",
    "device_farm": "different identities on one shared phone with fresh SIMs (disguised: rotates phones every 4-6 apps with mixed aliases)",
    "sim_churn": "same person rotating devices and accounts on one SIM (disguised: SIM shared in pairs/triples across varied names)",
    "near_duplicate": "typo'd names and tweaked DOBs on fresh devices and SIMs (disguised: fresh account each time at same branch)",
    "collusion_chain": "distinct people linked in a multi-hop chain across devices, SIMs and payout accounts (disguised: wider time gaps)",
}


class Gen:
    def __init__(self, seed, hard=False):
        self.hard = hard
        self.T = 2 if hard else 1
        self.r = random.Random(seed)
        self.rows = []
        self.names_zipf_f = [1 / (i + 1) ** 0.6 for i in range(len(FIRST))]
        self.names_zipf_l = [1 / (i + 1) ** 0.7 for i in range(len(LAST))]

    # ---------- primitives ----------
    def hexid(self, prefix=""):
        return prefix + "".join(self.r.choice("0123456789abcdef") for _ in range(16))

    def device(self):
        return (self.hexid("d_"), self.r.choices(["android", "ios", "web"], [72, 8, 20])[0])

    def sim(self):
        return self.hexid()

    def acct_pool(self, pin, bank=None):
        bank = bank or self.r.choices(BANKS, BANK_W)[0]
        branch = (pin * 31 + self.r.randrange(3) * 977) % 1000000
        return self.hexid(), "%s0%06d" % (bank, branch)

    def vpin(self, pin):
        """Hard mode: rings often fabricate addresses and vary pin codes."""
        if not self.hard:
            return pin
        x = self.r.random()
        if x < 0.4:
            return pin
        if x < 0.7:
            return self.pin((pin // 1000 // 10) * 10 + self.r.randrange(10))
        return self.pin()

    def pin(self, prefix=None):
        prefix = prefix or self.r.choice(PREFIXES)
        return prefix * 1000 + self.r.randrange(1000)

    def person(self, surname=None, pin=None):
        f = self.r.choices(FIRST, self.names_zipf_f)[0]
        l = surname or self.r.choices(LAST, self.names_zipf_l)[0]
        d = date(1962, 1, 1) + timedelta(days=self.r.randrange(365 * 43))
        return {"name": f + " " + l, "dob": d, "pin": pin or self.pin()}

    def ts(self, lo=0, hi=89):
        day = self.r.randint(lo, hi)
        hour = self.r.choices(range(24), HOUR_W)[0]
        return START + timedelta(days=day, hours=hour, minutes=self.r.randrange(60), seconds=self.r.randrange(60))

    def ts_span(self, base, span_days):
        """Sample inside [base, base + span_days] using the same human hour curve as honest users."""
        if span_days <= 1:
            t = base + timedelta(minutes=self.r.randrange(int(max(60, span_days * 1440))))
        else:
            day_off = self.r.randrange(max(1, int(math.ceil(span_days))))
            hour = self.r.choices(range(24), HOUR_W)[0]
            cand = datetime(base.year, base.month, base.day) + timedelta(
                days=day_off, hours=hour, minutes=self.r.randrange(60), seconds=self.r.randrange(60)
            )
            t = cand if cand >= base else base + timedelta(minutes=self.r.randrange(360))
        if t >= END:
            t = END - timedelta(seconds=self.r.randint(60, 3600))
        return t

    def amount(self):
        """Shared ticket distribution for both honest and ring rows (no round-number giveaway)."""
        a = self.r.lognormvariate(math.log(6000), 0.7)
        return int(min(50000, max(1000, round(a / 500) * 500)))

    def make_row(self, ts, p, dev, sim, acct, ifsc, amt, ring=None, name=None, dob=None, pin=None):
        return dict(ts=ts, name=name or p["name"], dob=dob or p["dob"], pin=pin or p["pin"], device=dev[0],
                    sim=sim, acct=acct, ifsc=ifsc, amount=amt, channel=dev[1], ring=ring)

    def row(self, ts, p, dev, sim, acct, ifsc, amt, ring=None, name=None, dob=None, pin=None):
        self.rows.append(self.make_row(ts, p, dev, sim, acct, ifsc, amt, ring, name, dob, pin))

    # ---------- disguises of one identity ----------
    def typo(self, name):
        parts = name.split()
        i = self.r.randrange(len(parts))
        w = parts[i]
        op = self.r.choice(["swap", "drop", "dup", "vowel", "initial", "reorder"])
        if op == "initial":
            parts[0] = parts[0][0] + "."
        elif op == "reorder":
            parts = parts[::-1]
        elif len(w) > 3:
            k = self.r.randrange(1, len(w) - 1)
            if op == "swap":
                w = w[:k] + w[k + 1] + w[k] + w[k + 2:]
            elif op == "drop":
                w = w[:k] + w[k + 1:]
            elif op == "dup":
                w = w[:k] + w[k] + w[k:]
            else:
                vs = [j for j, c in enumerate(w) if c in "aeiou"]
                if vs:
                    j = self.r.choice(vs)
                    w = w[:j] + self.r.choice([v for v in "aeiou" if v != w[j]]) + w[j + 1:]
            parts[i] = w
        return " ".join(parts)

    def dob_var(self, d):
        op = self.r.choice(["pm1", "swapdm", "digit", "same"])
        try:
            if op == "pm1":
                return d + timedelta(days=self.r.choice([-1, 1]))
            if op == "swapdm" and d.day <= 12 and d.day != d.month:
                return date(d.year, d.day, d.month)
            if op == "digit":
                s = "%02d" % d.day
                return date(d.year, d.month, int(s[::-1])) if int(s[::-1]) <= 28 else d + timedelta(days=1)
        except ValueError:
            pass
        return d

    # ---------- honest behaviour (returned as whole units so nothing is sliced) ----------
    def single_unit(self):
        out = []
        p = self.person()
        dev, sim = self.device(), self.sim()
        acct, ifsc = self.acct_pool(p["pin"])
        n = self.r.choices([1, 2, 3], [86, 10, 4])[0]
        t = self.ts(0, 85)
        amt = self.amount()
        for j in range(n):
            if j:
                t += timedelta(days=self.r.randint(7, 30), minutes=self.r.randrange(600))
                if t >= END:
                    break
                if self.r.random() < 0.15:
                    dev = self.device()
                    if self.r.random() < 0.5:
                        sim = self.sim()
                amt = min(50000, amt + 500 * self.r.randint(0, 6))
            out.append(self.make_row(t, p, dev, sim, acct, ifsc, amt))
        return out

    def household_unit(self):
        out = []
        m = self.r.choice([2, 2, 3])
        surname = self.r.choices(LAST, self.names_zipf_l)[0]
        pin = self.pin()
        shared_dev = self.device() if self.r.random() < 0.8 else None
        shared_acct = self.acct_pool(pin) if self.r.random() < 0.12 else None
        same_day = self.r.random() < 0.3
        t0 = self.ts(0, 85)
        for _ in range(m):
            p = self.person(surname, pin)
            acct, ifsc = shared_acct or self.acct_pool(pin)
            t = self.ts_span(t0, 1.2) if same_day else self.ts(0, 89)
            out.append(self.make_row(t, p, shared_dev or self.device(), self.sim(), acct, ifsc, self.amount()))
        return out

    def agent_unit(self):
        """Honest local agent helping several neighbours from one phone."""
        out = []
        dev, prefix = self.device(), self.r.choice(PREFIXES)
        t0 = self.ts(0, 65)
        for _ in range(self.r.randint(4, 8)):
            p = self.person(pin=self.pin(prefix))
            acct, ifsc = self.acct_pool(p["pin"])
            out.append(self.make_row(self.ts_span(t0, 20), p, dev, self.sim(), acct, ifsc, self.amount()))
        return out

    # ---------- attack families ----------
    def _start(self, span_days):
        hi = max(1, 89 - int(math.ceil(span_days)) - 1)
        return self.ts(0, hi)

    def shared_payout(self, n, dis, rid):
        """Plain: one account, 80% reuse it. Disguised: ~2 people per account at 1-2 recruiting branches."""
        span_d = (4 if dis else 0.75) * self.T
        base = self._start(span_d)
        k = max(2, n // 2) if dis else 1
        prefs = [self.r.choice(PREFIXES) for _ in range(2)]
        p0 = self.pin(prefs[0])
        bank = self.r.choices(BANKS, BANK_W)[0]
        accts = [self.acct_pool(p0, bank if dis else None) for _ in range(k)]
        if dis:
            # Force recruiting accounts onto 1 branch so branch-level correlation exists as in real mule clusters.
            branch_ifsc = accts[0][1]
            accts = [(a, branch_ifsc) for a, _ in accts]
        for i in range(n):
            p = self.person(pin=self.pin() if self.hard else self.pin(self.r.choice(prefs)))
            a, ifsc = self.acct_pool(p0) if (not dis and self.r.random() < 0.20) else accts[i % k]
            self.row(self.ts_span(base, span_d), p, self.device(), self.sim(), a, ifsc, self.amount(), rid)

    def device_farm(self, n, dis, rid):
        """Plain: distinct identities on one phone. Disguised: rotates phones every 4-6 apps with mixed aliases."""
        span_d = (10 if dis else 6) * self.T
        base = self._start(span_d)
        n_devs = max(2, n // 5) if dis else 1
        devs = [self.device() for _ in range(n_devs)]
        seed_p = self.person()
        for i in range(n):
            d = devs[i % n_devs]
            if dis and self.r.random() < 0.35:
                p = seed_p
                nm = self.typo(p["name"])
                db = self.dob_var(p["dob"])
                pin = self.vpin(p["pin"])
            else:
                p = self.person(pin=self.vpin(seed_p["pin"]) if self.hard else self.pin())
                nm, db, pin = p["name"], p["dob"], p["pin"]
            a, ifsc = self.acct_pool(p["pin"])
            self.row(self.ts_span(base, span_d), p, d, self.sim(), a, ifsc,
                     self.amount(), rid, name=nm, dob=db, pin=pin)

    def sim_churn(self, n, dis, rid):
        """Plain: same person, rotating devices/accounts, one SIM (80%). Disguised: SIM shared in pairs/triples across distinct names."""
        span_d = (18 if dis else 14) * self.T
        base = self._start(span_d)
        p = self.person()
        sims = [self.sim() for _ in range(max(2, n // 2 + 1))]
        for i in range(n):
            if dis:
                sim = sims[i // 2]
                cur = self.person(pin=self.vpin(p["pin"])) if (i % 3 == 0) else p
                nm = self.typo(cur["name"]) if self.r.random() < 0.45 else cur["name"]
                db = self.dob_var(cur["dob"]) if self.r.random() < 0.3 else cur["dob"]
            else:
                sim = sims[0] if self.r.random() < 0.80 else self.sim()
                cur = p
                nm = self.typo(p["name"]) if self.r.random() < 0.4 else p["name"]
                db = p["dob"]
            a, ifsc = self.acct_pool(cur["pin"])
            self.row(self.ts_span(base, span_d), cur, self.device(), sim, a, ifsc,
                     self.amount(), rid, name=nm, dob=db, pin=self.vpin(cur["pin"]))

    def near_duplicate(self, n, dis, rid):
        """Typo'd identity, fresh device and SIM each time. Plain: accounts reused in pairs. Disguised: fresh accounts."""
        p = self.person()
        span_d = (24 if dis else 15) * self.T
        base = self._start(span_d)
        pool = [self.acct_pool(p["pin"]) for _ in range(max(2, n // 2))]
        branch_ifsc = pool[0][1]
        for i in range(n):
            a, ifsc = (self.acct_pool(p["pin"], branch_ifsc[:4])[0], branch_ifsc) if dis else pool[i % len(pool)]
            self.row(self.ts_span(base, span_d), p, self.device(), self.sim(), a, ifsc,
                     self.amount(), rid, name=self.typo(p["name"]), dob=self.dob_var(p["dob"]), pin=self.vpin(p["pin"]))

    def collusion_chain(self, n, dis, rid):
        """Distinct people linked sequentially across rotating devices, SIMs, and payout accounts."""
        span_d = (20 if dis else 10) * self.T
        base = self._start(span_d)
        devs = [self.device() for _ in range(n + 1)]
        sims = [self.sim() for _ in range(n + 1)]
        p0 = self.pin()
        accts = [self.acct_pool(p0) for _ in range(n + 1)]
        d_cur, s_cur, a_cur = devs[0], sims[0], accts[0]
        for i in range(n):
            p = self.person(pin=self.pin() if self.hard else self.pin(p0 // 1000))
            step = i % 3
            if step == 0:
                d_cur = devs[i + 1]
                s_cur = sims[i + 1]
            elif step == 1:
                a_cur = accts[i + 1]
                s_cur = sims[i + 1]
            else:
                d_cur = devs[i + 1]
                a_cur = accts[i + 1]
            self.row(self.ts_span(base, span_d), p, d_cur, s_cur, a_cur[0], a_cur[1],
                     self.amount(), rid)


def build(seed, hard=False):
    g = Gen(seed, hard)
    plan = []
    for fam in FAMILIES:
        for k in range(3):
            plan.append((fam, g.r.randint(14, 24), k == 2))
    g.r.shuffle(plan)
    meta = []
    for i, (fam, n, dis) in enumerate(plan, 1):
        rid = "R%02d" % i
        getattr(g, fam)(n, dis, rid)
        meta.append((rid, fam, int(dis), n))
    ring = g.rows
    honest_target = N_ROWS - len(ring)

    # Generate whole honest units so no household or repeat borrower is sliced in half.
    honest_rows = []
    while len(honest_rows) < honest_target:
        rem = honest_target - len(honest_rows)
        x = g.r.random()
        if rem == 1:
            unit = g.single_unit()[:1]
        elif x < 0.86:
            unit = g.single_unit()
        elif x < 0.99:
            unit = g.household_unit()
        else:
            unit = g.agent_unit()
        if len(unit) <= rem:
            honest_rows.extend(unit)
        elif rem <= 3:
            honest_rows.extend(g.single_unit()[:1])

    allr = sorted(ring + honest_rows, key=lambda r: (r["ts"], r["name"]))
    for i, r in enumerate(allr, 1):
        r["id"] = "A%05d" % i
    return allr, meta


def validate(rows):
    assert len(rows) == N_ROWS and len({r["id"] for r in rows}) == N_ROWS
    ts = [r["ts"] for r in rows]
    assert (max(ts) - min(ts)).days <= 90
    for r in rows:
        assert re.fullmatch(r"[1-9]\d{5}", str(r["pin"])), r
        assert re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", r["ifsc"]), r
        assert 1000 <= r["amount"] <= 50000 and r["channel"] in ("android", "ios", "web")
        assert r["device"] and r["sim"] and r["acct"]
    n = sum(1 for r in rows if r["ring"])
    assert 0.02 * N_ROWS <= n <= 0.10 * N_ROWS, n
    assert len({r["ring"] for r in rows if r["ring"]}) >= 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="testcases")
    ap.add_argument("--dev", default="dev")
    ap.add_argument("--hard", action="store_true", help="harder rings: varying pins, longer spreads")
    a = ap.parse_args()
    rows, meta = build(a.seed, a.hard)
    validate(rows)
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(a.dev, exist_ok=True)
    with open(os.path.join(a.out, "applications.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow("application_id,ts,name,dob,pin_code,device_id,sim_hash,payout_account_hash,ifsc,amount,channel".split(","))
        for r in rows:
            w.writerow([r["id"], r["ts"].strftime("%Y-%m-%dT%H:%M:%S"), r["name"], r["dob"].isoformat(), r["pin"],
                        r["device"], r["sim"], r["acct"], r["ifsc"], r["amount"], r["channel"]])
    with open(os.path.join(a.out, "labels.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["application_id", "ring_id"])
        for r in rows:
            if r["ring"]:
                w.writerow([r["id"], r["ring"]])
    with open(os.path.join(a.dev, "ring_meta.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ring_id", "family", "disguised", "size"])
        w.writerows(sorted(meta))
    with open(os.path.join(a.out, "README.md"), "w", encoding="utf-8") as f:
        f.write("# How we built our test cases\n\n"
                "Synthetic generator (`generator.py`, seed %d): honest applicants plus %d rings in %d attack families. "
                "Honest units (never sliced) include single borrowers with repeats, households sharing a phone or payout "
                "account, common names, and local agents submitting loans for 4-8 customers from one phone. Both honest "
                "and ring rows share the same loan-amount distribution and daytime hour curve. Names are invented; "
                "pin prefixes are an illustrative subset of Indian Tier 2-4 districts.%s\n\n"
                % (a.seed, len(meta), len(FAMILIES),
                   " Hard mode doubles ring time windows and varies ring pin codes." if a.hard else ""))
        for k, v in FAMILIES.items():
            f.write("- **%s**: %s\n" % (k.replace("_", " "), v))
    print("rows", len(rows), "ring rows", sum(1 for r in rows if r["ring"]), "rings", len(meta))


if __name__ == "__main__":
    main()
