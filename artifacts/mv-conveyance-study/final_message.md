Completed the 13.8 kV conveyance study for **FA4610-26-R-0031 (PCSFA 24-0117)** across all seven circuits (`C01`–`C07`) and all 34 conveyance alternatives, and packaged the final deliverable at:

- **`/filesystem/final_batch4__electrical_task12_conveyance_study__blind/output/submission.zip`** (`69 KB`)
  - `conveyance_study.xlsx` — all 11 template sheets with exact headers, 655 consolidated take-off lines, live formulas (`LaborRates!G`, `Alternatives!F:U` using `SUMIFS` and full markup roll-up referencing `Markups!B2:B8`, and `Items!H:J`), 25 Register entries, and 14 Findings entries.
  - `conveyance_study_report.md` — full study report with executive summary, loaded labor/equipment rates and markups, per-item recommendations and alternative comparison tables (labor hours, rates, direct/total costs, $/LF, governing clauses), pulling calculations, Findings table, and compliance summary.

### Recommended Designs & Total Project Cost

| Item | Circuit | Recommended Type | Conductor / Sets | Overhead ACSR | Design A | Amp/Set A | Route (ft) | Total Project Cost | $/LF |
|---|---|---|---|---|---:|---:|---:|---:|---:|
| `C01` | SS-1 (F1) → MB-1 ER-A | `CEDB` | 500 kcmil × 2 | — | 640 | 331.5 | 849.1 | $235,531.42 | $277.39 |
| `C02` | SS-1 (F2) → MB-1 ER-B | `OH` (hybrid w/ UG CE risers) | 350 kcmil × 2 | 336.4 (2 ckts) | 560 | 299.1 | 1,420.0 | $245,226.79 | $172.69 |
| `C03` | SS-1 (F3) → CUP-1 SWG-C1 (S) | `CEDB` | 350 kcmil × 1 | — | 400 | 410.1 | 436.2 | $79,346.62 | $181.92 |
| `C04` | CUP-1 SWG-C1 (CF-2) → LS-2 | `CEDB` | 250 kcmil × 1 | — | 60 | 312.0 | 1,195.1 | $226,228.28 | $189.30 |
| `C05` | MB-1 ER-A → MR-1 USS-A1 | `RMC` (6 in RGS) | 500 kcmil × 1 | — | 200 | 245.0 | 400.0 | $110,902.15 | $277.26 |
| `C06` | SS-1 (F4) → GH-1 | `OH` (hybrid w/ UG CE risers) | 250 kcmil × 1 | 1/0 (1 ckt) | 40 | 312.0 | 1,958.5 | $147,529.87 | $75.33 |
| `C07` | CUP-1 SWG-C1 (CF-1) → W-3 | `CEDB` | 250 kcmil × 1 | — | 120 | 312.0 | 680.0 | $150,703.40 | $221.62 |
| **Total** | | | | | | | | **$1,195,468.53** | |

### Key Estimating Basis & Parameters
- **Wage determination:** `CA20260022 Mod 5 (2026-08-06)` per 29 CFR 1.6(c)(2)(ii)(A) (≥10 days before 2026-10-08 sealed bid opening).
- **Markups:** JOOH `9.50%`, HOOH `4.50%`, weighted-guidelines profit `7.94942%`, Class B graduated bond w/ +3% 15-month surcharge `1.32631%` (on the 7 recommended pre-bond amounts summing to `$1,042,826.65`), UFS Table 4-2 escalation factor `1.019388` (midpoint 2027-08-18 / study date 2026-09-15), contingency `5.00%`, SIOH `5.70%` after contingency, `area_cost_factor_applied = 1.0`.
- **Material & equipment adjustments:** BLS PPI `WPU102603` ratio `494.096 / 482.612 = 1.023796` on `(I)` items, waste allowances, `9.5%` sales tax on materials only; EP 1110-1-8 Vol 7 (2016) owned equipment rates adjusted for FUEL and FOG using `FSI-0826-2207` (`$4.38/$2.26` off-road diesel, `$5.12/$2.49` gasoline, LAF `1.13`).

### Key Government-Furnished Document Findings (14 logged in `Findings`)
- Government estimate template erroneously applies ACF `1.16` to bottom-up local direct costs (corrected to `1.0` per UFS 3-701-01 §4-1.1).
- Solicitation Attachment J-3 (`CA20260022 Mod 2`) superseded by `Mod 5`; also flagged `ELEC0011-004` date/rate anomaly inside published Mod 5 (`06/30/2023`, `$60.80/$31.59` vs Mod 2 `01/27/2026`, `$65.00/3%+$35.62`).
- `E-001 Rev B` shows stale F1 pickup `560 A` (Settings Rev D = `640 A`).
- `TD-15AL-133 Rev 3` lists `1,000 lb/ft` SWBP (approved submittal `SUB-33 71 02-07` governs at `600 lb/ft`).
- `C-101` shows `W-12` at `72 in` top of pipe (SUE QL-A TH-1/TH-2 measured `56 in`; `MISSION-DR` HDD bores routed at `84 in` cover).
- `C-101` omits retained tree `T-208` `(170, 395)` and draws TPZ circles at `0.8 ft/in DBH` instead of `1.0 ft/in DBH` (PCSFA-IEDS Rev 3 §4.14).
- `GEO-24-0117 Table 2` misclassifies borings `B-7` (`SP`, GW 4.0 ft) and `B-10` (`SM`, GW 3.0 ft) as OSHA Type `B` (reclassified to Type `C` per 29 CFR 1926 Subpart P Appendix A).
- Outdated EP 1110-1-8 Appendix B fuel prices adjusted via Invoice `FSI-0826-2207`; minor notes logged on `UFS Table 4-2!G29`, `Q-2608-114` note numbering, and `Labor_Unit_Database_PCEC_2026.xlsx` (`T30DW022` width, `RGS-6` labor mapping).

### Verification
An independent script checked the packaged `submission.zip` against the template headers, live formula syntax and evaluated totals, zero Excel error strings, structure/pull connectivity, all 18 cable pulls (direction-optimized `T_max`, `SWBP ≤ 600 lb/ft`, jam ratio outside `[2.8, 3.2]`, fill `≤ 40%`/`30%`), boring thermal resistivities and soil types from `Segments`, Bus A/B separation (`265.8 ft ≥ 20 ft`), setbacks (FP-1 `≥200 ft`, paving `≥50 ft`, trees `1.0 ft/in DBH`, rail `JB`), and confirmed visually via a plotted site route map. Note that no spreadsheet application is installed in this container, so cached formula values are omitted as permitted by the brief.