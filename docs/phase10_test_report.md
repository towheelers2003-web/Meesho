# Phase 10 test report: sales analytics, profit, expenses, reports

Date: 2026-12-31. All numbers in tests are INVENTED. No real Meesho order or payment file has been seen.

## Built
- `expenses` table (real database, RLS on, 1 policy, applied and checked).
- `api/analytics_mgr.py`: sales, trend (day/week/month), categories, products, best-selling, slow-moving, returns/RTO rates,
  money received, expenses, profit, stock value, Excel export.
- Endpoints: GET `/analytics/overview`, GET `/analytics/export`, POST `/expenses/add`, POST `/expenses/delete`.
- Screen: More > "Sales and profit" (filters, cards, trend bars, expenses, Excel and CSV download).

## Rules the tests enforce
- Only shipped or delivered orders count as sold.
- Profit = net received - cost of goods - expenses, shown as a number only when every paid order has a purchase cost.
  Otherwise "Profit not calculated" plus how many orders lack a cost.
- Gross sales are never shown as profit. Listed value is labelled an estimate.
- Good returned units are not charged as cost; damaged ones are. Cost counted once per order.
- Missing payment columns are counted and warned about, never treated as zero silently.

## Results
- Python suite: 171 tests, all pass (32 new for Phase 10).
- Mutation checks (code deliberately broken, tests must fail, then code restored): profit shown without complete costs -> 3 failures;
  returned units charged as cost -> 1 failure; "new" orders counted as sold -> 6 failures.
- JSX syntax check of the new screen: clean.

## Not tested
- Real Meesho files, real orders or payments (none available).
- The screen on a real iPhone; the live endpoints with a real signed-in user (RLS tested only by policy presence).
- Excel file opened in Excel/Numbers on the phone (opened only with openpyxl).
- Performance with thousands of orders (all rows are read, then summed in memory).
