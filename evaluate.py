#!/usr/bin/env python3
"""Scorer: 50*recall@2%FPR + 25*ring precision + 25*ring recall (Jaccard >= 0.5 match).

    python evaluate.py --apps testcases/applications.csv --labels testcases/labels.csv --scores scores.csv
"""
import argparse, csv
from collections import defaultdict


def load(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def score(scores, truth, ids=None):
    """scores: {id: (fraud_score, ring_or_blank)}; truth: {id: ring_id}. ids: restrict evaluation to these ids."""
    ids = list(ids) if ids is not None else list(scores)
    pos = [i for i in ids if i in truth]
    neg = sorted((scores[i][0] for i in ids if i not in truth), reverse=True)
    k = int(0.02 * len(neg))
    thr = neg[k] if k < len(neg) else -1
    recall = sum(1 for i in pos if scores[i][0] > thr) / max(1, len(pos))
    true_rings, pred = defaultdict(set), defaultdict(set)
    for i in ids:
        if i in truth:
            true_rings[truth[i]].add(i)
        if scores[i][1]:
            pred[scores[i][1]].add(i)
    pred = {k_: v for k_, v in pred.items() if len(v) >= 2}
    jac = lambda a, b: len(a & b) / len(a | b)
    p_hit = sum(1 for v in pred.values() if any(jac(v, t) >= 0.5 for t in true_rings.values()))
    r_hit = sum(1 for t in true_rings.values() if any(jac(v, t) >= 0.5 for v in pred.values()))
    prec = p_hit / len(pred) if pred else 0.0
    rrec = r_hit / len(true_rings) if true_rings else 0.0
    return dict(score=50 * recall + 25 * prec + 25 * rrec, recall=recall, ring_precision=prec, ring_recall=rrec,
                threshold=thr, pred_clusters=len(pred), true_rings=len(true_rings))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apps", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--scores", required=True)
    a = ap.parse_args()
    truth = {r["application_id"]: r["ring_id"] for r in load(a.labels)}
    sc = {r["application_id"]: (float(r["fraud_score"]), r["ring_id"]) for r in load(a.scores)}
    ids = [r["application_id"] for r in load(a.apps)]
    assert set(ids) == set(sc), "scores.csv must have exactly one row per application"
    res = score(sc, truth, ids)
    for k, v in res.items():
        print("%-15s %s" % (k, "%.4f" % v if isinstance(v, float) else v))


if __name__ == "__main__":
    main()