# Leave-one-mechanism-out results

Hard-style data, seeds 42, 7, 99 (9 rings per family). Each cell: share of that family's ring members flagged at 2% false positives / rings recovered with Jaccard >= 0.5. Overall = contest score (0-100).

| rule switched off | device_farm | near_duplicate | shared_payout | sim_churn | overall |
|---|---|---|---|---|---|
| full detector | 100% / 9 of 9 | 100% / 9 of 9 | 86% / 9 of 9 | 100% / 9 of 9 | 96.3 |
| no fuzzy identity (exact name + DOB only) | 96% / 4 of 9 | 71% / 0 of 9 | 86% / 5 of 9 | 98% / 0 of 9 | 65.1 |
| no shared-account links | 100% / 9 of 9 | 100% / 9 of 9 | 0% / 0 of 9 | 100% / 9 of 9 | 78.0 |
| no shared SIM / device links | 100% / 9 of 9 | 100% / 9 of 9 | 86% / 9 of 9 | 100% / 9 of 9 | 96.3 |
| no burst merge (pin prefix + time, pair runs) | 100% / 9 of 9 | 100% / 9 of 9 | 76% / 6 of 9 | 100% / 9 of 9 | 92.8 |

Reading it: a drop in a family's cell shows which rule that family depends on. A family whose cell barely moves is caught by more than one rule, or by none of the switched rules (e.g. burst scoring).

Limits: the rules were written after seeing this generator, so this is not a held-out test. The real held-out numbers are the organisers' hidden set and other teams' sets.