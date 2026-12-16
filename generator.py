#!/usr/bin/env python3
"""PS-02 test-set generator. Deterministic for a given --seed.

    python generator.py --seed 42 --out testcases

Writes applications.csv (exactly 5,000 rows), labels.csv, README.md and dev/ring_meta.csv
(ring -> family/disguise, used only for leave-one-family-out evaluation).
All data is synthetic. Names come from small built-in lists; no real person is represented.
"""
import argparse, csv, math, os, random, re
from datetime import datetime, timedelta, date

START = datetime(2026, 10, 1)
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
_METRO = {110, 400, 500, 560, 600, 700}
_pr = random.Random(7)
PREFIXES = sorted(_pr.sample([p for p in range(121, 860) if p not in _METRO], 220))  # illustrative Tier 2-4 prefixes
FAMILIES = {
    "shared_payout": "different people and phones, one payout account, applied within hours (disguised ring spreads over many accounts, 2 members each)",
    "device_farm": "one phone, fresh SIMs, slightly varied names and dates of birth (disguised ring changes device and account every 2 applications)",
    "sim_churn": "same person on rotating devices and fresh accounts; one SIM reused (disguised ring reuses a SIM only in pairs)",
    "near_duplicate": "typo'd names, DOB off by a day or swapped digits, same pin and branch; fresh device and SIM each time (disguised ring has fresh accounts too)",
}


class Gen:
    def __init__(self, seed, hard=False):
        self.hard = hard
        self.T = 2 if hard else 1      # hard: rings spread over longer windows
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
        """Hard mode: a ring that fabricates addresses changes the pin between applications."""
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
        hour = self.r.choices(range(24), [1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 8, 8, 8, 8, 8, 8, 9, 10, 10, 9, 6, 3, 2])[0]
        return START + timedelta(days=day, hours=hour, minutes=self.r.randrange(60), seconds=self.r.randrange(60))

    def amount_honest(self):
        a = self.r.lognormvariate(math.log(6000), 0.7)
        return int(min(50000, max(1000, round(a / 500) * 500)))

    def amount_ring(self):
        if self.r.random() < 0.5:
            return self.amount_honest()
        return self.r.choice([8000, 10000, 12000, 15000, 20000])

    def row(self, ts, p, dev, sim, acct, ifsc, amt, ring=None, name=None, dob=None, pin=None):
        self.rows.append(dict(ts=ts, name=name or p["name"], dob=dob or p["dob"], pin=pin or p["pin"], device=dev[0],
                              sim=sim, acct=acct, ifsc=ifsc, amount=amt, channel=dev[1], ring=ring))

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

    # ---------- honest behaviour ----------
    def single(self):
        p = self.person()
        dev, sim = self.device(), self.sim()
        acct, ifsc = self.acct_pool(p["pin"])
        n = self.r.choices([1, 2, 3], [86, 10, 4])[0]
        t = self.ts(0, 85)
        amt = self.amount_honest()
        for j in range(n):
            if j:
                t += timedelta(days=self.r.randint(7, 30), minutes=self.r.randrange(600))
                if t >= START + timedelta(days=90):
                    break
                if self.r.random() < 0.15:
                    dev = self.device()
                    if self.r.random() < 0.5:
                        sim = self.sim()
                amt = min(50000, amt + 500 * self.r.randint(0, 6))
            self.row(t, p, dev, sim, acct, ifsc, amt)

    def household(self):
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
            t = t0 + timedelta(hours=self.r.randint(1, 30)) if same_day else self.ts(0, 89)
            self.row(t, p, shared_dev or self.device(), self.sim(), acct, ifsc, self.amount_honest())

    def agent(self):
        """Honest local agent helping several customers from one phone: device-farm lookalike."""
        dev, prefix = self.device(), self.r.choice(PREFIXES)
        t0 = self.ts(0, 65)
        for _ in range(self.r.randint(4, 6)):
            p = self.person(pin=self.pin(prefix))
            acct, ifsc = self.acct_pool(p["pin"])
            self.row(t0 + timedelta(days=self.r.randrange(20), hours=self.r.randrange(10)), p, dev, self.sim(), acct, ifsc,
                     self.amount_honest())

    # ---------- attack families ----------
    def _start(self, span_days):
        return self.ts(0, 89 - int(span_days) - 1)

    def shared_payout(self, n, dis, rid):
        """Plain: one account, 75% of members use it. Disguised: each account used by only ~2 members."""
        base, span = self._start(4 * self.T), (4 * 1440 if dis else 360) * self.T
        k = max(2, n // 2) if dis else 1
        prefs = [self.r.choice(PREFIXES) for _ in range(2)]
        p0 = self.pin(prefs[0])
        accts = [self.acct_pool(p0) for _ in range(k)]
        for i in range(n):
            p = self.person(pin=self.pin() if self.hard else self.pin(self.r.choice(prefs)))
            a, ifsc = self.acct_pool(p0) if (not dis and self.r.random() < 0.25) else accts[i % k]
            self.row(base + timedelta(minutes=self.r.randrange(span)), p, self.device(), self.sim(), a, ifsc,
                     self.amount_ring(), rid)

    def device_farm(self, n, dis, rid):
        """Plain: one phone, 75% of rows. Disguised: device id and account change every 2 applications."""
        p = self.person()
        base = self._start(10 * self.T)
        dev = self.device()
        accts = [self.acct_pool(p["pin"]) for _ in range(n // 2 + 1)]
        for i in range(n):
            if dis:
                a, ifsc = accts[i // 2]
                d = dev if i % 2 else (dev := self.device())
            else:
                a, ifsc = accts[0] if self.r.random() < 0.75 else self.acct_pool(p["pin"])
                d = dev if self.r.random() < 0.75 else self.device()
            nm = self.typo(p["name"]) if self.r.random() < 0.7 else p["name"]
            db = self.dob_var(p["dob"]) if self.r.random() < 0.5 else p["dob"]
            self.row(base + timedelta(minutes=self.r.randrange(10 * 1440 * self.T)), p, d, self.sim(), a, ifsc,
                     self.amount_ring(), rid, name=nm, dob=db, pin=self.vpin(p["pin"]))

    def sim_churn(self, n, dis, rid):
        """Same person, new device each time. Plain: one SIM for 75% of rows. Disguised: SIM shared only in pairs."""
        p = self.person()
        base = self._start(20 * self.T)
        sims = [self.sim() for _ in range(n // 2 + 2)]
        for i in range(n):
            sim = sims[i // 2] if dis else (sims[0] if self.r.random() < 0.75 else self.sim())
            a, ifsc = self.acct_pool(p["pin"])
            nm = self.typo(p["name"]) if self.r.random() < 0.4 else p["name"]
            self.row(base + timedelta(minutes=self.r.randrange(20 * 1440 * self.T)), p, self.device(), sim, a, ifsc,
                     self.amount_ring(), rid, name=nm, pin=self.vpin(p["pin"]))

    def near_duplicate(self, n, dis, rid):
        """Typo'd identity, fresh device and SIM each time. Plain: accounts reused in pairs. Disguised: fresh accounts."""
        p = self.person()
        base = self._start((30 if dis else 15) * self.T)
        span = (30 if dis else 15) * 1440 * self.T
        pool = [self.acct_pool(p["pin"]) for _ in range(max(2, n // 2))]
        for i in range(n):
            a, ifsc = self.acct_pool(p["pin"], pool[0][1][:4]) if dis else pool[i % len(pool)]
            if dis:
                ifsc = pool[0][1]
            self.row(base + timedelta(minutes=self.r.randrange(span)), p, self.device(), self.sim(), a, ifsc,
                     self.amount_ring(), rid, name=self.typo(p["name"]), dob=self.dob_var(p["dob"]), pin=self.vpin(p["pin"]))


def build(seed, hard=False):
    g = Gen(seed, hard)
    plan = []                                    # 3 rings per family, last one is the disguised variant
    for fam in FAMILIES:
        for k in range(3):
            plan.append((fam, g.r.randint(14, 30), k == 2))
    g.r.shuffle(plan)
    meta = []
    for i, (fam, n, dis) in enumerate(plan, 1):
        rid = "R%02d" % i
        getattr(g, fam)(n, dis, rid)
        meta.append((rid, fam, int(dis), n))
    ring_rows = len(g.rows)
    honest_target = N_ROWS - ring_rows
    ring = g.rows
    g.rows = []
    while len(g.rows) < honest_target + 40:
        x = g.r.random()
        (g.single if x < 0.866 else g.household if x < 0.996 else g.agent)()
    g.r.shuffle(g.rows)                          # trim random rows so no unit is systematically cut
    g.rows = g.rows[:honest_target]
    allr = sorted(ring + g.rows, key=lambda r: (r["ts"], r["name"]))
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
    ap.add_argument("--hard", action="store_true", help="harder rings: varying pins, longer spreads (dev stress test)")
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
    with open(os.path.join(a.dev, "ring_meta.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ring_id", "family", "disguised", "size"])
        w.writerows(sorted(meta))
    with open(os.path.join(a.out, "README.md"), "w", encoding="utf-8") as f:
        f.write("# How we built our test cases\n\n"
                "Synthetic generator (generator.py, seed %d): honest applicants plus 12 rings in 4 attack families. "
                "Honest data is deliberately messy: repeat borrowers, households sharing one phone, spouses sharing a "
                "payout account, common names, and honest local agents who apply for several customers from one phone "
                "(a device-farm lookalike). Names and pin prefixes are invented; no real person is represented. Each "
                "family has two plain rings and one disguised ring.%s\n\n" % (a.seed, " Ring members often give inconsistent pin codes and spread applications over weeks." if a.hard else ""))
        for k, v in FAMILIES.items():
            f.write("Attack family: %s (%s)\n" % (k.replace("_", " "), v))
        f.write("\nAssumptions to cite in the memo: ring share 2-10%% of rows, tickets Rs 1,000-50,000, Tier 2-4 pin "
                "prefixes, disbursal only to the borrower's own account (so the account is the hard-to-avoid link).\n")
    print("rows", len(rows), "ring rows", sum(1 for r in rows if r["ring"]), "rings", len(meta))


if __name__ == "__main__":
    main()