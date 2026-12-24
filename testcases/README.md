# How we built our test cases

Synthetic generator (`generator.py`, seed 42): honest applicants plus 15 rings in 5 attack families. Honest units (never sliced) include single borrowers with repeats, households sharing a phone or payout account, common names, and local agents submitting loans for 4-8 customers from one phone. Both honest and ring rows share the same loan-amount distribution and daytime hour curve. Names are invented; pin prefixes are an illustrative subset of Indian Tier 2-4 districts. Hard mode doubles ring time windows and varies ring pin codes.

- **shared payout**: different people and phones reusing payout accounts (disguised: pairs across accounts at 1-2 recruiting branches)
- **device farm**: different identities on one shared phone with fresh SIMs (disguised: rotates phones every 4-6 apps with mixed aliases)
- **sim churn**: same person rotating devices and accounts on one SIM (disguised: SIM shared in pairs/triples across varied names)
- **near duplicate**: typo'd names and tweaked DOBs on fresh devices and SIMs (disguised: fresh account each time at same branch)
- **collusion chain**: distinct people linked in a multi-hop chain across devices, SIMs and payout accounts (disguised: wider time gaps)
