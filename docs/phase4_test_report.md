# Phase 4 test report

Result of `python -m unittest discover -s tests -v` in `api/`: **OK** (Ran 31 tests in 0.581s).

## What these tests are, and are not
The seven templates used here are **synthetic fixtures written by the test file**. Each one has a different
layout on purpose (different headings, header row, mandatory markers, dropdowns, image columns, hidden list sheets).
They are **not Meesho's real templates**, which are only available inside the Supplier Panel after login.

These tests prove that the engine reads a template, matches columns, validates, fills and exports correctly.
They do **not** prove that Meesho accepts the resulting file. That can only be checked with your real templates.
The database side was tested with an in-memory stand-in, not the real Supabase.

## Per category (synthetic template, 2 products x 3 sizes each)
| Category | Columns | Mandatory | With dropdown | Header row | Rows written and read back | Result |
|---|---|---|---|---|---|---|
| Kurtis | 11 | 10 | 0 | 1 | 6 | pass |
| Suits | 9 | 8 | 2 | 3 | 6 | pass |
| Western Wear | 12 | 2 | 1 | 1 | 6 | pass |
| Dresses | 11 | 9 | 0 | 1 | 6 | pass |
| Co-ord Sets | 12 | 11 | 0 | 1 | 6 | pass |
| Tops & Shirts | 13 | 11 | 1 | 1 | 6 | pass |
| Leggings & Bottomwear | 10 | 9 | 1 | 1 | 6 | pass |

## Validation cases covered
Draft product blocked; wrong category blocked; empty mandatory column named; value outside dropdown blocked
(case fixed when it only differs in capitals); price above MRP; zero or missing price; negative, fractional and
non-numeric stock; zero stock warns only; duplicate SKU; missing edited photo; no sizes; unconfirmed AI value never
used; mandatory column with no source needs a typed fixed value; HSN and GST never invented; fabric only from what
the seller entered; example rows in the template removed; template without mandatory markers warns; non-xlsx,
empty, zip-that-is-not-Excel and heading-less files rejected; another user's file refused; bad ids rejected;
history saved for ok, partial and blocked runs; only processed photos are linked.

## A bug these tests found
A template with a "Mandatory / Optional" row above the headings was read as if that row were the headings.
Fixed: marker rows are ignored when finding the headings.
