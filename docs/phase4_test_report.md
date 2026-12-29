# Phase 4 test report

`python -m unittest discover -s tests -v` in `api/`: **OK** (Ran 40 tests in 1.589s).

## What was tested on what
- **Synthetic templates.** Seven fixtures written by the test file, one per category, each with a different layout.
  Plus one fixture that copies the *layout* of Meesho's real template. They are not Meesho's files.
- **One real Meesho template.** The seller supplied "Women Formal Shirt & Bottom Fabric" (Meesho's own file). It is not
  stored in the repo. Its test runs only where the file is present. It passed: right sheet, headings, mandatory marks,
  dropdown lists, formula columns left alone, all of Meesho's sheets, dropdowns and formulas kept in the output.
- That real template is the **unstitched fabric** category, so it is not the right one for a ready-made top. The other
  six categories have only been tested with synthetic templates.
- The database side used an in-memory stand-in, not the real Supabase.
- None of this proves Meesho accepts a generated file. Only an upload to the Supplier Panel shows that.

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

## Bugs the real template exposed (all fixed, all covered by tests)
1. The engine chose the "Validation Sheet" instead of the "Fill this" sheet.
2. Column names are the first line of a long cell (name, blank line, description). The engine used the whole cell.
3. Meesho's header layout (title row, "* Compulsory Field" row, names, link row, data from row 5) was not understood.
4. Meesho's own formulas in data cells (return discount, importer columns) would have been wiped.
5. System columns ("ERROR STATUS") and formula columns were treated as columns we must fill.
6. Dropdown lists longer than 200 values (the brand list has 974) were cut short.
7. "Image 1 (Front)" and "Product ID / Style ID" were not matched.
8. Meesho says photo links must come from its own image uploader and refuses Google Drive links. The default is now
   to leave photo columns empty; temporary links to private photos are an option and are flagged as risky.
9. Meesho says price must be lower than MRP. Equal prices are now blocked.

## Validation cases covered
Draft product; wrong category; empty mandatory column; value outside dropdown (capital letters fixed); price above or
equal to MRP; zero or missing price; negative, fractional, non-numeric stock; zero stock warns; duplicate SKU; missing
photo; no sizes; unconfirmed AI value never used; mandatory column with no source; HSN and GST never invented; fabric
only if entered; example rows removed; no mandatory markers; non-xlsx, empty, zip-that-is-not-Excel, heading-less files;
another user's file refused; bad ids; history for ok, partial and blocked runs; only processed photos used.
