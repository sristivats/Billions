# How we built our test cases

Synthetic generator (generator.py, seed 42): honest applicants plus 12 rings in 4 attack families. Honest data is deliberately messy: repeat borrowers, households sharing one phone, spouses sharing a payout account, common names, and honest local agents who apply for several customers from one phone (a device-farm lookalike). Names and pin prefixes are invented; no real person is represented. Each family has two plain rings and one disguised ring. Ring members often give inconsistent pin codes and spread applications over weeks.

Attack family: shared payout (different people and phones, one payout account, applied within hours (disguised ring spreads over many accounts, 2 members each))
Attack family: device farm (one phone, fresh SIMs, slightly varied names and dates of birth (disguised ring changes device and account every 2 applications))
Attack family: sim churn (same person on rotating devices and fresh accounts; one SIM reused (disguised ring reuses a SIM only in pairs))
Attack family: near duplicate (typo'd names, DOB off by a day or swapped digits, same pin and branch; fresh device and SIM each time (disguised ring has fresh accounts too))

Assumptions to cite in the memo: ring share 2-10%% of rows, tickets Rs 1,000-50,000, Tier 2-4 pin prefixes, disbursal only to the borrower's own account (so the account is the hard-to-avoid link).