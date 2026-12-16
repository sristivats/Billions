#!/usr/bin/env python3
"""Leave-one-mechanism-out report for a rule-based detector.

run.py has no trained weights, so a classic "train on three families, test on the fourth" split does not apply.
The honest equivalent: switch off the rule that exists to catch a family and measure that family again.
Data is generated fresh from the given seeds (hard style); nothing here touches testcases/.

    python3 lofo.py --seeds 42 7 99 --out report/lofo_results.md
"""
import argparse, os, subprocess, sys, tempfile
from collections import defaultdict
import run as detector
from evaluate import load, score

ABLATIONS = [
    ("full detector", {}),
    ("no fuzzy identity (exact name + DOB only)", {"fuzzy_identity": False}),
    ("no shared-account links", {"account_links": False}),
    ("no shared SIM / device links", {"sim_device_links": False}),
    ("no burst merge (pin prefix + time, pair runs)", {"burst_merge": False}),
]


def make(seed, tmp):
    out, dev = os.path.join(tmp, "t%d" % seed), os.path.join(tmp, "d%d" % seed)
    subprocess.run([sys.executable, "generator.py", "--seed", str(seed), "--hard", "--out", out, "--dev", dev],
                   check=True, stdout=subprocess.DEVNULL)
    return out, dev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 7, 99])
    ap.add_argument("--out", default="report/lofo_results.md")
    a = ap.parse_args()
    data = []
    with tempfile.TemporaryDirectory() as tmp:
        for s in a.seeds:
            out, dev = make(s, tmp)
            rows = load(os.path.join(out, "applications.csv"))
            truth = {r["application_id"]: r["ring_id"] for r in load(os.path.join(out, "labels.csv"))}
            meta = {r["ring_id"]: r["family"] for r in load(os.path.join(dev, "ring_meta.csv"))}
            data.append((rows, truth, meta))
    fams = sorted({f for _, _, m in data for f in m.values()})
    lines = ["# Leave-one-mechanism-out results", "",
             "Hard-style data, seeds %s (%d rings per family). Each cell: share of that family's ring members flagged at "
             "2%% false positives / rings recovered with Jaccard >= 0.5. Overall = contest score (0-100)." %
             (", ".join(map(str, a.seeds)), len(a.seeds) * 3), "",
             "| rule switched off | " + " | ".join(fams) + " | overall |", "|---|" + "---|" * (len(fams) + 1)]
    for label, off in ABLATIONS:
        detector.CFG.update({k: True for k in detector.CFG})
        detector.CFG.update({k: False for k in off})
        caught, matched, total, overall = defaultdict(int), defaultdict(int), defaultdict(int), []
        members = defaultdict(int)
        for rows, truth, meta in data:
            ids, sc, ring = detector.detect(rows)
            scores = {ids[i]: (sc[i], ring[i]) for i in range(len(ids))}
            res = score(scores, truth, ids)
            overall.append(res["score"])
            pred = defaultdict(set)
            for i in ids:
                if scores[i][1]:
                    pred[scores[i][1]].add(i)
            for rid, fam in meta.items():
                mem = {i for i, r in truth.items() if r == rid}
                members[fam] += len(mem)
                caught[fam] += sum(1 for i in mem if scores[i][0] > res["threshold"])
                matched[fam] += int(any(len(mem & v) / len(mem | v) >= 0.5 for v in pred.values()))
                total[fam] += 1
        cells = ["%.0f%% / %d of %d" % (100 * caught[f] / members[f], matched[f], total[f]) for f in fams]
        lines.append("| %s | %s | %.1f |" % (label, " | ".join(cells), sum(overall) / len(overall)))
    detector.CFG.update({k: True for k in detector.CFG})
    lines += ["", "Reading it: a drop in a family's cell shows which rule that family depends on. A family whose cell barely "
              "moves is caught by more than one rule, or by none of the switched rules (e.g. burst scoring).",
              "", "Limits: the rules were written after seeing this generator, so this is not a held-out test. The real "
              "held-out numbers are the organisers' hidden set and other teams' sets."]
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    open(a.out, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()