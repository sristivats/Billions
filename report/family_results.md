# Per-attack-family results (`testcases/`, seed 42, hard mode)

Dataset: 5,000 rows, 268 ring rows (5.36%), 15 rings across 5 attack families (2 plain + 1 disguised per family).

Overall score: **96.8** (`recall@2%FPR = 0.9664`, `ring_precision = 0.9375`, `ring_recall = 1.0000`, `16` predicted clusters for `15` true rings, `0` honest applications inside flagged rings).

## By ring

| ring | family | variant | size | caught @ 2% FPR | best Jaccard |
|---|---|---|---:|---:|---:|
| R01 | shared_payout | disguised | 14 | 100% | 1.00 |
| R02 | collusion_chain | disguised | 14 | 100% | 1.00 |
| R03 | near_duplicate | plain | 15 | 100% | 1.00 |
| R04 | sim_churn | plain | 15 | 100% | 1.00 |
| R05 | device_farm | plain | 17 | 100% | 1.00 |
| R06 | sim_churn | plain | 16 | 100% | 1.00 |
| R07 | device_farm | disguised | 17 | 100% | 0.65 |
| R08 | collusion_chain | plain | 20 | 100% | 1.00 |
| R09 | near_duplicate | disguised | 23 | 100% | 1.00 |
| R10 | shared_payout | plain | 24 | 88% | 0.88 |
| R11 | near_duplicate | plain | 22 | 100% | 1.00 |
| R12 | sim_churn | disguised | 24 | 100% | 1.00 |
| R13 | collusion_chain | plain | 14 | 100% | 1.00 |
| R14 | device_farm | plain | 18 | 100% | 1.00 |
| R15 | shared_payout | plain | 15 | 60% | 0.60 |

## By family

| family | mean caught @ 2% FPR | rings matched (Jaccard >= 0.5) |
|---|---:|---:|
| collusion_chain | 100% | 3/3 |
| device_farm | 100% | 3/3 |
| near_duplicate | 100% | 3/3 |
| shared_payout | 82% | 3/3 |
| sim_churn | 100% | 3/3 |

Notes:
- `R10` and `R15` miss the ~20% of members who use a fresh payout account, fresh device, fresh SIM and unrelated identity (no graph link exists).
- `R07` (disguised device farm rotating across phones with mostly distinct people) splits cleanly into two pure sub-clusters, which accounts for the single extra predicted cluster (`16` vs `15`).
