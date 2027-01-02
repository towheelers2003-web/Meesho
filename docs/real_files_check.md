# Check with two REAL Meesho files (2 Jan 2027)
The files themselves are not stored in this repository (it may be public).

## Kurtis template (Meesho "Kurtis-10004 ... MeeshoTemplate2Prices")
- Found the right sheet ("Kurtis-Fill this"), header row 3, first data row 5, capacity 305 rows, and 35+ dropdown lists from the Validation sheet.
- Auto-mapped: product name, size, price, MRP, stock, colour, fabric, length, neck, occasion, pattern, sleeve, images, style id, SKU, description.
- Left for the seller to fix once in the mapping screen (never guessed): net weight, country of origin, manufacturer/packer name, address and pincode,
  combo, fit/shape, generic name, stitch type, bust/shoulder/length/waist/hip size, brand, group id.
- Meesho's own formulas (return discount, importer columns) were detected and left alone.
- Output compared with the original: 5 sheets kept, 680 dropdown validations kept on both data sheets, Example sheet and Validation sheet values
  unchanged, rows below the filled ones untouched, 4 size rows written for a 4-size test product.
- Not verified: whether Meesho's uploader accepts the file (only the seller can test that), and photo links (the app makes temporary links; Meesho wants
  its own image-uploader links).

## Inventory Update File
- Layout: header row, description row, one row per product and size. No SKU column; rows are identified by Meesho Product id + Variation.
  Only "YOUR STOCK COUNT" is editable (sheet is protected); empty means no change.
- The old bulk stock import (needs SKU) cannot read it. Phase 14 adds linking: link each Meesho product to your product once, sizes match by name,
  then the app fills YOUR STOCK COUNT only where your available stock differs. Tested on the real file: 1 cell written, protection and 22 validations kept.
- Not verified: that Meesho accepts the filled file when uploaded.
