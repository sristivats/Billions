#!/usr/bin/env python3
"""Per-ring / per-family results: python family_report.py --apps A --labels L --meta M --scores S"""
import argparse
from collections import defaultdict
from evaluate import load, score


def main():
    ap = argparse.ArgumentParser()
    for k in ("apps", "labels", "meta", "scores"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args()
    truth = {r["application_id"]: r["ring_id"] for r in load(a.labels)}
    sc = {r["application_id"]: (float(r["fraud_score"]), r["ring_id"]) for r in load(a.scores)}
    ids = [r["application_id"] for r in load(a.apps)]
    thr = score(sc, truth, ids)["threshold"]
    pred = defaultdict(set)
    for i in ids:
        if sc[i][1]:
            pred[sc[i][1]].add(i)
    fam = defaultdict(list)
    print("%-5s %-15s %-5s %4s %8s %8s" % ("ring", "family", "disg", "size", "caught", "bestJac"))
    for m in load(a.meta):
        mem = {i for i, r in truth.items() if r == m["ring_id"]}
        caught = sum(1 for i in mem if sc[i][0] > thr) / len(mem)
        jac = max([len(mem & v) / len(mem | v) for v in pred.values()] or [0])
        fam[m["family"]].append((caught, jac))
        print("%-5s %-15s %-5s %4d %7.0f%% %8.2f" % (m["ring_id"], m["family"], m["disguised"], len(mem), caught * 100, jac))
    print("\nfamily          mean caught   rings matched (Jaccard>=0.5)")
    for f, v in sorted(fam.items()):
        print("%-15s %9.0f%%   %d/%d" % (f, 100 * sum(x[0] for x in v) / len(v), sum(1 for x in v if x[1] >= 0.5), len(v)))


if __name__ == "__main__":
    main()