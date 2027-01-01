Delivered the complete device takeoff and priced bill of materials to:

- **`/filesystem/final_batch4__electrical_task17_ec_0205_d100__blind/output/submission.zip`** (12,715 bytes)

### Contents
1. **`takeoff.csv`** — All 17 `E-001` legend type marks (**240 total devices**: 15 active marks + `R8 = 0`, `F6 = 0`):
   - `R1`: 51, `R2`: 8, `R3`: 8, `R4`: 6, `R5`: 29, `R6`: 3, `R7`: 8, `R8`: 0, `J1`: 38, `P1`: 7, `F1`: 12, `F2`: 4, `F3`: 3, `F4`: 6, `F5`: 30, `F6`: 0, `D1`: 27
   - Built from **200 drawn symbols** verified across `E-201` (28), `E-202` (26), `E-203` (13), `E-204` (12), `E-211` (59), `E-231` (22), `E-232` (19), and `E-233` (21) with zero match-line double-counts and zero unresolved non-legend symbols; adjusted for **`ADD-02` (2026-08-07)** on `E-201` grid bay A1 (`-4 R1, -3 R5, -1 R6, +2 R2`); plus **46 keyed-note devices** (`<1>`: 8 `F1` at N/S column bays; `<2>`: 28 `R5` for the 28 CRAH units drawn on Rev 2 plans; `<3>`: 6 `R7` at `PDU-01`–`PDU-06`; `<4>`: 4 `F1` at egress doors `D-01`, `D-02`, `D-04`, `D-05`).
2. **`locations.csv`** — 138 aggregated rows (`sheet, type_mark, grid_bay, condition, count`) reconciling exactly to `takeoff.csv` and `bom.csv`.
3. **`bom.csv`** — 101 rows (84 attribution rows + 17 `(PURCHASE)`/`(STOCK)` rows) using lowest-cost specification-permitted assemblies from `product_data/device_catalogue_2026.md` and per-line quantity breaks from `product_data/price_list_2026Q2.md`:
   - **Basket total (attribution rows / work required): `$18,117.91`**
   - **Reference purchase total (5% spare stock rounded up to whole cartons): `$21,347.52`**
   - `D1` carried as installation-only (`INS-DUCT-DET` + `BOX-4SQ-15`) per Section 28 31 76 §1.3; missing catalogue items (extra-duty while-in-use hood/gasketed wet-location plate, 2-gang ring) carry no line and are documented in `basis.md`.
4. **`register.csv`** — All 23 criteria manual clauses (`E-01`–`E-22` including `E-04b`) mapped to governing documents, clauses, values, and compliance notes.
5. **`basis.md`** — Full counting conventions (`C1`–`C9`), sheet-by-sheet reconciliation, governing issue (`ADD-02`), documented drawing discrepancies (28 Rev 2 plan CRAHs vs 16 static Rev 1 schedule CRAHs; 4 `R5` on `E-201` vs `E-231`; 27 drawn `D1` with none at `CRAH-F01`/`F4`; `E-201` `P1` at `CRAH-01` apron boundary; per-line price list breaks vs generic E-20 text), zero unresolved symbols, condition split, chosen assemblies and clauses, mounting heights, spare-stock/carton table, and basket total.

### Checks Performed
- Ran pixel-exact template matching plus residual-ink auditing (`ink >= 25 px`) across all 8 device sheets, verified 1-to-1 match-line reference alignment across `E-201`–`E-204`, inspected enlarged 1:20 panels on `E-231`–`E-233`, visually overlaid all 200 drawn devices on `A-102` color-coded by assigned condition, and verified `ADD-02` cloud bounds (`bbox ± 1000 mm` confirming bay A1 selection).
- Verified `output/submission.zip` with an independent parser against `price_list_2026Q2.md` and `device_catalogue_2026.md` covering schemas, cross-file count equality, permitted assembly tokens, exact `Fraction`/`Decimal` 5% spare stock and whole-carton rounding, band rates, extended prices, basket total, and all 23 register clauses — all checks passed.