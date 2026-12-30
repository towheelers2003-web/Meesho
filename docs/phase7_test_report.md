# Phase 7 test report (inventory)

Date: 2026-12-30.

## 1. Database function, tested on the REAL database
`apply_stock_movement` was run against the real Supabase project inside one transaction that was then
rolled back on purpose (the test ended with an exception). Afterwards the real stock was checked and was unchanged
(4 sizes, 2 each, 1 "opening" history line each).

| Case | Result |
|---|---|
| Add 10 | available 2 -> 12 |
| Remove more than available | blocked: "Not enough available stock ... (have 12, need 1001)" |
| Reserve 3 | available 9, reserved 3 |
| Ship order ORD1 (reserved 3) | reserved 0 |
| Same ship event ORD1 again | `duplicate: true`, nothing moved |
| Ship with nothing reserved | blocked: "Not enough reserved stock" |
| Damage 2, restore 1 | damaged 1, available 8 |
| Restore more damaged than exists | blocked |
| Second variant with an existing SKU | blocked (unique) |
| Direct update to negative stock | blocked (check constraint) |
| History lines written | 6 (1 opening + 5 moves) |

Not covered: calls made as a normal logged-in user (the test ran with the admin connection, which skips row-level
security). Row-level security on `stock_movements` is switched on (checked).

## 2. Python layer (fake database)
15 tests in `api/tests/test_inventory_mgr.py`: action to number mapping, negative stock, bad quantities, sellers cannot create
ship/return events, set-available difference, repeated order events, bulk preview/apply/all-or-nothing, Excel-style
CSV, reports, alerts, value only where a cost exists. All pass (89 tests in total).

## 3. Not tested
- The screen on a real iPhone, and the buttons against the live server.
- Large bulk files (limit is 2000 lines).
- Connection to orders and returns: the function is ready, but Phases 8 and 9 do not exist yet, so no order or return changes stock yet.
