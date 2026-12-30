# Phase 9 test report (returns, RTO, payments)

Date: 2026-12-30.

## 1. Database change, tested on the REAL database (inside a transaction that was rolled back)
The stock function was upgraded with a "returned stock waiting for inspection" bucket. Checked:

| Case | Result |
|---|---|
| Old-style stock call (no hold argument) still works | pass |
| Return received: 3 units | hold 3, sellable stock unchanged |
| Same receive event again | `duplicate: true`, hold still 3 |
| Inspect: 2 good, 1 damaged | available +2, damaged +1, hold 0 |
| Inspect more than is on hold | blocked: "Not enough returned stock waiting for inspection" |
| Only one copy of the function exists (no confusing duplicates) | pass |

After the test the real stock was unchanged (4 sizes, 2 each). The audit table has only INSERT and SELECT rules (checked),
so the app can add lines but not change or delete them. The test connection itself skips these rules, so the
"cannot edit" rule was checked by reading the rules, not by trying to edit as a normal user.

## 2. Python layer (fake database, made-up files)
24 tests in `api/tests/test_returns_finance.py`; 139 tests in total pass.
Two deliberate breakages were tried to check the tests really catch mistakes:
(a) received returns going straight into sellable stock, (b) a missing net amount silently becoming 0.
Both made tests fail; the code was restored and all tests pass again.

Covered: no stock change at "created"; hold on "received"; good/damaged/lost split must add up; double taps never count twice;
only a shipped/delivered order can come back; not more than ordered; sellers and the orders module cannot use the hold bucket;
strict rupee parsing (₹, commas, brackets for negatives, rejects text); preview saves nothing; same statement twice adds
nothing; computed net is labelled; rows that do not add up are flagged but kept as in the file; typed payment and undo import
both leave audit lines; paid/late/waiting/unmatched comparison; daily and monthly totals; missing columns counted; exact decimal sums.

## 3. Not tested
- A real Meesho payment statement or returns report. The statement files in tests are invented, so column names and the
  meaning of Meesho's "deductions" are unconfirmed. The screen asks you to check which column is the money you received.
- Returns are entered by hand (or from an order), not imported from a Meesho returns file.
- Screens on a real iPhone against the live server; real logged-in-user access to the new tables.
- "Late payment after 15 days" is our own reminder setting, not a Meesho rule.
