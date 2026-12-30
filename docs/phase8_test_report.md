# Phase 8 test report (orders and dispatch)

Date: 2026-12-30.

## What was tested
27 tests in `api/tests/test_orders_mgr.py` (fake database). In total 115 tests pass.
The order files used are MADE UP by the tests. Meesho's real order report format has not been seen, so column matching
relies on common heading names plus the seller's own choice on screen.

| Area | Result |
|---|---|
| CSV and Excel reading (title row, numeric order ids, real Excel dates) | pass |
| Date formats (dd/mm/yyyy, yyyy-mm-dd, "30 Dec 2026", mdy option), bad dates | pass |
| Preview saves nothing; import is repeatable with no duplicates; unchanged rows write nothing | pass |
| Customer name and phone from the file never appear in stored data | pass |
| Import never ships or cancels an order, even if the file says "Shipped" | pass |
| "Ready to ship", "Out for delivery", "Not shipped" are not read as shipped | pass (a real bug found and fixed) |
| Quantity 0 on a manual order gives a clear message, not a crash | pass (a real bug found and fixed) |
| Reserve, ship, deliver, cancel only on seller action; stock moves once per order | pass |
| Not enough stock: order unchanged | pass |
| Shipped order cannot be cancelled here | pass |
| SKU not in catalog: can ship, no stock moved, flagged | pass |
| Alerts: overdue, due today, due tomorrow, no deadline, unknown SKU, file differs | pass |
| Filters and summary by date and category | pass |

Database: the 4 new tables exist with row-level security switched on (checked on the real database).

## Not tested
- A real Meesho orders report. Needed to confirm the heading names and the date format.
- Reminders are shown inside the app only. The app cannot send a phone notification.
- Screen and buttons on a real iPhone against the live server.
- Real logged-in-user access to the new tables (tests run with a fake database).
- Orders over 5000 rows per file (refused with a message).
