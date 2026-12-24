# Leave-one-mechanism-out results

Hard-style data, seeds 42, 7, 99 (9 rings per family). Each cell: share of that family's ring members flagged at 2% false positives / rings recovered with Jaccard >= 0.5. Overall = contest score (0-100).

| rule switched off | collusion_chain | device_farm | near_duplicate | shared_payout | sim_churn | overall |
|---|---|---|---|---|---|---|
| full detector | 100% / 9 of 9 | 100% / 9 of 9 | 100% / 9 of 9 | 84% / 9 of 9 | 99% / 9 of 9 | 97.3 |
| no fuzzy identity (exact name + DOB only) | 100% / 9 of 9 | 100% / 6 of 9 | 66% / 5 of 9 | 84% / 9 of 9 | 91% / 9 of 9 | 84.7 |
| no shared-account links | 93% / 0 of 9 | 100% / 9 of 9 | 100% / 9 of 9 | 0% / 0 of 9 | 99% / 9 of 9 | 63.0 |
| no shared-SIM links | 86% / 2 of 9 | 100% / 9 of 9 | 100% / 9 of 9 | 84% / 9 of 9 | 87% / 9 of 9 | 80.4 |
| no shared-device links | 91% / 2 of 9 | 9% / 0 of 9 | 100% / 9 of 9 | 84% / 9 of 9 | 99% / 9 of 9 | 66.3 |
| no burst merge (pin6 / rare IFSC) | 100% / 9 of 9 | 100% / 9 of 9 | 100% / 9 of 9 | 84% / 6 of 9 | 99% / 9 of 9 | 95.0 |

Reading it: a drop in a family's cell shows which rule that family depends on.

Limits: this is a rule ablation on our own generator, not a trained-model holdout. The true held-out numbers are the organisers' hidden dataset and other teams' datasets.
